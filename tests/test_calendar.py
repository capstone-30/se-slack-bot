from pathlib import Path

from bot.calendar import (
    CREDENTIALS_FILE,
    get_google_token,
    init_google_tokens_db,
    save_google_token,
)

ROOT = Path(__file__).resolve().parents[1]


def test_calendar_storage_keeps_legacy_location_and_user_isolation(tmp_path):
    assert Path(CREDENTIALS_FILE) == ROOT / "bot" / "credentials.json"
    db = str(tmp_path / "test.db")
    init_google_tokens_db(db)
    save_google_token("one", "first", db)
    save_google_token("one", "updated", db)
    assert get_google_token("one", db) == "updated"
    assert get_google_token("two", db) is None


def test_local_token_refresh_is_private(tmp_path, monkeypatch):
    from bot import calendar

    monkeypatch.setattr(calendar, "_USE_DB_TOKENS", False)
    monkeypatch.setattr(calendar, "TOKEN_DIR", str(tmp_path))
    path = tmp_path / "token_U123.json"
    path.write_text("old")
    path.chmod(0o644)
    calendar._save_token_json("U123", "new")
    assert path.read_text() == "new"
    assert path.stat().st_mode & 0o777 == 0o600
