# SlackBot 작업 지침

## 프로젝트 범위

한 워크스페이스에서 날씨와 개인 일정을 Slack으로 제공한다. 코드·테스트·CI·문서를 이 저장소에서 함께 관리한다.

## 작업별 참고 문서

작업 전 [요구사항](docs/features/requirements.md)과 [기술 구조](docs/architecture/overview.md)를 순서대로 읽는다. 두 문서가 충돌하면 요구사항을 우선하고, 구조와 검증 전략은 기술 구조 문서를 따른다.

[문서 목차](docs/README.md)에서 작업에 필요한 자료를 찾고, 문서를 수정할 때는 [작성·관리 기준](docs/development/documentation.md)을 따른다.

명령과 ICS는 [사용 계약](docs/api/README.md), 별칭과 인자 처리는 [명령 구현](bot/commands.py), 실행 환경과 운영은 [운영 가이드](docs/operations/README.md)를 확인한다.

## 변경 규칙

- 동작을 바꿀 때는 관련 명세를 먼저 갱신하고 테스트를 함께 수정한다.
- 명령을 추가하면 Slack 앱 등록과 도움말의 일치 여부를 확인한다. Google Calendar 연동은 읽기 전용으로 유지한다.

## 실행과 검증

루트에서 `mise tasks`로 [작업 목록](mise.toml)을 확인하고 `mise run check`로 기본 검사를 실행한다.

[시작하기](README.md#시작하기)와 [테스트](README.md#테스트)를 기준으로 변경 범위에 맞게 검증한다.

저장소 루트에서 개발 의존성을 설치하고 `mise run test`를 실행한다. [검증 전략과 CI](docs/development/README.md)에서 대상 버전과 검사 항목을 확인한다.

문서 변경 시 목차와 본문에서 파일과 제목으로 연결되는 링크를 확인한다.

## 완료 기준

단위 테스트 결과와 실제 Slack 전송·캘린더 연동 결과를 구분한다. 실행한 검사와 결과, 확인하지 못한 항목을 보고한다.
