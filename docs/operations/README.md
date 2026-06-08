# 실행 환경과 운영 — SlackBot

`main.py` 하나가 Slack 앱, 스케줄러, ICS API를 한 프로세스로 실행한다.
인스턴스는 1개만 유지한다. 중복 방지와 날씨 캐시가 프로세스 메모리에 있어 2개 이상 실행하면 브리프가 중복 발송된다.
시스템 계약은 [요구사항](../features/requirements.md), 모듈 구조는 [기술 구조](../architecture/overview.md#구현-방향), 사용자용 요약은 [README.md](../../README.md)에서 확인한다.

## 로컬 실행

설치·실행은 [README 시작하기](../../README.md#시작하기)를 따른다. `.env`는 `load_dotenv()`가 읽는다.

로컬에서는 `SLACK_APP_TOKEN`(`xapp-`)을 넣어 Socket Mode로 실행하면 공인 URL이나 터널링 없이 사용할 수 있다.

### 환경 변수

| 변수 | 필수 | 기본값 / 용도 |
| --- | --- | --- |
| `SLACK_BOT_TOKEN` | 예 | Slack Bot Token |
| `SLACK_SIGNING_SECRET` | 예 | 요청 서명 검증 |
| `OPENWEATHER_API_KEY` | 예 | OpenWeatherMap API 키 |
| `SLACK_CHANNEL_ID` | 예 | 공용 데일리 브리프 채널 |
| `SLACK_APP_TOKEN` | 아니요 | 설정 시 Socket Mode |
| `NOTIFY_TIME` | 아니요 | 공용 브리프 시각, `07:00` |
| `DEFAULT_CITY` | 아니요 | 공용 브리프 도시, `Seoul` |
| `DATABASE_URL` | 아니요 | 설정 시 PostgreSQL 사용 (`DB_PATH`보다 우선) |
| `DB_PATH` | 아니요 | SQLite 경로, `./data/bot.db` |
| `CALENDAR_ACCESS_TOKEN_<Slack 멤버 ID>` | 아니요 | 예를 들어 U123ABC의 구독은 `CALENDAR_ACCESS_TOKEN_U123ABC`로 설정한다. 기존 공용 `CALENDAR_ACCESS_TOKEN`은 제거하고 멤버마다 `openssl rand -hex 32`로 다른 값을 생성한다. 재시작 후 본인에게만 새 구독 URL을 전달해 재등록한다. |
| `GOOGLE_TOKEN_DIR` | 아니요 | OAuth 토큰 경로, `./data/google_tokens` |
| `PORT` | 아니요 | Slack HTTP 포트, `3001` |
| `API_PORT` | 아니요 | ICS API 포트, `3000` |
| `DEBUG` | 아니요 | 설정 시 DEBUG 로그 |

## Slack App 설정

| 항목 | 값 |
|---|---|
| Bot Token Scopes | `chat:write`, `commands`, `im:write` |
| Slash Commands | 쓸 이름을 전부 등록 (`/weather` `/schedule` `/config` `/brief` `/bot-help` + 한글·숫자 별칭) |
| Request URL (HTTP 모드) | `https://<도메인>/slack/events` |
| Socket Mode | `SLACK_APP_TOKEN` 설정 시. Request URL 불필요 |

`im:write`가 없으면 사용자별 데일리 브리프(DM)와 `/config` 확인 메시지가 전부 실패한다. 코드에 별칭을 추가해도 Slack App에 같은 이름을 등록하지 않으면 호출되지 않는다.

## Google Calendar (선택)

OAuth 클라이언트 파일 `credentials.json`을 프로젝트 루트에 두고 **사용자별로 1회** 인증한다. 브라우저가 열리므로 로컬에서 실행한다.

OAuth 동의 화면이 "테스트" 상태면 인증할 Google 계정을 Google Cloud Console의 **테스트 사용자**로 먼저 추가해야 한다. 빠뜨리면 인증 단계에서 액세스 차단 오류가 난다. `SLACK_USER_ID`는 Slack 프로필 → `...` 더보기 → 멤버 ID 복사로 얻는 `U`로 시작하는 값이다.

```bash
uv run --locked python -c "from dotenv import load_dotenv; load_dotenv(); from bot.calendar import authorize_user; authorize_user('SLACK_USER_ID')"
```

토큰 저장 위치는 `DATABASE_URL` 유무로 갈린다(요구사항 참고). 파일로 만든 토큰을 PostgreSQL로 옮기려면:

```bash
uv run --locked python scripts/upload_google_token.py <slack_user_id>
```

미인증·조회 실패는 빈 일정으로 처리되고 날씨·시간표 브리프는 그대로 나간다.

## 운영 점검

```bash
curl -s localhost:3000/health           # {"status":"ok"}
sqlite3 data/bot.db "select slack_user_id,city,notify_time,timezone from user_config"
```

- `DEBUG=1`을 `.env`에 넣고 재시작하면 DEBUG 로깅(날씨 API 원본 응답 포함)이 켜진다.
- 인스턴스는 항상 1개만 유지한다. 2개 이상 실행하면 브리프가 중복 발송된다.
- `.env`, `credentials.json`, `data/`, OAuth 토큰(`token*.json`)은 커밋하지 않는다(`.gitignore` 적용됨).

### 트러블슈팅

| 증상 | 점검 |
|---|---|
| 부팅 직후 종료 | 필수 env 4개(`SLACK_BOT_TOKEN` `SLACK_SIGNING_SECRET` `OPENWEATHER_API_KEY` `SLACK_CHANNEL_ID`) 또는 `NOTIFY_TIME` 형식. 로그에 이유가 남는다 |
| 커맨드 무응답 (`dispatch_failed`) | Slack App에 그 이름이 등록됐는지, Request URL이 `/slack/events`인지, Socket Mode면 `SLACK_APP_TOKEN`이 맞는지 |
| 공용 브리프만 오고 DM은 안 옴 | `im:write` 스코프, `user_config`에 레코드가 있는지(`/config` 1회 실행 필요) |
| 브리프가 두 번 옴 | 인스턴스가 2개거나 알림 시각 직전에 재시작됨. 중복 방지는 프로세스 메모리다 |
| ICS가 `403` | 멤버 ID, 해당 멤버의 환경 변수와 구독 URL 토큰을 확인한다. |
| 캘린더 일정만 비어 있음 | 해당 사용자 토큰 미인증·만료. `bot.calendar` 로거를 본다. 브리프 자체는 정상 동작 |
