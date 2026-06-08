# 기술 구조 — SlackBot

## 저장소 구조

- 코드·테스트·CI·문서는 하나의 Git 저장소에서 관리한다. 기존 코드 저장소 `SE-SlackBot/main`을 기준으로 코드 저장소의 커밋 이력을 보존하고, 문서 저장소는 파일만 통합한다.
- 실행 코드(`main.py`, `bot/`), 테스트(`tests/`), 의존성 파일과 `.github/workflows/`는 루트에 둔다.
- [프로젝트 소개](../../README.md)의 이미지는 `docs/features/assets/`, 구조도는 `docs/architecture/assets/`에 둔다. 문서 분류는 [문서 목차](../README.md)를 따른다.
- 설치·실행·테스트 명령은 저장소 루트를 기준으로 하고, 내부 문서와 코드 참조는 상대 경로를 사용한다.

## 구현 방향

- [main.py](../../main.py) 한 프로세스에서 Slack Bolt(메인 스레드), APScheduler `BackgroundScheduler`, FastAPI ICS(daemon thread + uvicorn)를 실행한다. `SLACK_APP_TOKEN`이 있으면 Socket Mode, 없으면 HTTP `PORT`(기본 3001), ICS는 `API_PORT`(기본 3000)다.
- 부팅 순서는 env·알림 시각 검증 → DB 초기화·샘플 처리 → 커맨드 등록 → 스케줄러 → API 스레드 → Slack 앱이다.
- 단일 프로세스 구조로 배포하며 코드는 [`bot/`](../../bot/) 아래 평평한 모듈 파일로 둔다.
- 브리프 수집 실패는 `briefing.COLLECT_BACKOFF`(2·5초)로 2회 재시도하고, `InvalidAPIKey`는 재시도 없이 위로 올린다.
- 날씨 캐시는 프로세스 메모리, 개인 브리프는 매분 폴링, 중복 방지는 기존 `user_config.settings_json.last_brief`(사용자당 1건, 정리 없음)를 사용한다. 실행 설정과 운영 절차는 [운영 가이드](../operations/README.md)를 따른다.

## 모듈별 책임

| 파일 | 책임 |
| --- | --- |
| [`bot/api.py`](../../bot/api.py) | FastAPI ICS 다운로드(`/calendar/{slack_user_id}.ics`), `/health`와 ICS 생성 |
| [`bot/briefing.py`](../../bot/briefing.py) | 공용·개인 브리프 조합, 메시지 포맷, 예약, 재시도와 Slack 전송 |
| [`bot/calendar.py`](../../bot/calendar.py) | Google Calendar 읽기와 OAuth 토큰 저장·갱신 |
| [`bot/commands.py`](../../bot/commands.py) | Slack 슬래시 커맨드 등록과 도움말 |
| [`bot/config.py`](../../bot/config.py) | 사용자 알림 설정(`ConfigStore`), 타임존 규칙과 시각 파싱 |
| [`bot/database.py`](../../bot/database.py) | SQLite·PostgreSQL 연결과 SQL 플레이스홀더 |
| [`bot/timetable.py`](../../bot/timetable.py) | 시간표 DB 저장·조회, 입력 파싱·검증과 메시지 포맷 |
| [`bot/weather.py`](../../bot/weather.py) | OpenWeather 수집, 캐시와 날씨 메시지 포맷 |

## 단계별 계획

1. 시간표 CSV: 입출력 경로를 결정한 뒤 [`bot/timetable.py`](../../bot/timetable.py)에 대량 삽입, 표준 라이브러리 `csv`로 직렬화를 구현한다.

## 검증 전략

실행 명령은 [README 테스트](../../README.md#테스트)를 따른다.

- [CI](../../.github/workflows/ci.yml)는 [Python 3.13.18](../../.python-version)에서 `uv sync --locked` → `uv pip check` → `compileall` → `pytest`를 실행한다. 변경 모듈에 대응하는 [tests](../../tests)에서 [완료 기준](../features/requirements.md#완료-기준)을 검증한다.
- 스키마 변경 시 `CREATE TABLE IF NOT EXISTS`만으로 기존 DB 컬럼이 추가되지 않으므로 수동 `ALTER TABLE` 절차를 PR에 포함한다.
- `ponytail:` 주석은 명시된 확장 조건이 성립할 때만 재검토한다.

## 리스크 및 미결정

- CSV 경로 미정: ICS 옆 API 또는 슬래시 커맨드 붙여넣기. Slack 파일 업로드는 추가 스코프가 필요하다.
- 인스턴스는 1개 전제다. 늘리려면 날씨 캐시를 DB로 옮기고 `last_brief`의 read-modify-write 경합을 먼저 없앤다.
- 개인 DM은 `im:write`가 없으면 실패한다. 날씨 401로 제거된 잡은 키 수정 후 프로세스를 재시작해야 재등록된다.
- FastAPI 데몬 스레드는 Slack 메인 스레드 종료 시 함께 종료된다. `/health`는 Slack 앱 상태를 보증하지 않는다.
- ICS 날짜를 서버 로컬 날짜로 계산하면 UTC 환경에서 첫 회차가 한 주 어긋날 수 있다. 요구사항의 날짜·UID 계약을 유지한다.

## 시스템 구성

<p align="center">
  <img src="../features/assets/project-overview.svg" width="100%" alt="날씨와 일정을 모아 Slack 데일리 브리프와 ICS 캘린더로 제공하는 프로젝트 흐름"/>
</p>

<p align="center">
  <img src="assets/system-architecture.svg" width="100%" alt="Slack Weather & Schedule Bot 시스템 아키텍처"/>
</p>

이 구조는 소규모 팀에서도 실행과 운영을 단순하게 유지하면서, Slack 명령 처리·예약 브리프·ICS 제공을 역할별로 분리하기 위해 선택했습니다.

또한 SQLite와 PostgreSQL을 함께 지원해 로컬 개발과 운영 환경을 같은 코드베이스로 대응하고, 외부 API 연동을 모듈화해 변경과 장애 대응이 쉽도록 구성했습니다.
