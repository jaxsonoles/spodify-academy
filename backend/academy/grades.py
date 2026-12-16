"""Scores, letter grades, streaks and the numbers behind the stats page.

Definitions (kept in one place so every screen agrees):
- Episode score: the latest *finished, full* attempt on one of the episode's
  own quizzes. "Retake my misses" attempts and review sessions don't count —
  they cover a subset of questions and would inflate the score.
- Subject average: mean of its episodes' scores.
- Retention: mean FSRS retrievability of active cards reviewed at least twice or
  whose last review is at least 1 day old (None if none qualify).
- Streak: consecutive days, in the user's timezone, with at least one answer.
  Today not being studied yet doesn't break the streak until the day is over.
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import srs
from .db import now_iso, parse_iso
from .prefs import DEFAULTS, pref

_LETTERS = [(97, "A+"), (93, "A"), (90, "A-"), (87, "B+"), (83, "B"), (80, "B-"),
            (77, "C+"), (73, "C"), (70, "C-"), (60, "D")]
TIERS = ("core", "detail", "deep")


def letter(score_pct: float | None) -> str | None:
    if score_pct is None:
        return None
    return next((g for floor, g in _LETTERS if score_pct >= floor), "F")


def user_tz() -> ZoneInfo:
    try:
        return ZoneInfo(pref("timezone"))
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULTS["timezone"])


def local_date(iso: str, tz: ZoneInfo) -> date:
    return parse_iso(iso).astimezone(tz).date()


def today(tz: ZoneInfo | None = None) -> date:
    return datetime.now(tz or user_tz()).date()


# ── episodes & subjects ─────────────────────────────────────────────────────

def episode_scores(conn: sqlite3.Connection) -> dict[int, dict]:
    """episode_id -> {"last", "best", "last_at"} over finished full attempts."""
    rows = conn.execute(
        "SELECT q.episode_id, a.score_pct, a.finished_at FROM attempts a JOIN quizzes q ON q.id = a.quiz_id "
        "WHERE q.kind != 'review' AND q.episode_id IS NOT NULL AND a.finished_at IS NOT NULL "
        "AND a.only_missed_from IS NULL ORDER BY a.finished_at, a.id"
    ).fetchall()
    out: dict[int, dict] = {}
    for r in rows:
        cur = out.setdefault(r["episode_id"], {"best": r["score_pct"]})
        cur.update(last=r["score_pct"], last_at=r["finished_at"], best=max(cur["best"], r["score_pct"]))
    return out


def subjects(conn: sqlite3.Connection, subject_id: int | None = None) -> list[dict]:
    """`Subject` objects (docs/API.md) with live stats, alphabetical."""
    where, params = ("WHERE id = ?", [subject_id]) if subject_id is not None else ("", [])
    rows = conn.execute(f"SELECT id, name, color FROM subjects {where} ORDER BY name COLLATE NOCASE", params).fetchall()
    if not rows:
        return []

    episode_subject = {r["id"]: r["subject_id"] for r in conn.execute("SELECT id, subject_id FROM episodes")}
    episode_counts: dict[int, int] = defaultdict(int)
    for sid in episode_subject.values():
        episode_counts[sid] += 1
    quiz_counts = dict(conn.execute(
        "SELECT e.subject_id, COUNT(*) FROM quizzes q JOIN episodes e ON e.id = q.episode_id "
        "WHERE q.kind != 'review' AND q.status = 'ready' GROUP BY e.subject_id"
    ).fetchall())
    scores: dict[int, list[float]] = defaultdict(list)
    for eid, s in episode_scores(conn).items():
        scores[episode_subject.get(eid)].append(s["last"])

    now = datetime.now(UTC)
    now_s = now_iso(now)
    cards: dict[int, list[str]] = defaultdict(list)
    due: dict[int, int] = defaultdict(int)
    for r in conn.execute(
        "SELECT e.subject_id, c.card, c.due_at, c.last_review_at, c.reps FROM cards c JOIN questions q ON q.id = c.question_id "
        f"JOIN episodes e ON e.id = q.episode_id WHERE {srs.ACTIVE}"
    ):
        if srs.qualifies_for_retention(r["last_review_at"], r["reps"], now):
            cards[r["subject_id"]].append(r["card"])
        due[r["subject_id"]] += r["due_at"] <= now_s
    last_studied = dict(conn.execute(
        "SELECT e.subject_id, MAX(a.answered_at) FROM answers a JOIN questions q ON q.id = a.question_id "
        "JOIN episodes e ON e.id = q.episode_id GROUP BY e.subject_id"
    ).fetchall())

    out = []
    for r in rows:
        sid = r["id"]
        avg = round(sum(scores[sid]) / len(scores[sid]), 1) if scores[sid] else None
        out.append({
            "id": sid, "name": r["name"], "color": r["color"],
            "episode_count": episode_counts[sid],
            "quiz_count": quiz_counts.get(sid, 0),
            "avg_score": avg, "grade": letter(avg),
            "retention": srs.mean_retention(cards[sid], now),
            "due_count": due[sid],
            "last_studied_at": last_studied.get(sid),
        })
    return out


def subject(conn: sqlite3.Connection, subject_id: int) -> dict | None:
    found = subjects(conn, subject_id)
    return found[0] if found else None


def score_history(conn: sqlite3.Connection, subject_id: int | None = None) -> list[dict]:
    """Finished full episode-quiz attempts, oldest first."""
    sql = (
        "SELECT a.finished_at, a.score_pct, e.title, s.name AS subject FROM attempts a "
        "JOIN quizzes q ON q.id = a.quiz_id JOIN episodes e ON e.id = q.episode_id "
        "LEFT JOIN subjects s ON s.id = e.subject_id "
        "WHERE q.kind != 'review' AND a.finished_at IS NOT NULL AND a.only_missed_from IS NULL"
    )
    params: list = []
    if subject_id is not None:
        sql += " AND e.subject_id = ?"
        params.append(subject_id)
    tz = user_tz()
    return [
        {"date": local_date(r["finished_at"], tz).isoformat(), "score_pct": r["score_pct"],
         "episode_title": r["title"], "subject": r["subject"]}
        for r in conn.execute(sql + " ORDER BY a.finished_at, a.id", params)
    ]


# ── streaks & activity ──────────────────────────────────────────────────────

def _answer_days(conn: sqlite3.Connection, tz: ZoneInfo) -> dict[date, int]:
    days: dict[date, int] = defaultdict(int)
    for (ts,) in conn.execute("SELECT answered_at FROM answers"):
        days[local_date(ts, tz)] += 1
    return days


def streak(conn: sqlite3.Connection, now: datetime | None = None) -> dict:
    """{"current", "longest", "studied_today", "done_today"}."""
    tz = user_tz()
    days = _answer_days(conn, tz)
    t = now.astimezone(tz).date() if now else today(tz)
    studied_today = t in days
    current, d = 0, t if studied_today else t - timedelta(days=1)
    while d in days:
        current += 1
        d -= timedelta(days=1)
    longest, run, prev = 0, 0, None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest, prev = max(longest, run), d
    return {"current": current, "longest": longest, "studied_today": studied_today, "done_today": days.get(t, 0)}


def stats(conn: sqlite3.Connection) -> dict:
    """Payload for GET /api/stats."""
    s = streak(conn)
    graded = conn.execute(
        "SELECT a.score, a.confidence, q.tier FROM answers a JOIN questions q ON q.id = a.question_id "
        "WHERE a.score IS NOT NULL"
    ).fetchall()
    by_tier = {t: {"correct": 0.0, "total": 0} for t in TIERS}
    by_conf: dict[int, list[float]] = {1: [], 2: [], 3: []}
    for r in graded:
        by_tier[r["tier"]]["correct"] += r["score"]
        by_tier[r["tier"]]["total"] += 1
        by_conf.setdefault(r["confidence"], []).append(r["score"])
    total_answers = conn.execute("SELECT COUNT(*) FROM answers").fetchone()[0]

    tz = user_tz()
    days = _answer_days(conn, tz)
    t = today(tz)
    activity = [
        {"date": (d := t - timedelta(days=i)).isoformat(), "answers": days.get(d, 0)} for i in range(83, -1, -1)
    ]
    return {
        "streak_days": s["current"],
        "longest_streak": s["longest"],
        "total_answers": total_answers,
        "accuracy": _pct([r["score"] for r in graded]),
        "by_tier": by_tier,
        "calibration": [{"confidence": c, "accuracy": _pct(by_conf[c]), "n": len(by_conf[c])} for c in (1, 2, 3)],
        "activity": activity,
        "score_history": score_history(conn),
    }


def _pct(scores: list[float]) -> float | None:
    return round(100 * sum(scores) / len(scores), 1) if scores else None
