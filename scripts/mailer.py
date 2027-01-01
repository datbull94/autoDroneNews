"""out/digest.json 을 메일로 만든다. 기본은 미리보기 저장, --send 를 주면 Gmail로 보낸다.

Secrets: GMAIL_USER, GMAIL_APP_PASSWORD(앱 비밀번호 16자리), EMAIL_TO(여러 명이면 쉼표)
공개 저장소라 로그에 주소를 남기지 않는다.
"""
import argparse
import html
import json
import os
import smtplib
import sys
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr

NAME = "드론 정보"
ACCENT = "#1f5fa8"
SECTIONS = [("news", "드론 뉴스"), ("jobs", "드론 구인"), ("exam", "자격시험 공지"), ("gov", "정부·공공기관 공지")]
NOTICE = "날짜·조건은 바뀔 수 있으니 원문을 꼭 확인하세요."
e = html.escape


def info(k, x):
    if k == "news":
        return x["source"] + (f" 외 {x['press'] - 1}곳" if x.get("press", 1) > 1 else "")
    parts = [x["source"], x.get("place", "")]
    if x.get("deadline"):
        parts.append(f"{'마감' if k == 'jobs' else '의견 제출'} {x['deadline']}" + ("" if x["deadline"] == "상시" else "까지"))
    elif k != "jobs":
        parts.append(f"{x['date']} 게시")
    return " · ".join(p for p in parts if p)


def band_text(k, label, items, when):
    lines = [f"[{label}] {when}", ""]
    for i, x in enumerate(items, 1):
        lines += [f"{i}. {x['title']}", f"({info(k, x)})", x["url"], ""]
    return "\n".join(lines + ([NOTICE] if k != "news" else [])).strip()


def app_link(d):
    """골라 담기 앱 주소. 저장소 변수 SITE_URL 이 없으면 링크를 넣지 않는다."""
    site = os.environ.get("SITE_URL", "").strip().rstrip("/")
    if not site:
        return ""
    return (site if "://" in site else "https://" + site) + (f"/?run={d['run']}" if d.get("run") else "/")


def build(d):
    t = datetime.fromisoformat(d["collectedAt"])
    when = f"{t.month}월 {t.day}일({'월화수목금토일'[t.weekday()]})" + {"am": " 오전", "pm": " 오후"}.get(d.get("slot"), "")
    subject = f"[{NAME}] {when} " + " · ".join(f"{b.split()[-1] if a != 'gov' else '정부'} {len(d[a])}" for a, b in SECTIONS)
    box = 'style="padding:14px 16px;border:1px solid #dde3ea;border-radius:10px;background:#fff;"'
    parts, bands = [], []
    for k, label in SECTIONS:
        items = d[k]
        li = "".join(
            f'<div style="margin:0 0 12px;"><a href="{e(x["url"])}" style="color:#1d1f22;text-decoration:none;font-size:15px;'
            f'font-weight:600;line-height:1.5;">{e(x["title"])}</a><br><span style="font-size:13px;color:#6b6f76;">{e(info(k, x))}</span></div>'
            for x in items) or '<div style="font-size:14px;color:#6b6f76;">새로 올라온 글이 없습니다.</div>'
        parts.append(f'<tr><td {box}><div style="font-size:14px;font-weight:700;color:{ACCENT};margin-bottom:10px;">{label} {len(items)}건</div>{li}</td></tr><tr><td style="height:12px;"></td></tr>')
        if items:
            bands.append((label, band_text(k, label, items, when)))
    paste = "".join(
        f'<div style="font-size:13px;font-weight:700;margin:14px 0 6px;">{e(l)}</div><div style="background:#f4f6f9;border-radius:8px;'
        f'padding:12px;font-size:13px;line-height:1.6;word-break:break-all;">{e(b).replace(chr(10), "<br>")}</div>' for l, b in bands)
    app = app_link(d)
    button = (f'<tr><td align="center" style="padding:4px 0 16px;"><a href="{e(app)}" style="display:inline-block;padding:13px 22px;'
              f'border-radius:10px;background:{ACCENT};color:#fff;text-decoration:none;font-size:15px;font-weight:700;">'
              f'골라서 밴드용으로 복사하기</a></td></tr>') if app and bands else ""
    bad = [s["name"] + ("(지난 결과로 대신함)" if s.get("cachedAt") else "") for s in d.get("status", []) if not s["ok"]]
    warn = f"이번에 읽지 못한 곳: {', '.join(bad)}<br>" if bad else ""
    body = f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;background:#eef2f6;font-family:-apple-system,'Apple SD Gothic Neo','Malgun Gothic',sans-serif;color:#1d1f22;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:20px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;">
