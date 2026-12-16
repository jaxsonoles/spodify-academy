import sqlite3

from academy import db, library

TABLES = {"settings", "subjects", "episodes", "transcripts", "quizzes", "questions", "quiz_items", "attempts",
          "answers", "cards", "jobs", "push_subscriptions"}


def test_init_creates_schema_and_is_idempotent(fresh_db):
    db.init_db()
    db.init_db()
    conn = sqlite3.connect(fresh_db)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert TABLES <= names
    assert conn.execute("PRAGMA user_version").fetchone()[0] == max(db.MIGRATIONS)
    assert "suspended" in {r[1] for r in conn.execute("PRAGMA table_info(cards)")}
    assert "repeat_score" in {r[1] for r in conn.execute("PRAGMA table_info(answers)")}
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_init_upgrades_a_settings_only_db(fresh_db):
    """The ingest layer may create `settings` before the app first starts."""
    for suffix in ("", "-wal", "-shm"):
        fresh_db.with_name(fresh_db.name + suffix).unlink(missing_ok=True)
    db.set_setting("spotify_token", {"access_token": "x"})
    db.init_db()
    assert db.get_setting("spotify_token") == {"access_token": "x"}
    with db.tx() as conn:
        assert conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0] == 0


def test_settings_round_trip(fresh_db):
    db.set_setting("k", {"a": [1, 2]})
    assert db.get_setting("k") == {"a": [1, 2]}
    db.set_setting("k", None)
    assert db.get_setting("k", "default") == "default"


def test_subjects_get_palette_colors_and_dedupe_case_insensitively(fresh_db):
    with db.tx() as conn:
        a = library.find_or_create_subject(conn, "Neuroscience")
        b = library.find_or_create_subject(conn, "  neuroscience ")
        c = library.find_or_create_subject(conn, "History")
        colors = [r[0] for r in conn.execute("SELECT color FROM subjects ORDER BY id")]
    assert a == b != c
    assert colors == library.PALETTE[:2]


def test_normalize_date():
    assert library.normalize_date("20240501") == "2024-05-01"
    assert library.normalize_date("2024-05") == "2024-05-01"
    assert library.normalize_date("2024") == "2024-01-01"
    assert library.normalize_date("2024-05-07T00:00:00Z") == "2024-05-07"
    assert library.normalize_date(None) is None


def test_failed_migration_rolls_back_ddl_and_user_version(fresh_db, monkeypatch):
    import pytest

    base_version = max(db.MIGRATIONS)
    bad_version = base_version + 1
    bad_migrations = {
        **db.MIGRATIONS,
        bad_version: """
            ALTER TABLE cards ADD COLUMN rollback_probe INTEGER NOT NULL DEFAULT 0;
            ALTER TABLE nonexistent_table ADD COLUMN boom INTEGER;
        """,
    }
    monkeypatch.setattr(db, "MIGRATIONS", bad_migrations)
    with pytest.raises(sqlite3.OperationalError):
        db.init_db()
    with db.tx() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == base_version
        assert "rollback_probe" not in {r[1] for r in conn.execute("PRAGMA table_info(cards)")}
