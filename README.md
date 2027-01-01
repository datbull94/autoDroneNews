# autoDroneNews

드론 뉴스·구인·자격시험 공지·정부 공지를 매일 모으는 자동화 프로젝트. 현재 단계는 **접속 테스트**입니다.

- `config/sources.json`: 정보원 목록
- `scripts/access_test.py`: 정보원 접속 테스트
- `.github/workflows/access-test.yml`: 위 파일이 바뀌거나 Actions에서 수동 실행하면 시험

결과는 Actions 실행 화면과 `data` 브랜치의 `access-test.md`에 남습니다. 키와 비밀번호는 저장소에 올리지 않고 GitHub Secrets에만 둡니다.

## 메일 시험

Secrets에 `GMAIL_USER`, `GMAIL_APP_PASSWORD`, `EMAIL_TO`를 넣고 **Actions → 메일 시험 → Run workflow**를 누르면 시험 메일이 갑니다.
수집 규칙(개수, 기간, 제외할 낱말)은 `config/digest.json`에서 바꿉니다.
