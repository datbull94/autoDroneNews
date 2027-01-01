"""드론 뉴스·구인·자격시험·정부 공지를 모아 out/digest.json 으로 저장한다. AI는 쓰지 않는다."""
import json
import os
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

sys.path.insert(0, os.path.dirname(__file__))
from common import KST, clean, hit, http_get, item_keys, match  # noqa: E402

NOW = datetime.now(KST)
CFG = json.load(open("config/digest.json", encoding="utf-8"))
LIC = "https://lic.kotsa.or.kr/tsportal/board/index.do?"
PORTAL = "https://droneportal.or.kr/main/web/"
MOLIT = "https://www.molit.go.kr/"
status = []


cache = {}  # 정보원별 지난 성공 결과. 정부 사이트가 가끔 접속을 막아도 공지가 빠지지 않게 쓴다.
CACHE_FILE = os.environ.get("CACHE_FILE", "out/cache.json")


def guarded(name, fn, kind=None):
    """한 정보원이 실패해도 나머지는 계속한다. kind 를 주면 실패 때 지난 성공 결과를 대신 쓴다."""
    try:
        read, items = fn()
        error = None if read else "읽은 글 0건"  # 0건이면 사이트 구조가 바뀐 것으로 본다
    except Exception as e:
        read, items, error = 0, [], type(e).__name__
    st = {"name": name, "ok": error is None, "read": read, "kept": len(items), "error": error}
    if kind and error is None:
        cache[name] = {"at": NOW.isoformat(timespec="minutes"), "items": items}
    elif kind and name in cache:
        since = (NOW - timedelta(days=CFG["days"][kind])).strftime("%Y-%m-%d")
        today = NOW.strftime("%Y-%m-%d")
        items = [x for x in cache[name]["items"]
                 if (x.get("deadline") or today) >= today and (x["date"] >= since or x.get("deadline"))]
        st.update(kept=len(items), cachedAt=cache[name]["at"])
    status.append(st)
    return items


def together(tasks):
    """여러 정보원을 동시에 읽어 순서대로 합친다."""
    with ThreadPoolExecutor(6) as ex:
        return [x for r in ex.map(lambda t: guarded(*t), tasks) for x in r]


# 이미 메일로 보낸 글. SENT_FILE 을 주지 않으면(시험 메일) 거르지 않는다.
SENT_FILE = os.environ.get("SENT_FILE", "")
sent = json.load(open(SENT_FILE, encoding="utf-8"))["items"] if SENT_FILE and os.path.exists(SENT_FILE) else []
sent_keys = {(x["kind"], k) for x in sent for k in x["keys"]}


def was_sent(kind, x):
    return any((kind, k) in sent_keys for k in item_keys(kind, x))


def recent(date, kind):
    return date is not None and date >= NOW - timedelta(days=CFG["days"][kind])


def rss(url):
    for it in ET.fromstring(http_get(url)).iter("item"):
        try:
            d = parsedate_to_datetime(it.findtext("pubDate", "").strip())
            d = (d if d.tzinfo else d.replace(tzinfo=KST)).astimezone(KST)
        except (TypeError, ValueError):
            d = None
        yield {"title": clean(it.findtext("title")), "url": (it.findtext("link") or "").strip(),
               "date": d, "source": clean(it.findtext("source"))}


def day(s):
    m = re.search(r"(20\d\d)[.-](\d{1,2})[.-](\d{1,2})", s)
    return datetime(*map(int, m.groups()), tzinfo=KST) if m else None


def rows(url):
    """게시판 표의 각 줄을 (칸 글자들, 첫 글 링크 글자, 링크 주소)로 돌려준다."""
    page = http_get(url).decode("utf-8", "replace")
    for tr in re.findall(r"<tr\b.*?</tr>", page, re.S | re.I):
        cells = [clean(c) for c in re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S | re.I)]
        a = re.search(r"<a\b[^>]*href=[\"']([^\"'#][^\"']*)[\"'][^>]*>(.*?)</a>", tr, re.S | re.I)
        if cells and a:
            yield cells, clean(a.group(2)), urllib.parse.urljoin(url, clean(a.group(1)))


