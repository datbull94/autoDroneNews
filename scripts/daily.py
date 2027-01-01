"""정기 발송: 오전 8시·오후 6시(KST)에 한 번씩 보낸다.

- 예약 실행이 늦어질 수 있어 미리 시작해 정각까지 기다린다.
- 회차별로 보낸 기록이 있으면 아무것도 하지 않는다. 그래서 뒤따르는 예비 실행은 실패했을 때만 일한다.
- 메일이 나간 뒤에만 '보낸 글'로 기록하므로, 실패한 회차의 글은 빠지지 않고 다음 실행에서 나간다.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(__file__))
import mailer  # noqa: E402
from common import KST, item_keys  # noqa: E402

DATA = os.environ.get("DATA_DIR", "../data")
SENT = f"{DATA}/state/sent.json"
SLOTS = {"am": (7, 13, 8), "pm": (17, 24, 18)}  # 시작 시각, 끝 시각, 보낼 시각
KEEP_DAYS = 120
KEEP_RUNS = 28  # 앱에서 볼 수 있는 회차 수(2주)
SETUP_ERRORS = ("Secrets", "GMAIL_", "Gmail 로그인", "받는 주소")  # 다시 해도 똑같은 오류


def now():
    return datetime.now(KST)


def current_slot(t):
    return next((k for k, (a, b, _) in SLOTS.items() if a <= t.hour < b), None)


def wait_until(target):
    left = (target - now()).total_seconds()
    if left > 0:
        print(f"{target:%H:%M}까지 {left / 60:.0f}분 기다림", flush=True)
        time.sleep(left)


def attempt(label, fn, tries=3, gap=90):
    """fn 은 성공하면 None, 실패하면 이유를 돌려준다."""
    for n in range(1, tries + 1):
        err = fn()
        if not err:
            return None
        print(f"{label} 실패 ({n}/{tries}): {err}", flush=True)
        if err.startswith(SETUP_ERRORS):
            break
        if n < tries:
            time.sleep(gap)
    return err


def collect():
    env = {**os.environ, "SENT_FILE": SENT, "CACHE_FILE": f"{DATA}/cache.json"}
    r = subprocess.run([sys.executable, "scripts/collect.py"], env=env)
    return f"종료 코드 {r.returncode}" if r.returncode else None


def git(*args):
    return subprocess.run(["git", "-C", DATA, *args], capture_output=True, text=True).returncode == 0


def publish(d, run):
    """골라 담기 앱이 읽을 내용을 메일보다 먼저 올린다. 실패해도 메일은 보낸다."""
    folder = f"{DATA}/mail"
    os.makedirs(folder, exist_ok=True)
    with open(f"{folder}/{run}.json", "w", encoding="utf-8") as fp:
        json.dump({k: v for k, v in d.items() if k != "status"}, fp, ensure_ascii=False, indent=1)
    runs = sorted((f[:-5] for f in os.listdir(folder) if f != "index.json"), reverse=True)
    for old in runs[KEEP_RUNS:]:
        os.remove(f"{folder}/{old}.json")
    with open(f"{folder}/index.json", "w", encoding="utf-8") as fp:
        json.dump({"runs": runs[:KEEP_RUNS]}, fp)
    git("add", "-A", "mail")
    git("commit", "-qm", f"{run} 앱 내용")
    for _ in range(4):
        if git("push", "origin", "data"):
            return print("앱 내용을 올렸습니다.")
        time.sleep(5)
        git("pull", "--rebase", "-X", "theirs", "origin", "data") or git("rebase", "--abort")
    print("앱 내용을 올리지 못했습니다. 메일은 계속 보냅니다.")


def main():
    dry = os.environ.get("DRY_RUN") == "true"
    t = now()
    slot = current_slot(t) or ("am" if dry else None)
    if not slot:
        print("발송 시간대가 아니라 건너뜁니다.")
        return None
    run = f"{t:%Y-%m-%d}-{slot}"
    state = json.load(open(SENT, encoding="utf-8")) if os.path.exists(SENT) else {"runs": {}, "items": []}
    if run in state["runs"] and not dry:
        print(f"{run} 회차는 이미 보냈습니다.")
        return None

    target = t.replace(hour=SLOTS[slot][2], minute=0, second=0, microsecond=0)
    if not dry:
        wait_until(target - timedelta(minutes=12))
    err = attempt("수집", collect)
    if err:
        return f"수집 실패: {err}"
    d = json.load(open("out/digest.json", encoding="utf-8"))
    d["slot"], d["run"] = slot, run
    subject, body, text = mailer.build(d)
    open("out/mail-preview.html", "w", encoding="utf-8").write(body)
    print(subject)
    if dry:
        print("연습 실행: 메일을 보내지 않고 기록도 남기지 않습니다.")
        return None
    publish(d, run)
    wait_until(target)
    err = attempt("메일", lambda: mailer.send(subject, body, text))
    if err:
        return f"메일 실패: {err}"

    today = f"{now():%Y-%m-%d}"
    oldest = f"{now() - timedelta(days=KEEP_DAYS):%Y-%m-%d}"
    state["runs"] = {k: v for k, v in state["runs"].items() if k[:10] >= oldest}
    state["runs"][run] = now().isoformat(timespec="seconds")
    state["items"] = [x for x in state["items"] if x["sent"] >= oldest] + [
        {"kind": k, "title": x["title"], "keys": item_keys(k, x), "sent": today}
        for k, _ in mailer.SECTIONS for x in d[k]]
    os.makedirs(os.path.dirname(SENT), exist_ok=True)
    json.dump(state, open(SENT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return None


if __name__ == "__main__":
    sys.exit(main())
