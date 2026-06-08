# Slack 명령과 ICS 구독 — SlackBot

명령 인자는 [시간표 규칙](../features/requirements.md#커맨드시간표)을, 구독 경로와 일정 식별자는 [ICS 계약](../features/requirements.md#ics저장소기동)을 따릅니다.

## 명령어

| 명령어 | 설명 |
| --- | --- |
| `/weather [도시]` | 현재 날씨와 강수확률 |
| `/schedule [오늘\|내일\|YYYY-MM-DD]` | 날짜별 시간표 |
| `/schedule 추가 <요일> <시작> <종료> <과목> [장소] [교수] [메모]` | 일정 추가 |
| `/schedule 수정 <ID> <field=value>...` | 일정 수정 |
| `/schedule 삭제 <ID>` | 일정 삭제 |
| `/schedule 목록` | 등록한 개인 일정과 ID 조회 |
| `/config [도시] [HH:MM] [timezone]` | 알림 설정 조회·변경 |
| `/brief` | 날씨·시간표·캘린더 즉시 조회 |
| `/bot-help` | 도움말 |

`/날씨`, `/시간표`, `/설정`, `/브리핑`, `/도움말`과 `/날씨1` 같은 숫자 접미 별칭도 지원합니다.

```text
/시간표 추가 월 09:00 10:30 알고리즘 공학관401호 박교수
/시간표 수정 12 room="공학관 301호" start=10:00
/설정 Seoul 07:00 Asia/Seoul
```

## 캘린더 연동

Google Calendar 연결은 [사용자별 OAuth 인증](../operations/README.md#google-calendar-선택)을 따릅니다.
시간표를 외부 캘린더에서 구독하려면 ICS API 주소를 등록합니다.

```text
http://localhost:3000/calendar/{slack_user_id}.ics?token={해당 멤버의 토큰}
```

외부에서는 HTTPS 주소만 사용하고 프록시 로그에서 쿼리 문자열을 제외합니다. [운영 가이드](../operations/README.md#환경-변수)에 따라 멤버별로 새 구독 URL을 등록합니다. 연결 오류는 [트러블슈팅](../operations/README.md#트러블슈팅)을 참고합니다.
