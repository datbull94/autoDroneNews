"""공통 도구. 표준 라이브러리만 쓴다."""
import html
import http.cookiejar
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def http_get(url, timeout=20, tries=2):
    """쿠키를 유지하며 연다(국토부는 쿠키가 없으면 이동 응답만 반복한다)."""
    for n in range(tries):
        opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        req = urllib.request.Request(url, headers={
            "User-Agent": UA, "Accept": "*/*", "Accept-Language": "ko-KR,ko;q=0.9"})
        try:
            with opener.open(req, timeout=timeout) as r:
                return r.read(40_000_000)
        except (urllib.error.URLError, OSError):
            if n == tries - 1:
                raise
            time.sleep(3 * (n + 1))


def clean(s):
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def hit(words, text):
    return any(w in text for w in words)


def match(patterns, text):
    return sum(bool(re.search(p, text)) for p in patterns)


def item_keys(kind, x):
    """같은 글인지 가리는 열쇠. 구인은 회사가 다르면 제목이 같아도 다른 글로 본다."""
    title = re.sub(r"\W", "", x["title"])
    return [f"{x['source']}|{title}" if kind == "jobs" else title, x["url"]]
