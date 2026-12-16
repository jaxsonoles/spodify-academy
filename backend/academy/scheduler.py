"""In-process scheduler: the daily study reminder and the periodic Spotify sync.

Episodes a sync finds newly finished are not pushed on their own; they wait
for the daily reminder (one push a day, at most).

One asyncio task, started in the app lifespan, wakes every minute and runs
`tick()` in a thread (it touches SQLite and the network). "Already done
today" markers live in settings, so a restart neither repeats nor skips them.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from . import grades, jobs, pipeline, push, spotify, srs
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
#
# One push a day at most, at the chosen local time (docs/LEARNING_SCIENCE.md §4.8):
# - skipped when the user already studied today and nothing is due;
# - specific: due count, ~minutes (0.3 min per card), a show name;
# - wording rotates through TEMPLATES, never the same twice in a row;
# - episodes the Spotify sync saw finished are folded into it (no separate push);
# - after 3 ignored pushes in a row (no study that day after the push), only
#   every other day, until the user studies again.

MIN_PER_CARD = 0.3
BACKOFF_AFTER_IGNORED = 3

# (title, body) for a day with due cards. Fields: due, cards, mins, show.
TEMPLATES = [
    ("{cards} due", "About {mins} min · {show} first"),
    ("Review time", "{cards}, ~{mins} min — starting with {show}"),
    ("Before it fades", "{show} and more: {cards}, about {mins} min"),
    ("{mins} minutes?", "That's all today's {cards} take. First up: {show}"),
    ("Keep it fresh", "{cards} due (~{mins} min), including {show}"),
    ("Quick review", "{show} is waiting: {cards}, ~{mins} min"),
]
# Nothing due, but an episode was just finished. Fields: title, show.
FRESH_TEMPLATES = [
    ("Fresh in your head", "You finished {title} — quiz it while it's fresh?"),
    ("Quiz time", "{show}: “{title}” is ready for a quiz"),
    ("While you remember it", "A few questions on {title}?"),
]


def maybe_send_reminder(now: datetime) -> bool:
    """Send today's reminder once the configured local time has passed."""
    if not pref("reminder_enabled"):
        return False
    tz = grades.user_tz()
    local = now.astimezone(tz)
    today = local.date()
    if get_setting("reminder_last_date") == today.isoformat():
        return False
    hour, minute = (int(p) for p in pref("reminder_time").split(":"))
    if (local.hour, local.minute) < (hour, minute):
        return False

    state = get_setting("reminder_state") or {}
    with tx() as conn:
        state["ignored"] = _ignored_streak(conn, state, now)
        due = srs.due_count(conn, now)
        streak = grades.streak(conn, now)
        show = _top_due_show(conn, now)
        fresh = _fresh_episode(conn)
    if streak["studied_today"]:
        state["ignored"] = 0
    state["pending"] = False

    last_sent = state.get("last_sent_at")
    backing_off = (
        state["ignored"] >= BACKOFF_AFTER_IGNORED and last_sent
        and (today - grades.local_date(last_sent, tz)).days < 2
    )
    if (streak["studied_today"] and due == 0) or backing_off:
        set_setting("reminder_last_date", today.isoformat())
        set_setting("reminder_state", state)
        return False

    wording = (state.get("wording", -1) + 1) % len(TEMPLATES)
    title, body = reminder_message(due, show=show, fresh=fresh, streak_days=streak["current"], wording=wording)
    url = REVIEW_URL if due else EPISODE_URL.format(id=fresh["id"]) if fresh else "/"
    sent = push.send_all(title, body, url=url, tag="daily-reminder")
    if sent <= 0:
        return False
    set_setting("reminder_last_date", today.isoformat())
    state.update(last_sent_at=now_iso(now), pending=True, wording=wording)
    set_setting("reminder_state", state)
    set_setting("fresh_episode_ids", None)  # announced
    return True


def reminder_message(
    due: int, *, show: str | None = None, fresh: dict | None = None, streak_days: int = 0, wording: int = 0
) -> tuple[str, str]:
    """(title, body) for the daily push."""
    if due:
        fields = {
            "due": due, "cards": f"{due} card{'s' * (due != 1)}",
            "mins": max(1, round(due * MIN_PER_CARD)), "show": show or "your episodes",
        }
        title, body = (t.format(**fields) for t in TEMPLATES[wording % len(TEMPLATES)])
        if fresh:
            body += f" · New: quiz “{_short(fresh['title'])}”"
        return title, body
    if fresh:
        fields = {"title": _short(fresh["title"]), "show": fresh["show_name"] or "New episode"}
        return tuple(t.format(**fields) for t in FRESH_TEMPLATES[wording % len(FRESH_TEMPLATES)])  # type: ignore[return-value]
    if streak_days:
        return "Keep it going", f"Nothing due — one quick quiz keeps your {streak_days}-day streak alive"
    return "Learn something today", "Pick an episode you listened to and quiz yourself."


def _ignored_streak(conn, state: dict, now: datetime | None = None) -> int:
    """Consecutive pushes the user didn't study after. Any study since the last
    push resets it; a pending push with no study that day adds one."""
    ignored = int(state.get("ignored", 0))
    last_sent = state.get("last_sent_at")
    if not last_sent:
        return 0
    if now is not None:
        studied = conn.execute(
            "SELECT 1 FROM answers WHERE answered_at >= ? AND answered_at <= ? LIMIT 1",
            (last_sent, now_iso(now)),
        ).fetchone()
    else:
        studied = conn.execute("SELECT 1 FROM answers WHERE answered_at >= ? LIMIT 1", (last_sent,)).fetchone()
    if studied:
        return 0
    return ignored + 1 if state.get("pending") else ignored


def _top_due_show(conn, now: datetime) -> str | None:
    """The show (or episode title, when there's no show name) with the most due cards."""
    row = conn.execute(
        "SELECT COALESCE(e.show_name, e.title) AS name, COUNT(*) AS n FROM cards c "
        "JOIN questions q ON q.id = c.question_id JOIN episodes e ON e.id = q.episode_id "
        f"WHERE {srs.ACTIVE} AND c.due_at <= ? GROUP BY name ORDER BY n DESC, name LIMIT 1",
        (now_iso(now),),
    ).fetchone()
    return row["name"] if row else None


def _fresh_episode(conn) -> dict | None:
    """The newest episode the Spotify sync saw finished that still has no quiz."""
    ids = get_setting("fresh_episode_ids") or []
    if not ids:
        return None
    marks = ",".join("?" * len(ids))
    rows = {r["id"]: dict(r) for r in conn.execute(
        f"SELECT id, title, show_name FROM episodes e WHERE id IN ({marks}) "
        "AND NOT EXISTS (SELECT 1 FROM quizzes q WHERE q.episode_id = e.id)", ids)}
    return next((rows[i] for i in ids if i in rows), None)


def _short(title: str, limit: int = 48) -> str:
    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


# ── Spotify ─────────────────────────────────────────────────────────────────

def maybe_sync_spotify(now: datetime) -> None:
    """Every 6 h: sync. Newly finished episodes wait for the next daily reminder."""
    if not spotify.is_connected():
        return
    last = get_setting("spotify_last_auto_sync")
    if last and now - parse_iso(last) < SYNC_EVERY:
        return
    job_id, created = jobs.create_job_if_inactive("sync", message="Checking Spotify…")
    if not created:
        return
    set_setting("spotify_last_auto_sync", now_iso(now))
    jobs.run(job_id, pipeline.sync_spotify)  # queues newly finished episodes for the reminder
