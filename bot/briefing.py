from __future__ import annotations

import logging
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.events import EVENT_JOB_ERROR
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from slack_bolt import App

from bot.calendar import fetch_today_events
from bot.config import DEFAULT_TIMEZONE, ConfigStore, parse_hhmm, valid_timezone
from bot.timetable import format_courses, get_courses_for_date
from bot.weather import InvalidAPIKey, fetch_weather, format_weather_fields, get_weather_emoji

logger = logging.getLogger(__name__)

VERSION = "v1.0"
MAX_RETRIES = 3
BASE_DELAY = 1.0

# 마지막 발송 시각을 user_config.settings_json 에 남겨 재시작해도 중복 발송하지 않는다.
# ponytail: 전용 테이블 대신 기존 settings JSON 에 얹어 스키마 변경을 피했다.
# 다중 인스턴스로 늘리면 read-modify-write 경합이 생기니 그때 전용 테이블로 옮길 것.
LAST_BRIEF_KEY = "last_brief"

# 일시적 수집 실패(네트워크·DB)는 짧게 재시도한다.
# ponytail: 개인 브리프가 매분 잡이라 총 대기를 7초로 묶었다. 더 길게 잡으려면 잡 주기부터 늘릴 것.
COLLECT_BACKOFF = (2, 5)


def build_daily_message(
    weather: dict,
    courses: list[dict],
    timezone: str = DEFAULT_TIMEZONE,
    calendar_events: list[dict] | None = None,
) -> list[dict]:
    now = datetime.now(ZoneInfo(timezone))
    emoji = get_weather_emoji(weather["weather_id"])

    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{emoji} 오늘의 날씨 & 강의 일정 — {now:%Y년 %m월 %d일 (%a)}",
            },
        },
        {"type": "section", "fields": format_weather_fields(weather)},
        {"type": "divider"},
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*:books: 오늘의 강의*\n{format_courses(courses)}"}},
    ]

    if calendar_events:
        lines = "\n".join(
            f"`{e['time']}`  *{e['summary']}*" + (f"  _{e['location']}_" if e.get("location") else "")
            for e in calendar_events
        )
        blocks += [
            {"type": "divider"},
            {"type": "section", "text": {"type": "mrkdwn", "text": f":calendar: *오늘의 일정*\n{lines}"}},
        ]

    blocks.append({
        "type": "context",
        "elements": [{"type": "mrkdwn", "text": f"마지막 업데이트: {now:%H:%M} | {VERSION}"}],
    })
    return blocks


