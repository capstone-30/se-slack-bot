# Slack Weather & Schedule Bot

## 소개

날씨·강의 시간표·Google Calendar 일정을 지정 시각에 Slack으로 보내는 개인 일정 봇입니다. Slack 명령어로 시간표를 관리하고 ICS 캘린더로 구독할 수 있습니다.

[시작하기](#시작하기) · [사용 방법](#사용-방법) · [테스트](#테스트) · [관련 문서](#관련-문서)

### 핵심 기능

지정 시각에 날씨와 일정을 한 번에 받고, 슬래시 명령으로 개인 시간표를 관리합니다.

<p align="center">
  <img src="docs/features/assets/core-features.svg" width="100%" alt="데일리 브리프, 슬래시 커맨드, 개인 시간표, Google Calendar 연동, 장애 대응 핵심 기능"/>
</p>

### 주요 화면

<p align="center">
  <img src="docs/features/assets/service-preview.png" width="100%" alt="Slack에서 전송된 날씨, 강의 및 일정 데일리 브리프"/>
</p>

## 기술 스택

Python 3.13.18 · Slack Bolt · FastAPI · APScheduler · SQLite 또는 PostgreSQL. [의존성](pyproject.toml)

### 아키텍처

Slack 명령 처리, 예약 발송과 ICS API가 한 프로세스에서 실행됩니다. [기술 구조](docs/architecture/overview.md) · [구조도](docs/architecture/assets/system-architecture.svg)

## 시작하기

저장소 루트에서 `mise install`과 `mise run setup`을 순서대로 실행합니다. [작업 목록](mise.toml)은 `mise tasks`로 확인하고 기본 검사는 `mise run check`로 실행합니다.

### 사전 요구사항

[Python 3.13.18](.python-version), [Slack 앱과 명령어 등록](docs/operations/README.md#slack-app-설정), OpenWeatherMap API 키가 필요합니다.

### 설치 및 실행

`mise run setup`에서 가상환경과 개발 의존성을 준비합니다.

```sh
cp -n .env.example .env
```

`.env`에 [필수 환경 변수](docs/operations/README.md#환경-변수)를 입력합니다. 로컬에서 Socket Mode를 사용하려면 `SLACK_APP_TOKEN`도 설정합니다.

```sh
mise run dev
```

## 사용 방법

Slack에서 `/bot-help`로 명령 목록을 확인합니다. `/brief`를 입력하면 날씨와 오늘의 일정이 표시됩니다. [전체 명령어](docs/api/README.md#명령어) · [캘린더 연동](docs/api/README.md#캘린더-연동)

## 테스트

```bash
mise run test
```

[검증 전략과 CI](docs/development/README.md)

## 관련 문서

[프로젝트 문서 목차](docs/README.md)에서 설계, 개발과 검증, 기능, API, 설계 결정, 운영 자료를 찾을 수 있다.

[작업 지침](AGENTS.md) · [팀 구성](docs/README.md#팀-구성) · [동작 계약](docs/features/requirements.md) · [실행과 운영](docs/operations/README.md)
