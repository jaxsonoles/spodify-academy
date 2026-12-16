"""Spaced repetition: every question is an FSRS card (py-fsrs, target retention 0.9).

Choices worth knowing:
- No intra-day learning steps. Cards are born in an episode quiz and reviewed
  in a daily session, so the first interval should be in days, not minutes.
  Lapses keep FSRS's short relearning step so a miss comes back soon.
- Answers map to ratings with confidence: a lucky, unsure correct answer is
  "Hard", a confident one "Easy". A miss is always "Again".
- Review order puts high-confidence misses first (hypercorrection: confidently
  wrong answers are the ones most worth fixing), then the most overdue, and
  interleaves episodes so consecutive questions differ in source.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from fsrs import Card, Rating, Scheduler

from .db import now_iso

_scheduler = Scheduler(desired_retention=0.9, learning_steps=())


def rating_for(score: float, confidence: int) -> Rating:
    if score <= 0:
        return Rating.Again
    if score < 1:
        return Rating.Hard
    return {1: Rating.Hard, 2: Rating.Good, 3: Rating.Easy}.get(confidence, Rating.Good)


def new_card(question_id: int, now: datetime | None = None) -> Card:
    return Card(card_id=question_id, due=now or datetime.now(UTC))


def create_card(conn: sqlite3.Connection, question_id: int, now: datetime | None = None) -> None:
    card = new_card(question_id, now)
    conn.execute(
        "INSERT OR IGNORE INTO cards(question_id, card, due_at) VALUES (?, ?, ?)",
        (question_id, card.to_json(), now_iso(card.due)),
    )


def record_review(
    conn: sqlite3.Connection, question_id: int, score: float, confidence: int, now: datetime | None = None
) -> str:
    """Apply one answer to the question's card. Returns the new due time (ISO)."""
    now = now or datetime.now(UTC)
    row = conn.execute("SELECT card, reps, lapses FROM cards WHERE question_id = ?", (question_id,)).fetchone()
    card = Card.from_json(row["card"]) if row else new_card(question_id, now)
    was_learned = row is not None and row["reps"] > 0
    rating = rating_for(score, confidence)
    card, _ = _scheduler.review_card(card, rating, now)
    due = now_iso(card.due)
    lapse = 1 if rating == Rating.Again and was_learned else 0
    conn.execute(
        "INSERT INTO cards(question_id, card, due_at, reps, lapses, last_review_at, last_score, last_confidence) "
        "VALUES (?, ?, ?, 1, ?, ?, ?, ?) "
        "ON CONFLICT(question_id) DO UPDATE SET card = excluded.card, due_at = excluded.due_at, "
        "reps = cards.reps + 1, lapses = cards.lapses + excluded.lapses, last_review_at = excluded.last_review_at, "
        "last_score = excluded.last_score, last_confidence = excluded.last_confidence",
        (question_id, card.to_json(), due, lapse, now_iso(now), score, confidence),
    )
    return due


def retrievability(card_json: str, now: datetime | None = None) -> float:
    """Probability (0–1) the card would be recalled right now."""
    return _scheduler.get_card_retrievability(Card.from_json(card_json), now or datetime.now(UTC))


def mean_retention(card_jsons: list[str], now: datetime | None = None) -> float | None:
    """Mean retrievability as a 0–100 percentage, or None with no reviewed cards."""
    if not card_jsons:
        return None
    now = now or datetime.now(UTC)
    return round(100 * sum(retrievability(c, now) for c in card_jsons) / len(card_jsons), 1)


def due_question_ids(
    conn: sqlite3.Connection, *, limit: int, subject_id: int | None = None, now: datetime | None = None
) -> list[int]:
    """Due, already-reviewed cards in session order (see module docstring)."""
    sql = (
        "SELECT c.question_id, c.due_at, c.last_score, c.last_confidence, q.episode_id "
        "FROM cards c JOIN questions q ON q.id = c.question_id JOIN episodes e ON e.id = q.episode_id "
        "WHERE c.last_review_at IS NOT NULL AND c.due_at <= ?"
    )
    params: list = [now_iso(now)]
    if subject_id is not None:
        sql += " AND e.subject_id = ?"
        params.append(subject_id)
    rows = conn.execute(sql, params).fetchall()

    def priority(r: sqlite3.Row) -> tuple:
        overconfident_miss = r["last_score"] == 0 and r["last_confidence"] == 3
        return (0 if overconfident_miss else 1, r["due_at"])

    chosen = sorted(rows, key=priority)[:limit]
    return [r["question_id"] for r in interleave(chosen, key=lambda r: r["episode_id"])]


def interleave(items: list, key) -> list:
    """Keep the given priority order, but never put two items with the same key
    next to each other while another key is still available."""
    remaining = list(items)
    out: list = []
    while remaining:
        last = key(out[-1]) if out else None
        idx = next((i for i, it in enumerate(remaining) if key(it) != last), 0)
        out.append(remaining.pop(idx))
    return out


def next_due_at(conn: sqlite3.Connection, question_ids: list[int] | None = None) -> str | None:
    """Earliest due time among reviewed cards (optionally only these questions)."""
    sql = "SELECT MIN(due_at) FROM cards WHERE last_review_at IS NOT NULL"
    params: list = []
    if question_ids is not None:
        if not question_ids:
            return None
        sql += f" AND question_id IN ({','.join('?' * len(question_ids))})"
        params = list(question_ids)
    return conn.execute(sql, params).fetchone()[0]


def due_count(conn: sqlite3.Connection, now: datetime | None = None) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM cards WHERE last_review_at IS NOT NULL AND due_at <= ?", (now_iso(now),)
    ).fetchone()[0]

