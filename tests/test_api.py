import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from fastapi import HTTPException
from icalendar import Calendar

from bot.api import SEOUL, _verify_calendar_token, build_ics as _build_ics, create_api
from bot.timetable import (
    DAYS,
    apply_schedule_action,
    get_all_courses_for_user,
    init_db,
)

MONDAY_COURSE = {
    "id": 1,
    "slack_user_id": "U_001",
    "course_name": "알고리즘",
    "day_of_week": "Mon",
    "start_time": "09:00",
    "end_time": "10:30",
    "room": "101",
    "professor": "박교수",
    "memo": "",
}


def test_calendar_token_is_bound_to_one_member(monkeypatch):
    monkeypatch.setenv("CALENDAR_ACCESS_TOKEN", "legacy")
    monkeypatch.setenv("CALENDAR_ACCESS_TOKEN_U123", "first")
    monkeypatch.setenv("CALENDAR_ACCESS_TOKEN_U456", "second")
    monkeypatch.delenv("CALENDAR_ACCESS_TOKEN_U789", raising=False)
    _verify_calendar_token("U123", "first")
    for member, token in [
        ("U123", ""), ("U123", "한글"), ("U456", "first"),
        ("U789", "legacy"), ("U123=", "first"),
    ]:
        with pytest.raises(HTTPException) as exc:
            _verify_calendar_token(member, token)
        assert exc.value.status_code == 403


def test_calendar_response_protects_private_data(monkeypatch):
    monkeypatch.setenv("CALENDAR_ACCESS_TOKEN_U123", "first")
    endpoint = next(route.endpoint for route in create_api().routes if route.path.startswith("/calendar/"))
    monkeypatch.setattr("bot.api.get_all_courses_for_user", lambda member: [])
    assert endpoint("U123", "first").headers["cache-control"] == "no-store"

    def unavailable(member):
        raise RuntimeError("private details")

    monkeypatch.setattr("bot.api.get_all_courses_for_user", unavailable)
    with pytest.raises(HTTPException) as exc:
        endpoint("U123", "first")
    assert exc.value.status_code == 500
    assert "private details" not in exc.value.detail


def test_build_ics_uses_stable_uid():
    courses = [MONDAY_COURSE]

    first = _build_ics(courses)
    second = _build_ics(courses)

    assert first == second
    assert b"UID:" in first


def _tz_with_other_date(seoul_today) -> str:
    """지금 서울과 날짜가 다른 타임존. UTC-12 / UTC+14 중 하나는 항상 다르다."""
    return next(
        tz for tz in ("Etc/GMT+12", "Pacific/Kiritimati")
        if datetime.now(ZoneInfo(tz)).date() != seoul_today
    )


def test_build_ics_dtstart_은_서울_날짜_기준(monkeypatch):
    """서버 로컬 날짜로 잡으면 요일 하나의 첫 회차가 한 주 어긋난다."""
    seoul_today = datetime.now(SEOUL).date()
    monkeypatch.setenv("TZ", _tz_with_other_date(seoul_today))
    time.tzset()
    try:
        # 어긋나는 요일은 서버와 서울의 날짜 차이에 따라 달라지므로 7요일을 모두 넣는다.
        ics = _build_ics([{**MONDAY_COURSE, "id": i, "day_of_week": d} for i, d in enumerate(DAYS)])

        for day in DAYS:
            expected = seoul_today + timedelta(days=(DAYS.index(day) - seoul_today.weekday()) % 7)
            assert f"DTSTART;TZID=Asia/Seoul:{expected:%Y%m%d}T090000".encode() in ics
    finally:
        monkeypatch.undo()
        time.tzset()


def test_command_and_ics_share_only_the_selected_users_courses(tmp_path):
    db = str(tmp_path / "test.db")
    init_db(db)
    for owner in ("one", "two"):
        apply_schedule_action("추가", f"추가 월 09:00 10:00 {owner}", db, owner)
    courses = get_all_courses_for_user("one", db)
    events = Calendar.from_ical(_build_ics(courses)).walk("VEVENT")
    assert [str(event["summary"]) for event in events] == ["one"]
