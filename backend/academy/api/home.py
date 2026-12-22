"""GET /api/home and GET /api/stats."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter

from .. import grades, jobs, spotify, srs
from ..config import settings
from ..db import tx
from ..prefs import pref
from .views import QUIZZED, episode_summaries

router = APIRouter()

# An episode needs more practice below this score.
WEAK_SCORE = 80


@router.get("/home")
def home() -> dict:
    with tx() as conn:
        streak = grades.streak(conn)
        due_by_episode = dict(conn.execute(
            "SELECT q.episode_id, COUNT(*) FROM cards c JOIN questions q ON q.id = c.question_id "
            f"WHERE {srs.ACTIVE} AND c.due_at <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
            "GROUP BY q.episode_id"
        ).fetchall())
        quizzed = episode_summaries(conn, QUIZZED)
        weak = [e for e in quizzed
                if due_by_episode.get(e["id"]) or (e["last_score"] is not None and e["last_score"] < WEAK_SCORE)]
        # Most due cards first, then lowest score.
        weak.sort(key=lambda e: (-due_by_episode.get(e["id"], 0), 101 if e["last_score"] is None else e["last_score"]))
        return {
            "greeting": greeting(datetime.now(grades.user_tz()).hour),
            "streak_days": streak["current"],
            "studied_today": streak["studied_today"],
            "daily_goal": pref("daily_goal"),
            "done_today": streak["done_today"],
            "due_count": srs.due_count(conn),
            "spotify_configured": settings.spotify_configured,
            "spotify_connected": spotify.is_connected(),
            "recent": episode_summaries(conn, limit=12),
            "continue_learning": weak[:8],
            "subjects": grades.subjects(conn),
            "active_jobs": jobs.list_jobs(conn, active=True),
        }


@router.get("/stats")
def stats() -> dict:
    with tx() as conn:
        return grades.stats(conn)


def greeting(hour: int) -> str:
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    return "Good evening"
