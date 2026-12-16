"""Background jobs: a small thread pool plus a `jobs` table the UI polls.

Work functions receive a `JobContext` and call `ctx.update(...)` as they go.
Any exception fails the job with a readable message instead of escaping the
thread. Two workers: one long quiz generation shouldn't block a Spotify sync,
and more parallel `claude` processes would just compete for the same quota.
"""

from __future__ import annotations

import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .db import connect, now_iso, tx

log = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="academy-job")
_FIELDS = {"status", "stage", "progress", "message", "error", "episode_id", "quiz_id"}


class JobContext:
    def __init__(self, job_id: int):
        self.id = job_id

    def update(self, **fields: Any) -> None:
        update_job(self.id, **fields)


def create_job(kind: str, *, episode_id: int | None = None, message: str = "Waiting to start…") -> int:
    with tx() as conn:
        now = now_iso()
        return conn.execute(
            "INSERT INTO jobs(kind, status, stage, progress, message, episode_id, created_at, updated_at) "
            "VALUES (?, 'queued', 'queued', 0, ?, ?, ?, ?)",
            (kind, message, episode_id, now, now),
        ).lastrowid


def create_job_if_inactive(
    kind: str,
    *,
    episode_id: int | None = None,
    message: str = "Waiting to start…",
    verify_episode: bool = False,
) -> tuple[int, bool]:
    """Check for an active job and create one atomically in a single write transaction.

    Returns (job_id, created).
    """
    from . import library

    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if verify_episode and episode_id is not None:
            library.get_episode(conn, episode_id)
        existing = active_job_for(conn, kind, episode_id)
        if existing:
            conn.commit()
            return existing["id"], False
        now = now_iso()
        job_id = conn.execute(
            "INSERT INTO jobs(kind, status, stage, progress, message, episode_id, created_at, updated_at) "
            "VALUES (?, 'queued', 'queued', 0, ?, ?, ?, ?)",
            (kind, message, episode_id, now, now),
        ).lastrowid
        conn.commit()
        return job_id, True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_job(job_id: int, **fields: Any) -> None:
    unknown = set(fields) - _FIELDS
    if unknown:
        raise ValueError(f"unknown job fields: {unknown}")
    if "progress" in fields:
        fields["progress"] = max(0, min(100, int(fields["progress"])))
    cols = ", ".join(f"{k} = ?" for k in fields)
    with tx() as conn:
        conn.execute(f"UPDATE jobs SET {cols}, updated_at = ? WHERE id = ?", (*fields.values(), now_iso(), job_id))


def run(job_id: int, fn: Callable[[JobContext], Any]) -> Any:
    """Run a job in the current thread, recording success or failure."""
    ctx = JobContext(job_id)
    ctx.update(status="running")
    try:
        result = fn(ctx)
    except Exception as e:  # noqa: BLE001 — every failure becomes a failed job, never a dead thread
        log.exception("job %s failed", job_id)
        ctx.update(status="failed", error=_readable(e), message="Failed")
        return None
    ctx.update(status="done", progress=100)
    return result


def submit(job_id: int, fn: Callable[[JobContext], Any]) -> None:
    _executor.submit(run, job_id, fn)


def get_job(job_id: int, conn: sqlite3.Connection | None = None) -> dict | None:
    if conn is None:
        with tx() as c:
            return get_job(job_id, c)
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _to_api(row) if row else None


def list_jobs(conn: sqlite3.Connection, *, active: bool = False, limit: int = 50) -> list[dict]:
    where = "WHERE status IN ('queued', 'running')" if active else ""
    rows = conn.execute(f"SELECT * FROM jobs {where} ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_to_api(r) for r in rows]


def active_job_for(conn: sqlite3.Connection, kind: str, episode_id: int | None = None) -> dict | None:
    sql = "SELECT * FROM jobs WHERE kind = ? AND status IN ('queued', 'running')"
    params: list = [kind]
    if episode_id is not None:
        sql += " AND episode_id = ?"
        params.append(episode_id)
    row = conn.execute(sql + " ORDER BY id DESC LIMIT 1", params).fetchone()
    return _to_api(row) if row else None


def fail_stale_jobs() -> int:
    """At startup, nothing can still be running: fail what a restart interrupted."""
    with tx() as conn:
        return conn.execute(
            "UPDATE jobs SET status = 'failed', error = 'Interrupted by a server restart. Try again.', "
            "message = 'Failed', updated_at = ? WHERE status IN ('queued', 'running')",
            (now_iso(),),
        ).rowcount


def _to_api(row: sqlite3.Row) -> dict:
    keys = ("id", "kind", "status", "stage", "progress", "message", "episode_id", "quiz_id", "error",
            "created_at", "updated_at")
    return {k: row[k] for k in keys}


def _readable(e: Exception) -> str:
    """Our own exceptions carry user-facing messages; anything else gets its type for debugging."""
    from .ai.provider import AIError
    from .ai.quizgen import QuizGenError

    own = (AIError, QuizGenError, UserError)
    message = str(e).strip()
    if isinstance(e, own) or type(e).__name__ in ("TranscriptNotFound", "SpotifyAuthError"):
        return message or type(e).__name__
    return f"{type(e).__name__}: {message}" if message else type(e).__name__


class UserError(Exception):
    """A job failed for a reason the user can act on; the message is shown as-is."""
