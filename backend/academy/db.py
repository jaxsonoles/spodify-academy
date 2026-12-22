"""SQLite access. One connection per call site; WAL mode so job threads and
request handlers can read and write concurrently.

`get_setting` / `set_setting` are the shared key-value store (JSON values) used
by every module, so keep their signatures stable.

Schema lives in `schema.sql` (version 1, never edited). Later changes go in `MIGRATIONS`,
keyed by the `user_version` they produce, so an existing database is upgraded
in place at startup.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

from .config import settings

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# user_version -> SQL that upgrades (user_version - 1) to it. Version 1 is schema.sql.
MIGRATIONS: dict[int, str] = {
    # Suspended cards ("don't ask me this again") and end-of-session re-asks, which
    # are stored beside the first answer so they never touch the score or FSRS.
    2: """
        ALTER TABLE cards ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE answers ADD COLUMN repeat_response TEXT;
        ALTER TABLE answers ADD COLUMN repeat_score REAL;
        ALTER TABLE answers ADD COLUMN repeat_at TEXT;
    """,
}


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.db_path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def tx(*, immediate: bool = False) -> Iterator[sqlite3.Connection]:
    """A connection that commits on success and rolls back on error."""
    conn = connect()
    try:
        if immediate:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_settings_table(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def get_setting(key: str, default: Any = None) -> Any:
    with tx() as conn:
        _ensure_settings_table(conn)
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value: Any) -> None:
    with tx() as conn:
        _ensure_settings_table(conn)
        if value is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        else:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )


def _split_sql(sql: str) -> list[str]:
    """Split a SQL script into individual statements using SQLite's own lexer."""
    stmts: list[str] = []
    buf = ""
    for line in sql.splitlines(keepends=True):
        pos = 0
        while pos < len(line):
            semi = line.find(";", pos)
            if semi == -1:
                buf += line[pos:]
                break
            buf += line[pos : semi + 1]
            pos = semi + 1
            if sqlite3.complete_statement(buf):
                stmt = buf.strip()
                if stmt:
                    stmts.append(stmt)
                buf = ""
    tail = buf.strip()
    if tail and not all(not ln.strip() or ln.strip().startswith("--") for ln in tail.splitlines()):
        stmts.append(tail)
    return stmts


def _apply_migration(conn: sqlite3.Connection, sql: str, target: int) -> None:
    """Apply DDL statements and bump PRAGMA user_version atomically."""
    stmts = _split_sql(sql)
    conn.execute("BEGIN IMMEDIATE")
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] >= target:
            conn.rollback()
            return
        for stmt in stmts:
            conn.execute(stmt)
        conn.execute(f"PRAGMA user_version = {int(target)}")
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise


def init_db() -> None:
    """Create or upgrade the schema. Idempotent; called at app startup."""
    conn = connect()
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            _apply_migration(conn, SCHEMA_PATH.read_text(), 1)
            version = 1
        for target in sorted(v for v in MIGRATIONS if v > version):
            _apply_migration(conn, MIGRATIONS[target], target)
    finally:
        conn.close()


def now_iso(dt: datetime | None = None) -> str:
    """UTC timestamp in the one format stored everywhere (sortable as text)."""
    return (dt or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def loads(value: str | None, default: Any = None) -> Any:
    """Decode a JSON column, tolerating NULL."""
    return json.loads(value) if value else default
