# autoDroneNews

드론 뉴스·구인·자격시험 공지·정부 공지를 매일 모으는 자동화 프로젝트. 매일 오전 8시와 오후 6시(KST)에 메일로 보냅니다.

- `config/sources.json`: 정보원 목록
- `scripts/access_test.py`: 정보원 접속 테스트
- `.github/workflows/access-test.yml`: 위 파일이 바뀌거나 Actions에서 수동 실행하면 시험

결과는 Actions 실행 화면과 `data` 브랜치의 `access-test.md`에 남습니다. 키와 비밀번호는 저장소에 올리지 않고 GitHub Secrets에만 둡니다.

## 메일 시험

Secrets에 `GMAIL_USER`, `GMAIL_APP_PASSWORD`, `EMAIL_TO`를 넣고 **Actions → 메일 시험 → Run workflow**를 누르면 시험 메일이 갑니다.
수집 규칙(개수, 기간, 제외할 낱말)은 `config/digest.json`에서 바꿉니다.

## 정기 발송

- `정기 발송` 워크플로가 오전 8시·오후 6시에 보냅니다. 실패하면 그 자리에서 3번까지, 이후 예비 실행이 다시 시도합니다.
- GitHub 예약은 몇 시간씩 늦어질 수 있어, Claude 예약 작업이 `scripts/kick.sh`로 제시간에 깨웁니다.
- 보낸 글은 `data` 브랜치의 `state/sent.json`에 기록하고 다시 보내지 않습니다. 시험 메일은 기록하지 않습니다.
- 멈추려면 Actions → 정기 발송 → Disable workflow 를 누릅니다.

## 골라 담기 앱

`site/index.html`은 `data` 브랜치의 `mail/`을 읽어 보여 주고, 체크한 글만 밴드용으로 복사합니다. Netlify가 배포합니다.
Settings → Secrets and variables → Actions → **Variables**에 `SITE_URL`(Netlify 주소)을 넣으면 메일에 버튼이 붙습니다.
