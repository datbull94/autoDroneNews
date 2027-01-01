"""드론 뉴스·구인·자격시험·정부 공지를 모아 out/digest.json 으로 저장한다. AI는 쓰지 않는다."""
import json
import os
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime

sys.path.insert(0, os.path.dirname(__file__))
from common import KST, clean, hit, http_get, match  # noqa: E402

NOW = datetime.now(KST)
CFG = json.load(open("config/digest.json", encoding="utf-8"))
LIC = "https://lic.kotsa.or.kr/tsportal/board/index.do?"
PORTAL = "https://droneportal.or.kr/main/web/"
MOLIT = "https://www.molit.go.kr/"
status = []


def guarded(name, fn):
    """한 정보원이 실패해도 나머지는 계속한다. 읽은 글이 0건이면 구조 변경으로 보고 표시한다."""
    try:
        read, items = fn()
        status.append({"name": name, "ok": read > 0, "read": read, "kept": len(items),
                       "error": None if read else "읽은 글 0건"})
        return items
    except Exception as e:
        status.append({"name": name, "ok": False, "read": 0, "kept": 0, "error": type(e).__name__})
        return []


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


def news():
    found = []
    for q in CFG["google_news_queries"]:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": f"{q} when:1d", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
        found += guarded(f"구글뉴스 {q}", news_feed(url, True))
    for s in json.load(open("config/sources.json", encoding="utf-8"))["sources"]:
        if s["group"] == "뉴스" and "news.google" not in s["url"]:
            for x in guarded(s["name"], news_feed(s["url"], False)):
                x["source"] = x["source"] or s["name"].split()[0]
                found.append(x)
    groups = []
    for x in sorted(found, key=lambda x: x["date"], reverse=True):
        g = next((g for g in groups if same(g[0]["title"], x["title"])), None)
        g.append(x) if g else groups.append([x])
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
    uniq = {re.sub(r"\W", "", x["title"]): x for x in sorted(items, key=lambda x: x["_t"])}
    return sorted(uniq.values(), key=lambda x: x["_t"], reverse=True)[:CFG["max"][kind]]


def main():
    top, total = news()
    jobs = [x for cp in (1, 2) for x in guarded(f"드론정보포털 구인 {cp}쪽", jobs_page(cp))]

    def exam_title(t):  # 조종사·정비사 등 유인기 전용 공지는 뺀다
        return hit(["드론", "초경량"], t) or not t.startswith("[항공")
    exam = guarded("자격시험 공지사항", board(LIC + "menu_idx=9&manage_idx=10", "교통안전공단 공지", "exam", exam_title))
    exam += guarded("자격시험 자료실", board(LIC + "menu_idx=58&manage_idx=18", "교통안전공단 자료실", "exam",
                                       lambda t: hit(["드론", "초경량"], t)))

    def is_open(t):
        return not hit(CFG["exclude_notice_words"], t)
    gov = guarded("드론정보포털 공지", board(PORTAL + "bbs/notice/list", "드론정보포털", "gov", is_open, True))
    gov += guarded("드론정보포털 사업공고", board(PORTAL + "bbs/project_notice/list", "드론정보포털 사업공고", "gov", is_open, True))
    gov += guarded("국토부 입법예고", law)
    gov += guarded("국토부 보도자료", gov_rss(MOLIT + "dev/board/board_rss.jsp?rss_id=NEWS", "국토교통부 보도자료"))
    gov += guarded("국토부 공지사항", gov_rss(MOLIT + "dev/board/board_rss.jsp?rss_id=N01_B", "국토교통부 공지"))
    gov += guarded("항공안전기술원 보도자료", gov_rss(
        "https://www.newswire.co.kr/companyNews?content=rss&no=31181", "항공안전기술원"))

    d = {"collectedAt": NOW.isoformat(timespec="seconds"), "news": top, "newsTotal": total,
         "jobs": newest(jobs, "jobs"), "exam": newest(exam, "exam"), "gov": newest(gov, "gov"), "status": status}
    for k in ("news", "jobs", "exam", "gov"):
        for x in d[k]:
            x.pop("_t")
    os.makedirs("out", exist_ok=True)
    json.dump(d, open("out/digest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print({k: len(d[k]) for k in ("news", "jobs", "exam", "gov")}, "뉴스 묶음", total)
    for s in status:
        print("✅" if s["ok"] else "❌", s["name"], f"읽음 {s['read']} / 고름 {s['kept']}", s["error"] or "")
    if not any(s["ok"] for s in status):
        sys.exit("모든 정보원이 실패했습니다.")


if __name__ == "__main__":
    main()