def out(x, **more):
    return {"title": x["title"], "url": x["url"], "source": x["source"],
            "date": x["date"].strftime("%Y-%m-%d"), "_t": x["date"].timestamp(), **more}


# ── 뉴스 ─────────────────────────────────────────────
def words(t):
    return set(re.findall(r"[가-힣A-Za-z0-9]{2,}", t)) - {"드론", "기자", "뉴스"}


def same(a, b):
    """제목의 낱말이 절반 이상 겹치면 같은 소식으로 본다."""
    wa, wb = words(a), words(b)
    return len(wa & wb) >= max(2, 0.5 * min(len(wa), len(wb))) if wa and wb else a == b


def news_feed(url, google):
    def fn():
        read, keep = 0, []
        for x in rss(url):
            read += 1
            if google and x["source"] and x["title"].endswith(" - " + x["source"]):
                x["title"] = x["title"][:-len(x["source"]) - 3].strip()
            t = x["title"]
            if (recent(x["date"], "news") and hit(CFG["drone_words"], t[:60])
                    and x["source"] not in CFG["exclude_sources"]
                    and not match(CFG["exclude_title_patterns"], t) and not match(CFG["war_patterns"], t)):
                keep.append(x)
        return read, keep
    return fn


def local_feed(s):
    def fn():
        read, keep = news_feed(s["url"], False)()
        for x in keep:
            x["source"] = x["source"] or s["name"].split()[0]
        return read, keep
    return fn


def news():
    tasks = [(f"구글뉴스 {q}", news_feed("https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{q} when:1d", "hl": "ko", "gl": "KR", "ceid": "KR:ko"}), True)) for q in CFG["google_news_queries"]]
    tasks += [(s["name"], local_feed(s)) for s in json.load(open("config/sources.json", encoding="utf-8"))["sources"]
              if s["group"] == "뉴스" and "news.google" not in s["url"]]
    found = together(tasks)
    groups = []
    for x in sorted(found, key=lambda x: x["date"], reverse=True):
        g = next((g for g in groups if same(g[0]["title"], x["title"])), None)
        g.append(x) if g else groups.append([x])
    old = [x["title"] for x in sent if x["kind"] == "news"]
    groups = [g for g in groups if not any(was_sent("news", x) for x in g)
              and not any(same(g[0]["title"], t) for t in old)]
    # 여러 매체가 다룬 소식과 자격·채용·규제 소식을 앞에 둔다
    groups.sort(key=lambda g: (min(len({x["source"] for x in g}), 5)
                               + 2 * match(CFG["boost_patterns"], g[0]["title"]), g[0]["date"]), reverse=True)
    return [out(g[0], press=len({x["source"] for x in g})) for g in groups[:CFG["max"]["news"]]], len(groups)


# ── 구인 (드론정보포털) ────────────────────────────────
def jobs_page(cp):
    def fn():
        read, keep = 0, []
        for c, title, url in rows(f"{PORTAL}drone/empmnInfo/list?cp={cp}&tab=job"):
            if len(c) < 4:
                continue
            read += 1
            end, reg = day(c[-2]), day(c[-1])
            if recent(reg, "jobs") and hit(CFG["job_words"], title) and (end is None or end.date() >= NOW.date()):
                place = re.search(r"\|\s*([^|]+?)\s*(?:잡코리아 제공)?$", c[1])
                keep.append(out({"title": title, "url": url, "source": c[0], "date": reg},
                                place=place.group(1)[:30] if place else "",
                                deadline="상시" if end and end.year > NOW.year + 5 else end.strftime("%Y-%m-%d") if end else ""))
        return read, keep
    return fn


# ── 자격시험·정부 공지 ─────────────────────────────────
def board(url, source, kind, keep_title, strip_query=False):
    def fn():
        read, keep = 0, []
        for c, title, link in rows(url):
            date = next((d for d in map(day, c[1:]) if d and d.year <= NOW.year), None)
            if date is None:
                continue
            read += 1
            if recent(date, kind) and keep_title(title):
                keep.append(out({"title": title, "url": link.split("?")[0] if strip_query else link,
                                 "source": source, "date": date}))
        return read, keep
    return fn


