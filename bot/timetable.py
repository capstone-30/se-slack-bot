from __future__ import annotations

import logging
import shlex
from datetime import date, timedelta
from typing import Any

from bot.config import parse_hhmm
from bot.database import db, is_postgres, placeholder

logger = logging.getLogger(__name__)

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DAY_KR = dict(zip(DAYS, "월화수목금토일"))
DEFAULT_SCHEDULE_OWNER = "default"
COURSE_FIELDS = ("course_name", "day_of_week", "start_time", "end_time", "room", "professor", "memo")

SCHEDULE_ACTIONS = ("추가", "수정", "삭제", "목록")

UPDATE_FIELD_ALIASES = {
    alias: field
    for field, aliases in {
        "course_name": ("name", "course", "과목", "과목명"),
        "day_of_week": ("day", "요일"),
        "start_time": ("start", "시작"),
        "end_time": ("end", "종료"),
        "room": ("장소",),
        "professor": ("교수",),
        "memo": ("메모",),
    }.items()
    for alias in (field, *aliases)
}

DAY_ALIASES = {
    alias: name[:3]
    for name, korean in zip(
        ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
        "월화수목금토일",
    )
    for alias in (name[:3].lower(), name.lower(), korean, f"{korean}요일")
}


def init_db(db_path: str | None = None) -> None:
    pk = "SERIAL PRIMARY KEY" if is_postgres(db_path) else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with db(db_path) as cur:
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS courses (
                id            {pk},
                slack_user_id TEXT NOT NULL DEFAULT 'default',
                course_name   TEXT NOT NULL,
                day_of_week   TEXT NOT NULL,
                start_time    TEXT NOT NULL,
                end_time      TEXT NOT NULL,
                room          TEXT,
                professor     TEXT,
                memo          TEXT,
                created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        cur.execute(
            "CREATE INDEX IF NOT EXISTS idx_courses_user_day_time "
            "ON courses (slack_user_id, day_of_week, start_time)"
        )
    logger.info("강의 DB 초기화 완료")


def get_courses_for_date(
    db_path: str | None = None,
    target_date: date | None = None,
    slack_user_id: str | None = None,
) -> list[dict]:
    day = DAYS[(target_date or date.today()).weekday()]
    courses = _courses_of(db_path, slack_user_id or DEFAULT_SCHEDULE_OWNER, day)
    if slack_user_id and not courses:
        return _courses_of(db_path, DEFAULT_SCHEDULE_OWNER, day)
    return courses


def get_all_courses_for_user(slack_user_id: str, db_path: str | None = None) -> list[dict]:
    """사용자의 전체 강의 목록을 월~일 순으로 반환한다(목록 조회·ICS 공용)."""
    with db(db_path, dict_rows=True) as cur:
        cur.execute(
            f"SELECT * FROM courses WHERE slack_user_id = {placeholder(db_path)} "
            "ORDER BY start_time",
            (slack_user_id,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    return sorted(rows, key=lambda c: DAYS.index(c["day_of_week"]) if c["day_of_week"] in DAYS else len(DAYS))


def insert_sample_data(db_path: str | None = None) -> None:
    samples = [
        ("컴퓨터 네트워크", "Mon", "09:00", "10:30", "공학관 301호", "김교수"),
        ("운영체제",       "Mon", "13:00", "14:30", "공학관 201호", "이교수"),
        ("알고리즘",       "Tue", "10:30", "12:00", "공학관 401호", "박교수"),
        ("데이터베이스",   "Wed", "09:00", "10:30", "공학관 301호", "최교수"),
        ("소프트웨어공학", "Thu", "15:00", "16:30", "공학관 101호", "정교수"),
        ("머신러닝",       "Fri", "10:00", "11:30", "공학관 502호", "한교수"),
    ]
    ph = placeholder(db_path)
    with db(db_path) as cur:
        cur.execute(f"DELETE FROM courses WHERE slack_user_id = {ph}", (DEFAULT_SCHEDULE_OWNER,))
        cur.executemany(
            "INSERT INTO courses "
            "(slack_user_id, course_name, day_of_week, start_time, end_time, room, professor) "
            f"VALUES ({', '.join([ph] * 7)})",
            [(DEFAULT_SCHEDULE_OWNER, *s) for s in samples],
        )
    logger.info("샘플 강의 데이터 삽입 완료")


def add_course(
    db_path: str | None,
    slack_user_id: str,
    course_name: str,
    day_of_week: str,
    start_time: str,
    end_time: str,
    room: str | None = None,
    professor: str | None = None,
    memo: str | None = None,
) -> int:
    _validate_day(day_of_week)
    ph = placeholder(db_path)
    postgres = is_postgres(db_path)
    with db(db_path) as cur:
        cur.execute(
            f"INSERT INTO courses (slack_user_id, {', '.join(COURSE_FIELDS)}) "
            f"VALUES ({', '.join([ph] * 8)})" + (" RETURNING id" if postgres else ""),
            (slack_user_id, course_name, day_of_week, start_time, end_time, room, professor, memo),
        )
        course_id = cur.fetchone()[0] if postgres else cur.lastrowid
    logger.info("사용자 일정 추가: %s course_id=%s", slack_user_id, course_id)
    return int(course_id)


def update_course(db_path: str | None, slack_user_id: str, course_id: int, **fields: Any) -> bool:
    updates = {k: v for k, v in fields.items() if k in COURSE_FIELDS}
    if not updates:
        return False
    if "day_of_week" in updates:
        _validate_day(updates["day_of_week"])

    ph = placeholder(db_path)
    assignments = ", ".join(f"{k} = {ph}" for k in updates)
    with db(db_path) as cur:
        cur.execute(
            f"UPDATE courses SET {assignments}, updated_at = CURRENT_TIMESTAMP "
            f"WHERE slack_user_id = {ph} AND id = {ph}",
            [*updates.values(), slack_user_id, course_id],
        )
        changed = cur.rowcount > 0
    logger.info("사용자 일정 수정: %s course_id=%s changed=%s", slack_user_id, course_id, changed)
    return changed


def delete_course(db_path: str | None, slack_user_id: str, course_id: int) -> bool:
    ph = placeholder(db_path)
    with db(db_path) as cur:
        cur.execute(
            f"DELETE FROM courses WHERE slack_user_id = {ph} AND id = {ph}",
            (slack_user_id, course_id),
        )
        deleted = cur.rowcount > 0
    logger.info("사용자 일정 삭제: %s course_id=%s deleted=%s", slack_user_id, course_id, deleted)
    return deleted


def count_courses(db_path: str | None = None) -> int:
    with db(db_path) as cur:
        cur.execute("SELECT COUNT(*) FROM courses")
        return int(cur.fetchone()[0])


def _courses_of(db_path: str | None, slack_user_id: str, day_of_week: str) -> list[dict]:
    ph = placeholder(db_path)
    with db(db_path, dict_rows=True) as cur:
        cur.execute(
            f"SELECT * FROM courses WHERE slack_user_id = {ph} AND day_of_week = {ph} "
            "ORDER BY start_time, end_time, course_name",
            (slack_user_id, day_of_week),
        )
        return [dict(r) for r in cur.fetchall()]


def _validate_day(day_of_week: str) -> None:
    if day_of_week not in DAYS:
        raise ValueError(f"day_of_week must be one of {', '.join(DAYS)}")


def apply_schedule_action(action: str, text: str, db_path: str | None, user_id: str) -> str:
    """추가/수정/삭제를 실행하고 성공 메시지를 돌려준다. 실패는 ValueError."""
    if action == "추가":
        course = _parse_add_course_arg(text)
        course_id = add_course(db_path, user_id, **course)
        return (
            ":white_check_mark: 시간표에 추가했습니다.\n"
            f"• ID: *{course_id}*\n"
            f"• 과목: *{course['course_name']}*\n"
            f"• 시간: *{course['day_of_week']} {course['start_time']}~{course['end_time']}*"
        )
    if action == "수정":
        course_id, fields = _parse_update_course_arg(text)
        if not update_course(db_path, user_id, course_id, **fields):
            raise ValueError(f"수정할 수 있는 개인 일정 ID `{course_id}`를 찾지 못했습니다.")
        return (
            ":white_check_mark: 시간표를 수정했습니다.\n"
            f"• ID: *{course_id}*\n"
            f"• 변경: {', '.join(f'*{key}*' for key in fields)}"
        )
    course_id = _parse_delete_course_arg(text)
    if not delete_course(db_path, user_id, course_id):
        raise ValueError(f"삭제할 수 있는 개인 일정 ID `{course_id}`를 찾지 못했습니다.")
    return f":white_check_mark: 시간표에서 ID *{course_id}* 일정을 삭제했습니다."


def parse_date_arg(text: str, today: date | None = None) -> tuple[date, str]:
    today = today or date.today()
    if text == "내일":
        return today + timedelta(days=1), "내일"
    try:
        return date.fromisoformat(text), text
    except ValueError:
        return today, "오늘"


def _split_args(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        raise ValueError("입력 형식이 올바르지 않습니다. 공백이 있는 값은 따옴표로 감싸주세요.")


def _validate_times(start: str | None, end: str | None) -> None:
    for label, value in (("시작", start), ("종료", end)):
        if value is not None and parse_hhmm(value) is None:
            raise ValueError(f"{label} 시각 형식이 올바르지 않습니다 (예: 09:00)")
    if start is not None and end is not None and start >= end:
        raise ValueError("종료 시각은 시작 시각보다 늦어야 합니다.")


def _parse_add_course_arg(text: str) -> dict:
    parts = _split_args(text)
    if len(parts) < 5 or parts[0] != "추가":
        raise ValueError(
            "사용법: `/시간표 추가 <요일> <시작 HH:MM> <종료 HH:MM> <과목명> [장소] [교수] [메모]`"
        )

    _, day, start_time, end_time, course_name, *rest = parts
    day_of_week = _normalize_day(day)
    _validate_times(start_time, end_time)

    return {
        "day_of_week": day_of_week,
        "start_time": start_time,
        "end_time": end_time,
        "course_name": course_name,
        "room": rest[0] if rest else None,
        "professor": rest[1] if len(rest) >= 2 else None,
        "memo": " ".join(rest[2:]) or None,
    }


def _parse_update_course_arg(text: str) -> tuple[int, dict]:
    parts = _split_args(text)
    if len(parts) < 3 or parts[0] != "수정":
        raise ValueError(
            "사용법: `/시간표 수정 <ID> <field=value>...` "
            "(예: `/시간표 수정 12 room=공학관301호 start=10:00 end=11:30`)"
        )

    course_id = _parse_course_id(parts[1])
    fields = {}
    for assignment in parts[2:]:
        if "=" not in assignment:
            raise ValueError("수정 항목은 `field=value` 형식으로 입력해주세요.")
        raw_key, value = assignment.split("=", 1)
        key = _normalize_update_field(raw_key)
        fields[key] = _normalize_day(value) if key == "day_of_week" else value

    _validate_times(fields.get("start_time"), fields.get("end_time"))
    if "course_name" in fields and not fields["course_name"]:
        raise ValueError("과목명은 비워둘 수 없습니다.")
    return course_id, fields


def _parse_delete_course_arg(text: str) -> int:
    parts = _split_args(text)
    if len(parts) != 2 or parts[0] != "삭제":
        raise ValueError("사용법: `/시간표 삭제 <ID>`")
    return _parse_course_id(parts[1])


def _parse_course_id(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise ValueError("일정 ID는 숫자로 입력해주세요.")


def _normalize_update_field(value: str) -> str:
    try:
        return UPDATE_FIELD_ALIASES[value.strip().lower()]
    except KeyError:
        raise ValueError("수정 가능한 항목: name, day, start, end, room, professor, memo")


def _normalize_day(value: str) -> str:
    try:
        return DAY_ALIASES[value.strip().lower()]
    except KeyError:
        raise ValueError("요일은 월~일 또는 Mon~Sun 형식으로 입력해주세요.")


def format_courses(courses: list[dict]) -> str:
    if not courses:
        return "오늘은 강의가 없습니다. :tada:"
    return "\n".join(
        f"• *{c['start_time']} ~ {c['end_time']}*  {c['course_name']}"
        + (f" | {c['room']}" if c.get("room") else "")
        for c in courses
    )


def build_schedule_message(courses: list[dict], label: str = "오늘") -> list[dict]:
    return [{"type": "section", "text": {"type": "mrkdwn", "text": f"*:books: {label} 강의*\n{format_courses(courses)}"}}]


def build_course_list_message(courses: list[dict]) -> list[dict]:
    """수정·삭제에 쓸 ID를 함께 보여주는 개인 일정 목록."""
    if not courses:
        return [{
            "type": "section",
            "text": {"type": "mrkdwn", "text": "*:books: 내 개인 일정*\n등록한 개인 일정이 없습니다. `/시간표 추가`로 등록하세요."},
        }]
    lines = "\n".join(
        f"• `{c['id']}`  *{DAY_KR.get(c['day_of_week'], c['day_of_week'])}* "
        f"{c['start_time']}~{c['end_time']}  {c['course_name']}"
        + (f" | {c['room']}" if c.get("room") else "")
        for c in courses
    )
    return [{
        "type": "section",
        "text": {"type": "mrkdwn", "text": f"*:books: 내 개인 일정*\n{lines}\n\n_수정·삭제는 앞의 ID를 사용합니다._"},
    }]
