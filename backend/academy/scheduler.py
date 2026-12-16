"""In-process scheduler: the daily study reminder and the periodic Spotify sync.

One asyncio task, started in the app lifespan, wakes every minute and runs
`tick()` in a thread (it touches SQLite and the network). "Already done
today" markers live in settings, so a restart neither repeats nor skips them.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from . import grades, jobs, pipeline, push, srs
from .db import get_setting, now_iso, parse_iso, set_setting, tx
from .prefs import pref

log = logging.getLogger(__name__)

SYNC_EVERY = timedelta(hours=6)
# Where notification clicks land in the SPA.
REVIEW_URL = "/review"
EPISODE_URL = "/episodes/{id}"


async def run_forever(interval_s: float = 60) -> None:
    while True:
        try:
            await asyncio.to_thread(tick)
        except Exception:  # noqa: BLE001 — a bad tick must not kill the loop
            log.exception("scheduler tick failed")
        await asyncio.sleep(interval_s)


def tick(now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    maybe_send_reminder(now)
    maybe_sync_spotify(now)


# ── daily reminder ──────────────────────────────────────────────────────────

def maybe_send_reminder(now: datetime) -> bool:
    """Send today's reminder once the configured local time has passed."""
    if not pref("reminder_enabled"):
        return False
    local = now.astimezone(grades.user_tz())
    today = local.date().isoformat()
    if get_setting("reminder_last_date") == today:
        return False
    hour, minute = (int(p) for p in pref("reminder_time").split(":"))
    if (local.hour, local.minute) < (hour, minute):
        return False

    set_setting("reminder_last_date", today)
    with tx() as conn:
        due = srs.due_count(conn, now)
        streak = grades.streak(conn)
    message = reminder_message(due, streak["current"], streak["studied_today"])
    if message is None:
        return False
    push.send_all(*message, url=REVIEW_URL if due else "/", tag="daily-reminder")
    return True


def reminder_message(due: int, streak_days: int, studied_today: bool) -> tuple[str, str] | None:
    """(title, body), or None when there's nothing worth interrupting for."""
    if due == 0 and studied_today:
        return None
    keep = f" — keep your {streak_days}-day streak 🔥" if streak_days else ""
    if due:
        return "Time to review", f"{due} card{'s' if due != 1 else ''} due{keep}"
    if streak_days:
        return "Keep it going", f"Nothing due — one quick quiz keeps your {streak_days}-day streak alive 🔥"
    return "Learn something today", "Pick an episode you listened to and quiz yourself."


# ── Spotify ─────────────────────────────────────────────────────────────────

def maybe_sync_spotify(now: datetime) -> None:
    """Every 6 h: sync, then nudge about one newly finished episode (max 1/day)."""
    if not pipeline.spotify_connected():
        return
    last = get_setting("spotify_last_auto_sync")
    if last and now - parse_iso(last) < SYNC_EVERY:
        return
    set_setting("spotify_last_auto_sync", now_iso(now))
    with tx() as conn:
        if jobs.active_job_for(conn, "sync"):
            return
    job_id = jobs.create_job("sync", message="Checking Spotify…")
    newly_played = jobs.run(job_id, pipeline.sync_spotify) or []
    notify_fresh_episode(newly_played, now)


def notify_fresh_episode(episode_ids: list[int], now: datetime) -> bool:
    today = now.astimezone(grades.user_tz()).date().isoformat()
    if not episode_ids or get_setting("fresh_push_date") == today:
        return False
    with tx() as conn:
        marks = ",".join("?" * len(episode_ids))
        rows = conn.execute(
            f"SELECT id, title FROM episodes e WHERE id IN ({marks}) "
            "AND NOT EXISTS (SELECT 1 FROM quizzes q WHERE q.episode_id = e.id)",
            episode_ids,
        ).fetchall()
    if not rows:
        return False
    # episode_ids is newest-first (Spotify history order).
    episode = min(rows, key=lambda r: episode_ids.index(r["id"]))
    set_setting("fresh_push_date", today)
    push.send_all(
        "Fresh in your head",
        f"You finished {episode['title']} — quiz it while it's fresh?",
        url=EPISODE_URL.format(id=episode["id"]),
        tag="fresh-episode",
    )
    return True