def post_daily_brief(app: App, channel_id: str, blocks: list[dict]) -> None:
    """지수 백오프로 재시도하며 전송한다. MAX_RETRIES 회 모두 실패하면 예외를 올린다."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            app.client.chat_postMessage(channel=channel_id, blocks=blocks, text="오늘의 날씨 & 강의 일정")
            logger.info("슬랙 메시지 전송 성공 (채널: %s)", channel_id)
            return
        except Exception as e:
            if attempt == MAX_RETRIES:
                logger.error("슬랙 전송 최종 실패: %s", type(e).__name__)
                raise
            delay = BASE_DELAY * 2 ** (attempt - 1)
            logger.warning("슬랙 전송 실패 (재시도 %d/%d, %.1fs 후): %s", attempt, MAX_RETRIES, delay, type(e).__name__)
            time.sleep(delay)


def build_brief(
    api_key: str,
    db_path: str | None,
    city: str,
    timezone: str = DEFAULT_TIMEZONE,
    user_id: str | None = None,
) -> list[dict]:
    """날씨 + 시간표 + 캘린더를 모은 슬랙 블록. user_id 가 없으면 공용 시간표."""
    weather = fetch_weather(city, api_key)
    courses = get_courses_for_date(db_path, datetime.now(ZoneInfo(timezone)).date(), user_id)
    return build_daily_message(
        weather,
        courses,
        timezone=timezone,
        calendar_events=fetch_today_events(timezone=timezone, user_id=user_id),
    )


def run_brief(
    app,
    channel: str,
    api_key: str,
    db_path: str | None,
    city: str,
    timezone: str = DEFAULT_TIMEZONE,
    user_id: str | None = None,
) -> bool:
    """브리프를 만들어 channel 로 전송한다."""
    logger.info("데일리 브리프 실행 시작: channel=%s user=%s", channel, user_id)
    try:
        blocks = _collect_brief(api_key, db_path, city, timezone, user_id)
    except Exception as e:
        logger.error("브리프 정보 수집 실패: %s user=%s", type(e).__name__, user_id)
        _notify_error(app, channel, "브리프 정보 수집 실패")
        if isinstance(e, InvalidAPIKey):
            raise  # 재시도해도 소용없다. 위로 올려 스케줄 잡을 중단시킨다
        return False

    try:
        post_daily_brief(app, channel, blocks)
        return True
    except Exception as e:
        logger.error("메시지 전송 최종 실패: %s user=%s", type(e).__name__, user_id)
        return False


def _collect_brief(
    api_key: str,
    db_path: str | None,
    city: str,
    timezone: str,
    user_id: str | None,
) -> list[dict]:
    """일시적 실패는 재시도한다. InvalidAPIKey 는 재시도해도 소용없으니 바로 올린다."""
    for wait in (*COLLECT_BACKOFF, None):
        try:
            return build_brief(api_key, db_path, city, timezone, user_id)
        except InvalidAPIKey:
            raise
        except Exception as e:
            if wait is None:
                raise
            logger.warning("브리프 정보 수집 실패, %s초 후 재시도: %s user=%s", wait, type(e).__name__, user_id)
            time.sleep(wait)


def _run_due_user_briefs(app, config_store: ConfigStore, api_key: str, db_path: str | None) -> None:
    try:
        configs = config_store.list_all()
    except Exception as e:
        logger.error("유저 설정 목록 조회 실패: %s", type(e).__name__)
        return

    for config in configs:
        user_id = config["slack_user_id"]
        key = _due_key(config)
        if key is None or config.get("settings", {}).get(LAST_BRIEF_KEY) == key:
            continue
        logger.info("유저 브리프 발송 시도: %s %s", user_id, key)
        try:
            sent = run_brief(
                app,
                user_id,
                api_key,
                db_path,
                config.get("city") or "Seoul",
                valid_timezone(config.get("timezone")),
                user_id,
            )
        except InvalidAPIKey:
            raise  # 나머지 사용자도 어차피 실패한다. 잡을 중단시킨다
        except Exception as e:
            logger.error("유저 브리프 발송 실패: %s user=%s", type(e).__name__, user_id)
            continue
        if sent:
            config_store.set(user_id, settings={LAST_BRIEF_KEY: key})


def _due_key(config: dict) -> str | None:
    """지금이 이 유저의 알림 시각이면 '날짜 시각' 키를, 아니면 None 을 반환."""
    notify_time = str(config.get("notify_time", ""))[:5]
    now = datetime.now(ZoneInfo(valid_timezone(config.get("timezone"))))
    return f"{now:%Y-%m-%d} {notify_time}" if notify_time == f"{now:%H:%M}" else None


def _notify_error(app, channel_id: str, message: str) -> None:
    try:
        app.client.chat_postMessage(channel=channel_id, text=f":rotating_light: [오류] {message}")
    except Exception:
        pass


def _stop_job_on_invalid_key(scheduler: BackgroundScheduler):
    """키가 거부되면 매분 재시도해도 소용없으니 그 잡을 지운다."""

    def listener(event) -> None:
        if isinstance(event.exception, InvalidAPIKey):
            logger.error("OpenWeather 키 오류로 잡 중단: %s (%s)", event.job_id, event.exception)
            scheduler.remove_job(event.job_id)

    return listener


def create_scheduler(
    app,
    channel_id: str,
    api_key: str,
    db_path: str | None,
    city: str,
    notify_time: str,
    config_store: ConfigStore | None = None,
) -> BackgroundScheduler:
    parsed = parse_hhmm(notify_time)
    if parsed is None:
        raise ValueError("notify_time must be HH:MM")
    hour, minute = parsed

    scheduler = BackgroundScheduler(timezone=DEFAULT_TIMEZONE)
    scheduler.add_listener(_stop_job_on_invalid_key(scheduler), EVENT_JOB_ERROR)
    scheduler.add_job(
        run_brief,
        trigger=CronTrigger(hour=hour, minute=minute, timezone=DEFAULT_TIMEZONE),
        args=[app, channel_id, api_key, db_path, city],
        id="daily_brief",
        replace_existing=True,
        misfire_grace_time=300,
        max_instances=1,
    )
    logger.info("스케줄러 등록: 매일 %02d:%02d", hour, minute)

    if config_store is not None:
        scheduler.add_job(
            _run_due_user_briefs,
            trigger=CronTrigger(second=0, timezone=DEFAULT_TIMEZONE),
            args=[app, config_store, api_key, db_path],
            id="user_daily_briefs",
            replace_existing=True,
            misfire_grace_time=30,
            max_instances=1,
        )
        logger.info("사용자별 데일리 브리프 스케줄러 등록 완료")
    return scheduler
