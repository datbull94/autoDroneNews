"""정보원 접속 테스트. 표준 라이브러리만 쓰고, 키·토큰은 쓰지 않는다."""
import html
import http.cookiejar
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
TIMEOUT, TRIES = 20, 2
ICON = {"ok": "✅ 열림", "check": "⚠️ 열리지만 확인 필요", "fail": "❌ 막힘"}


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def decode(body, ctype):
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I) or re.search(
        r"(?:charset|encoding)=[\"']?([\w-]+)", body[:2000].decode("ascii", "ignore"), re.I)
    for enc in ([m.group(1)] if m else []) + ["utf-8", "cp949"]:
        try:
            return body.decode(enc)
        except (LookupError, UnicodeDecodeError):
            pass
    return body.decode("utf-8", "replace")


def fetch(url):
    """HTTP 오류 응답도 본문까지 돌려준다(API는 키가 없으면 오류로 답하므로)."""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "*/*", "Accept-Language": "ko-KR,ko;q=0.9"})
    # 쿠키를 심고 같은 주소로 되돌려 보내는 사이트(국토부)가 있어 요청마다 쿠키를 유지한다.
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    try:
        r = opener.open(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        r = e
    with r:
        code = r.getcode()
        if 300 <= code < 400:
            print(f"[이동 응답] {url} -> {r.headers.get('Location')} / 쿠키 심음: {bool(r.headers.get('Set-Cookie'))}")
        return code, r.read(40_000_000), r.headers.get("Content-Type", "")


def reason(e):
    e = getattr(e, "reason", e)
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "시간 초과"
    if isinstance(e, socket.gaierror):
        return "주소를 찾지 못함"
    if isinstance(e, ssl.SSLError):
        return f"보안 연결 오류: {getattr(e, 'reason', '') or type(e).__name__}"
    return f"{type(e).__name__}: {e}"[:120]


def inspect(src, code, body, ctype, out):
    kind, expect = src["kind"], src.get("expect")
    if kind == "rss":
        if code != 200:
            return "fail", f"HTTP {code}" + (" (이동 반복)" if 300 <= code < 400 else "")
        try:
            items = [x for x in ET.fromstring(body).iter() if x.tag.split("}")[-1] in ("item", "entry")]
        except ET.ParseError as e:
            return "check", f"RSS 형식 오류: {e}"
        titles = [clean(next((c.text for c in i if c.tag.split("}")[-1] == "title"), "")) for i in items]
        out.update(items=len(items), drone=sum("드론" in t for t in titles), samples=titles[:5])
        return ("ok" if items else "check"), f"글 {len(items)}건, 제목에 '드론' {out['drone']}건"

    text = decode(body, ctype)
    found = bool(expect) and expect in text
    if kind == "api":
        out["samples"] = [clean(text)[:200]]
        return ("ok", "서버 응답 확인(키 필요)") if found else ("check", f"HTTP {code}, 예상과 다른 응답")
    if code != 200:
        return "fail", f"HTTP {code}" + (" (이동 반복)" if 300 <= code < 400 else "")
    links = [clean(x) for x in re.findall(r"<a\b[^>]*>(.*?)</a>", text, re.S | re.I)]
    links = [x for x in dict.fromkeys(links) if len(re.findall("[가-힣]", x)) >= 8]
    out.update(links=len(links), samples=sorted(links, key=len, reverse=True)[:5])
    if expect and not found:
        return "check", f"목록 표시('{expect}')를 찾지 못함"
    return ("ok", f"한글 링크 {len(links)}개") if re.search("[가-힣]", text) else ("check", "한글 본문 없음")


def run(src):
    out = {k: src[k] for k in ("group", "name", "kind", "url")}
    for n in range(1, TRIES + 1):
        t = time.time()
        out["tries"] = n
        try:
            if src["kind"] == "tcp":
                host, port = src["url"].rsplit(":", 1)
                with socket.create_connection((host, int(port)), TIMEOUT) as s, \
                        ssl.create_default_context().wrap_socket(s, server_hostname=host):
                    out["result"], out["detail"] = "ok", "메일 서버 연결됨"
            else:
                code, body, ctype = fetch(src["url"])
                out.update(status=code, bytes=len(body))
                out["result"], out["detail"] = inspect(src, code, body, ctype, out)
                if code in (429, 500, 502, 503, 504) and n < TRIES:
                    time.sleep(3)
                    continue
        except Exception as e:  # 한 곳이 실패해도 나머지는 계속 시험한다
            out["result"], out["detail"] = "fail", reason(e)
        out["seconds"] = round(time.time() - t, 1)
        if out["result"] != "fail":
            break
        time.sleep(2)
    return out


def main():
    with open("config/sources.json", encoding="utf-8") as fp:
        sources = json.load(fp)["sources"]
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(run, sources))
    now = datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")
    count = {k: sum(r["result"] == k for r in rows) for k in ICON}
    md = [f"# 접속 테스트 결과 ({now})", "",
          " · ".join(f"{ICON[k]} {v}" for k, v in count.items()), "",
          "| 묶음 | 정보원 | 결과 | 상태코드 | 크기 | 내용 |", "|---|---|---|---|---|---|"]
    for r in rows:
        md.append("| " + " | ".join(str(x).replace("|", "/") for x in (
            r["group"], r["name"], ICON[r["result"]], r.get("status", "-"),
            f"{r['bytes'] / 1024:.0f}KB" if "bytes" in r else "-", r["detail"])) + " |")
    md = "\n".join(md) + "\n"
    os.makedirs("out", exist_ok=True)
    with open("out/access-test.json", "w", encoding="utf-8") as fp:
        json.dump({"testedAt": now, "count": count, "results": rows}, fp, ensure_ascii=False, indent=2)
    with open("out/access-test.md", "w", encoding="utf-8") as fp:
        fp.write(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fp:
            fp.write(md)
    print(md)


if __name__ == "__main__":
    sys.exit(main())
