"""Spaced repetition: every question is an FSRS card (py-fsrs). See docs/LEARNING_SCIENCE.md §4.1.

Choices worth knowing:
- desired_retention 0.9, intervals capped at 365 days.
- No same-day learning or relearning steps. Cards are born in an episode quiz
  and reviewed in daily sessions, so every interval is in days. Same-day
  practice never touches FSRS: not the end-of-session re-ask (only the first
  answer to a question in an attempt is a review), not a "Retake missed"
  attempt, and not a replay of a card already reviewed that local day
  (api/quizzes.py `_is_fsrs_review`).
- Answers map to ratings with confidence. A miss is always "Again"; a half
  answer or a correct guess is "Hard" (a passing grade, but a weak memory).
  "Easy" only for a fully correct, confident free-recall answer: recognising
  the right MCQ choice is easier than producing it.
- Review order: lowest current retrievability first (most likely forgotten),
  interleaving episodes so consecutive questions differ in source.
- Suspended cards ("don't ask me this again") are never due.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import UTC, datetime, timedelta

from fsrs import Card, Rating, Scheduler

from .db import now_iso, parse_iso

_scheduler = Scheduler(desired_retention=0.9, learning_steps=(), relearning_steps=(), maximum_interval=365)

# SQL condition for "this card takes part in review" (alias c = cards).
ACTIVE = "c.last_review_at IS NOT NULL AND c.suspended = 0"
RETENTION_MIN_AGE = timedelta(days=1)


def qualifies_for_retention(last_review_at: str | None, reps: int, now: datetime | None = None) -> bool:
    """True when a card has meaningful retention (reviewed >=2x, or last review >=1 day old)."""
    if not last_review_at:
        return False
    if reps >= 2:
        return True
    now = now or datetime.now(UTC)
    return now - parse_iso(last_review_at) >= RETENTION_MIN_AGE


def rating_for(score: float, confidence: int, qtype: str = "mcq") -> Rating:
    if score <= 0:
        return Rating.Again
    if score < 1 or confidence <= 1:
        return Rating.Hard
    if confidence >= 3 and qtype == "short":
        return Rating.Easy
    return Rating.Good


def new_card(question_id: int, now: datetime | None = None) -> Card:
    return Card(card_id=question_id, due=now or datetime.now(UTC))


def create_card(conn: sqlite3.Connection, question_id: int, now: datetime | None = None) -> None:
    card = new_card(question_id, now)
    conn.execute(
        "INSERT OR IGNORE INTO cards(question_id, card, due_at) VALUES (?, ?, ?)",
        (question_id, card.to_json(), now_iso(card.due)),
    )


def record_review(
    conn: sqlite3.Connection, question_id: int, score: float, confidence: int, now: datetime | None = None,
    *, qtype: str = "mcq",
) -> str:
    """Apply one answer to the question's card. Returns the new due time (ISO)."""
    now = now or datetime.now(UTC)
    row = conn.execute("SELECT card, reps, lapses FROM cards WHERE question_id = ?", (question_id,)).fetchone()
    card = Card.from_json(row["card"]) if row else new_card(question_id, now)
    was_learned = row is not None and row["reps"] > 0
    rating = rating_for(score, confidence, qtype)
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


def set_suspended(conn: sqlite3.Connection, question_id: int, suspended: bool) -> None:
    create_card(conn, question_id)
    conn.execute("UPDATE cards SET suspended = ? WHERE question_id = ?", (int(suspended), question_id))


def due_question_ids(
    conn: sqlite3.Connection, *, limit: int, subject_id: int | None = None, now: datetime | None = None
) -> list[int]:
    """Due, already-reviewed, unsuspended cards in session order (see module docstring)."""
    now = now or datetime.now(UTC)
    sql = (
        "SELECT c.question_id, c.card, c.due_at, q.episode_id "
        "FROM cards c JOIN questions q ON q.id = c.question_id JOIN episodes e ON e.id = q.episode_id "
        f"WHERE {ACTIVE} AND c.due_at <= ?"
    )
    params: list = [now_iso(now)]
    if subject_id is not None:
        sql += " AND e.subject_id = ?"
        params.append(subject_id)
    rows = conn.execute(sql, params).fetchall()
    # Most likely forgotten first; ties (same retrievability) by how overdue.
    ranked = sorted(rows, key=lambda r: (retrievability(r["card"], now), r["due_at"], r["question_id"]))
    return [r["question_id"] for r in interleave(ranked[:limit], key=lambda r: r["episode_id"])]


def interleave(items: list, key) -> list:
    """Keep the given priority order, but never put two items with the same key
    next to each other when some order avoids it. Greedy by priority, skipping
    a pick that would force a same-key pair later on."""
    remaining = list(items)
    counts = Counter(key(it) for it in remaining)
    out: list = []
    while remaining:
        last = key(out[-1]) if out else None
        candidates = [i for i, it in enumerate(remaining) if key(it) != last]
        idx = next((i for i in candidates if _still_spreadable(counts, key(remaining[i]))),
                   candidates[0] if candidates else 0)
        item = remaining.pop(idx)
        counts[key(item)] -= 1
        out.append(item)
    return out


def _still_spreadable(counts: Counter, taking) -> bool:
    """After taking one `taking`, can the rest still be ordered with no equal neighbours
    (given that the next item must differ from `taking`)?"""
    rest = Counter(counts)
    rest[taking] -= 1
    n = sum(rest.values())
    if not n:
        return True
    top = max(rest.values())
    if top > (n + 1) // 2:
        return False
    # With an odd count the most frequent key must come next, so it can't be `taking`.
    return not (n % 2 and top == (n + 1) // 2 and rest[taking] == top and
                sum(1 for v in rest.values() if v == top) == 1)


def next_due_at(
    conn: sqlite3.Connection,
    question_ids: list[int] | None = None,
    *,
    after: datetime | None = None,
) -> str | None:
    """Earliest due time among active cards (optionally only these questions, and only strictly after `after`)."""
    sql = f"SELECT MIN(c.due_at) FROM cards c WHERE {ACTIVE}"
    params: list = []
    if after is not None:
        sql += " AND c.due_at > ?"
        params.append(now_iso(after))
    if question_ids is not None:
        if not question_ids:
            return None
        sql += f" AND c.question_id IN ({','.join('?' * len(question_ids))})"
        params.extend(question_ids)
    return conn.execute(sql, params).fetchone()[0]


def due_count(conn: sqlite3.Connection, now: datetime | None = None) -> int:
    return conn.execute(
        f"SELECT COUNT(*) FROM cards c WHERE {ACTIVE} AND c.due_at <= ?", (now_iso(now),)
    ).fetchone()[0]

