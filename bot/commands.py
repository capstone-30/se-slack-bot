import logging
from contextlib import contextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo

from slack_bolt import App

from bot.briefing import build_brief
from bot.config import ConfigStore, is_valid_timezone, parse_hhmm, valid_timezone
from bot.timetable import (
    SCHEDULE_ACTIONS,
    apply_schedule_action,
    build_course_list_message,
    build_schedule_message,
    get_all_courses_for_user,
    get_courses_for_date,
    parse_date_arg,
)
from bot.weather import build_weather_message, fetch_weather

logger = logging.getLogger(__name__)

WEATHER_COMMANDS = ("/날씨", "/날씨1", "/weather")
SCHEDULE_COMMANDS = ("/시간표", "/시간표1", "/schedule")
CONFIG_COMMANDS = ("/설정", "/설정1", "/config")
HELP_COMMANDS = ("/도움말", "/bot-help")
BRIEF_COMMANDS = ("/브리핑", "/브리핑1", "/brief")

HELP_TEXT = (
    "*:robot_face: Slack Weather & Schedule Bot 도움말*\n\n"
    "• `/weather`, `/날씨 [도시명]` — 실시간 날씨 조회 (기본: 설정된 도시)\n"
    "• `/schedule`, `/시간표 [오늘|내일|YYYY-MM-DD]` — 강의 목록 조회\n"
    "• `/schedule 추가`, `/시간표 추가 <요일> <시작> <종료> <과목명> [장소] [교수] [메모]` — 개인 시간표 추가\n"
    "• `/schedule 수정`, `/시간표 수정 <ID> <field=value>...` — 개인 시간표 수정\n"
    "• `/schedule 삭제`, `/시간표 삭제 <ID>` — 개인 시간표 삭제\n"
    "• `/schedule 목록`, `/시간표 목록` — 등록한 개인 일정과 ID 조회\n"
    "• `/config`, `/설정 [도시] [HH:MM] [timezone]` — 위치, 알림 시각, 타임존 변경\n"
    "• `/브리핑`, `/brief` — 날씨 + 시간표 + 캘린더 즉시 조회\n"
    "• `/bot-help`, `/도움말` — 이 메시지 표시"
)


def build_help_message() -> list[dict]:
    return [{"type": "section", "text": {"type": "mrkdwn", "text": HELP_TEXT}}]


def _reply(respond, **kwargs) -> None:
    """슬래시 커맨드 응답은 항상 본인에게만 보인다."""
    respond(response_type="ephemeral", **kwargs)


@contextmanager
def _warn_on_error(respond, message: str):
    """실패하면 경고로 응답한다. 입력 오류(ValueError)는 그 메시지를 그대로 보여준다."""
    try:
        yield
    except ValueError as e:
        _reply(respond, text=f":warning: {e}")
    except Exception as e:
        logger.error("%s: %s", message, e)
        _reply(respond, text=f":warning: {message}: {e}")


def register_commands(app: App, config_store: ConfigStore, api_key: str, db_path: str | None = None) -> None:

    def cmd_weather(ack, respond, command):
        ack()
        user_id = command["user_id"]
        text = command.get("text", "").strip()
        logger.info("슬래시 커맨드 수신: %s user=%s", command.get("command"), user_id)

        with _warn_on_error(respond, "날씨 정보를 가져올 수 없습니다"):
            city = text or config_store.get(user_id)["city"]
            _reply(respond, blocks=build_weather_message(fetch_weather(city, api_key)))

    def cmd_schedule(ack, respond, command):
        ack()
        user_id = command["user_id"]
        text = command.get("text", "").strip()
        logger.info("슬래시 커맨드 수신: %s user=%s text=%s", command.get("command"), user_id, text)

        action = next((a for a in SCHEDULE_ACTIONS if text.startswith(a)), None)
        if action == "목록":
            with _warn_on_error(respond, "시간표를 불러올 수 없습니다"):
                _reply(respond, blocks=build_course_list_message(get_all_courses_for_user(user_id, db_path)))
            return
        if action:
            with _warn_on_error(respond, f"시간표를 {action}할 수 없습니다"):
                _reply(respond, text=apply_schedule_action(action, text, db_path, user_id))
            return

        with _warn_on_error(respond, "시간표를 불러올 수 없습니다"):
            today = _today(config_store.get(user_id).get("timezone"))
            target, label = parse_date_arg(text.lower(), today)
            courses = get_courses_for_date(db_path, target, user_id)
            _reply(respond, blocks=build_schedule_message(courses, label))

    def cmd_config(ack, respond, say, command):
        ack()
        user_id = command["user_id"]
        parts = command.get("text", "").strip().split()
        logger.info("슬래시 커맨드 수신: %s user=%s parts=%s", command.get("command"), user_id, parts)

        config = config_store.get(user_id)
        city = parts[0] if parts else config["city"]
        notify_time = parts[1] if len(parts) >= 2 else str(config["notify_time"])[:5]
        timezone = parts[2] if len(parts) >= 3 else config["timezone"]
        summary = f"• 도시: *{city}*\n• 알림 시각: *{notify_time}*\n• 타임존: *{timezone}*"

        if not parts:
            _reply(
                respond,
                text=(
                    f":gear: 현재 설정\n{summary}\n\n"
                    "변경하려면 `/config Seoul 07:00 Asia/Seoul` 또는 `/설정 Seoul 07:00 Asia/Seoul` 형식으로 입력하세요."
                ),
            )
            return

        with _warn_on_error(respond, "설정 저장 실패"):
            if parse_hhmm(notify_time) is None:
                raise ValueError("시각 형식이 올바르지 않습니다 (예: 07:00)")
            if not is_valid_timezone(timezone):
                raise ValueError("타임존 형식이 올바르지 않습니다 (예: Asia/Seoul)")

            config_store.set(user_id, city=city, notify_time=notify_time, timezone=timezone)
            _reply(respond, text=f":white_check_mark: 설정이 저장되었습니다.\n{summary}")
            try:
                say(channel=user_id, text=f":bell: 알림 설정 변경 완료 — {city}, 매일 {notify_time} ({timezone})")
            except Exception:
                pass

    def cmd_help(ack, respond):
        ack()
        logger.info("슬래시 커맨드 수신: 도움말")
        _reply(respond, blocks=build_help_message())

    def cmd_brief(ack, respond, command):
        ack()
        user_id = command["user_id"]
        logger.info("슬래시 커맨드 수신: 브리핑 user=%s", user_id)

        config = config_store.get(user_id)
        with _warn_on_error(respond, "브리핑을 가져올 수 없습니다"):
            blocks = build_brief(
                api_key,
                db_path,
                config.get("city") or "Seoul",
                valid_timezone(config.get("timezone")),
                user_id,
            )
            _reply(respond, blocks=blocks)

    handlers = (
        (WEATHER_COMMANDS, cmd_weather),
        (SCHEDULE_COMMANDS, cmd_schedule),
        (CONFIG_COMMANDS, cmd_config),
        (HELP_COMMANDS, cmd_help),
        (BRIEF_COMMANDS, cmd_brief),
    )
    for command_names, handler in handlers:
        for command_name in command_names:
            app.command(command_name)(handler)


def _today(timezone: str | None) -> date:
    return datetime.now(ZoneInfo(valid_timezone(timezone))).date()