<tr><td style="font-size:22px;font-weight:800;padding-bottom:14px;">{NAME} · {when}</td></tr>
{''.join(parts)}
<tr><td {box}><div style="font-size:14px;font-weight:700;color:{ACCENT};">밴드 붙여넣기용</div>
<div style="font-size:13px;color:#6b6f76;margin-top:4px;">상자 안 글을 그대로 복사해 밴드에 붙여넣으세요.</div>{paste}</td></tr>
<tr><td style="height:14px;"></td></tr>
{button}
<tr><td style="font-size:12px;color:#6b6f76;line-height:1.7;padding-top:12px;">{warn}{NOTICE} 기사 저작권은 각 언론사에 있습니다.</td></tr>
</table></td></tr></table></body></html>"""
    text = "\n\n----------\n\n".join(b for _, b in bands) or "새 소식이 없습니다."
    return subject, body, text + (f"\n\n골라서 복사하기: {app}" if button else "")


def send(subject, body, text):
    env = {k: os.environ.get(k, "").strip() for k in ("GMAIL_USER", "GMAIL_APP_PASSWORD", "EMAIL_TO")}
    missing = [k for k, v in env.items() if not v]
    if missing:
        return f"Secrets가 비어 있습니다: {', '.join(missing)}"
    pw = "".join(env["GMAIL_APP_PASSWORD"].split())
    if "@" not in env["GMAIL_USER"]:
        return "GMAIL_USER에는 @gmail.com까지 포함한 전체 주소를 넣으세요."
    if not (len(pw) == 16 and pw.isascii() and pw.isalpha()):
        return ("GMAIL_APP_PASSWORD가 앱 비밀번호 형식(영문 16자리)이 아닙니다. 구글 로그인 비밀번호로는 보낼 수 없습니다. "
                "https://myaccount.google.com/apppasswords 에서 발급한 값으로 바꾸세요.")
    to = [x.strip() for x in env["EMAIL_TO"].split(",") if x.strip()]
    msg = EmailMessage()
    msg["Subject"], msg["From"] = subject, formataddr((NAME, env["GMAIL_USER"]))
    msg["To"] = to[0] if len(to) == 1 else formataddr((NAME + " 구독자", env["GMAIL_USER"]))
    if len(to) > 1:
        msg["Bcc"] = ", ".join(to)
    msg.set_content(text)
    msg.add_alternative(body, subtype="html")
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
            s.login(env["GMAIL_USER"], pw)
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        return "Gmail 로그인 실패: GMAIL_USER와 GMAIL_APP_PASSWORD를 확인하세요(일반 비밀번호가 아니라 앱 비밀번호 16자리)."
    except smtplib.SMTPRecipientsRefused:
        return "받는 주소가 거절됐습니다: EMAIL_TO를 확인하세요."
    except (smtplib.SMTPException, OSError, ValueError) as ex:
        return f"메일 발송 실패: {type(ex).__name__}"
    print(f"메일 발송 완료: {len(to)}명")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--prefix", default="")
    a = ap.parse_args()
    subject, body, text = build(json.load(open("out/digest.json", encoding="utf-8")))
    open("out/mail-preview.html", "w", encoding="utf-8").write(body)
    print(subject)
    if a.send:
        sys.exit(send(a.prefix + subject, body, text))