def law():
    read, keep = 0, []
    for c, title, link in rows(MOLIT + "broa/USR/law/m_11967/lst.jsp?psize=50"):
        period = next((x for x in c if "~" in x), "")
        start = day(period)
        if start is None:
            continue
        read += 1
        end = day(period.split("~")[-1])
        if hit(CFG["law_words"], title) and end and end.date() >= NOW.date():
            keep.append(out({"title": title, "url": link, "source": "국토교통부 입법예고", "date": start},
                            deadline=end.strftime("%Y-%m-%d")))
    return read, keep


def gov_rss(url, source):
    def fn():
        read, keep = 0, []
        for x in rss(url):
            read += 1
            if recent(x["date"], "gov") and hit(CFG["drone_words"], x["title"]):
                x["source"] = source
                keep.append(out(x))
        return read, keep
    return fn


def newest(items, kind):
    uniq = {item_keys(kind, x)[0]: x for x in sorted(items, key=lambda x: x["_t"])
            if not was_sent(kind, x)}
    return sorted(uniq.values(), key=lambda x: x["_t"], reverse=True)[:CFG["max"][kind]]


def main():
    if os.path.exists(CACHE_FILE):
        cache.update(json.load(open(CACHE_FILE, encoding="utf-8")))
    top, total = news()
    jobs = together([(f"드론정보포털 구인 {cp}쪽", jobs_page(cp), "jobs") for cp in (1, 2)])

    def exam_title(t):  # 조종사·정비사 등 유인기 전용 공지는 뺀다
        return hit(["드론", "초경량"], t) or not t.startswith("[항공")

    def drone_only(t):
        return hit(["드론", "초경량"], t)

    def is_open(t):
        return not hit(CFG["exclude_notice_words"], t)
    exam = together([
        ("자격시험 공지사항", board(LIC + "menu_idx=9&manage_idx=10", "교통안전공단 공지", "exam", exam_title), "exam"),
        ("자격시험 자료실", board(LIC + "menu_idx=58&manage_idx=18", "교통안전공단 자료실", "exam", drone_only), "exam")])
    gov = together([
        ("드론정보포털 공지", board(PORTAL + "bbs/notice/list", "드론정보포털", "gov", is_open, True), "gov"),
        ("드론정보포털 사업공고", board(PORTAL + "bbs/project_notice/list", "드론정보포털 사업공고", "gov", is_open, True), "gov"),
        ("국토부 입법예고", law, "gov"),
        ("국토부 보도자료", gov_rss(MOLIT + "dev/board/board_rss.jsp?rss_id=NEWS", "국토교통부 보도자료"), "gov"),
        ("국토부 공지사항", gov_rss(MOLIT + "dev/board/board_rss.jsp?rss_id=N01_B", "국토교통부 공지"), "gov"),
        ("항공안전기술원 보도자료", gov_rss(
            "https://www.newswire.co.kr/companyNews?content=rss&no=31181", "항공안전기술원"), "gov")])
    os.makedirs("out", exist_ok=True)
    json.dump(cache, open("out/cache.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    d = {"collectedAt": NOW.isoformat(timespec="seconds"), "news": top, "newsTotal": total,
         "jobs": newest(jobs, "jobs"), "exam": newest(exam, "exam"), "gov": newest(gov, "gov"), "status": status}
    for k in ("news", "jobs", "exam", "gov"):
        for x in d[k]:
            x.pop("_t")
    json.dump(d, open("out/digest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print({k: len(d[k]) for k in ("news", "jobs", "exam", "gov")}, "뉴스 묶음", total)
    for s in status:
        print("✅" if s["ok"] else "❌", s["name"], f"읽음 {s['read']} / 고름 {s['kept']}", s["error"] or "",
              f"→ {s['cachedAt']} 결과 사용" if s.get("cachedAt") else "")
    if not any(s["ok"] for s in status):
        sys.exit("모든 정보원이 실패했습니다.")


if __name__ == "__main__":
    main()
