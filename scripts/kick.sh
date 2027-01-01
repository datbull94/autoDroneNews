#!/bin/bash
# Claude 예약 작업이 실행한다. GitHub 예약은 몇 시간씩 늦어져서, 정기 발송을 직접 깨운다.
# 이미 보낸 회차면 아무것도 하지 않는다.
# 마지막 줄: SENT(이미 보냄/발송 확인) / STARTED(시작됨, 정각에 발송) / FAILED <이유> / SKIP(발송 시간대 아님)
set -u
R=repos/datbull94/autoDroneNews; W=$R/actions/workflows/daily.yml
H=$((10#$(TZ=Asia/Seoul date +%H)))
if [ $H -ge 7 ] && [ $H -lt 13 ]; then S=am; T=8; elif [ $H -ge 17 ]; then S=pm; T=18; else S=; fi
[ -z "$S" ] && [ "${1:-}" != "--test" ] && { echo "SKIP 발송 시간대가 아님"; exit 0; }
RUN=$(TZ=Asia/Seoul date +%Y-%m-%d)-${S:-none}
sent() { git fetch -q --depth 1 origin data && git show FETCH_HEAD:state/sent.json | grep -q "\"$RUN\""; }
latest() { gh api "$W/runs?event=workflow_dispatch&per_page=1" --jq '.workflow_runs[0].id // 0'; }

sent && { echo "SENT $RUN"; exit 0; }
OLD=$(latest) ID=
for _ in 1 2 3; do
  if gh api -X POST "$W/dispatches" -f ref=main -F 'inputs[dry_run]=false'; then
    for _ in $(seq 1 12); do sleep 5; N=$(latest); [ "$N" != "$OLD" ] && { ID=$N; break 2; }; done
  fi
  sleep 10
done
[ -z "$ID" ] && { echo "FAILED GitHub 실행을 시작하지 못함"; exit 1; }
echo "실행 $ID 시작"
# 정각 전이면 발송은 GitHub가 시간에 맞춰 한다. 정각이 지났으면 결과까지 확인한다.
[ -n "$S" ] && [ $H -lt $T ] && { echo "STARTED $RUN"; exit 0; }
for _ in $(seq 1 55); do
  [ "$(gh api $R/actions/runs/$ID --jq .status)" = completed ] && break
  sleep 10
done
C=$(gh api $R/actions/runs/$ID --jq '.conclusion // "진행 중"')
[ "${1:-}" = "--test" ] && { echo "TEST $C"; exit 0; }
sent && echo "SENT $RUN" || { echo "FAILED 실행 결과: $C"; exit 1; }
