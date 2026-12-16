import json
from datetime import UTC, datetime, timedelta

from fsrs import Rating

from academy import srs
from academy.db import now_iso, tx


def test_rating_mapping():
    assert srs.rating_for(0, 3) == Rating.Again
    assert srs.rating_for(0, 1) == Rating.Again
    assert srs.rating_for(0.5, 3) == Rating.Hard
    assert srs.rating_for(1, 1) == Rating.Hard
    assert srs.rating_for(1, 2) == Rating.Good
    assert srs.rating_for(1, 3) == Rating.Easy


def _seed_question(conn, episode_id: int) -> int:
    now = now_iso()
    if not conn.execute("SELECT 1 FROM episodes WHERE id = ?", (episode_id,)).fetchone():
        conn.execute("INSERT INTO episodes(id, source, title, created_at, updated_at) VALUES (?, 'youtube', ?, ?, ?)",
                     (episode_id, f"Ep {episode_id}", now, now))
    qid = conn.execute(
        "INSERT INTO questions(episode_id, type, tier, prompt, answer_text, created_at) "
        "VALUES (?, 'short', 'core', 'p', 'a', ?)", (episode_id, now),
    ).lastrowid
    srs.create_card(conn, qid)
    return qid


def test_reviews_schedule_in_days_and_count_lapses(fresh_db):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with tx() as conn:
        qid = _seed_question(conn, 1)
        due = srs.record_review(conn, qid, 1, 2, now)
        assert datetime.fromisoformat(due.replace("Z", "+00:00")) - now >= timedelta(days=1)
        later = now + timedelta(days=10)
        srs.record_review(conn, qid, 0, 3, later)
        row = conn.execute("SELECT * FROM cards WHERE question_id = ?", (qid,)).fetchone()
    assert row["reps"] == 2 and row["lapses"] == 1
    assert row["last_score"] == 0 and row["last_confidence"] == 3
    assert json.loads(row["card"])["card_id"] == qid


def test_new_card_answered_wrong_is_not_a_lapse(fresh_db):
    with tx() as conn:
        qid = _seed_question(conn, 1)
        srs.record_review(conn, qid, 0, 2)
        assert conn.execute("SELECT lapses FROM cards WHERE question_id = ?", (qid,)).fetchone()[0] == 0


def test_session_order_overconfident_first_then_overdue_interleaved(fresh_db):
    now = datetime(2026, 3, 1, tzinfo=UTC)
    with tx() as conn:
        ids = {}
        for name, ep, days_overdue, score, conf in [
            ("a1", 1, 9, 1, 2), ("a2", 1, 8, 1, 2), ("b1", 2, 7, 1, 2),
            ("miss", 2, 1, 0, 3), ("c1", 3, 5, 1, 2), ("future", 3, -2, 1, 2),
        ]:
            qid = _seed_question(conn, ep)
            ids[qid] = name
            conn.execute(
                "UPDATE cards SET due_at = ?, last_review_at = ?, last_score = ?, last_confidence = ? "
                "WHERE question_id = ?",
                (now_iso(now - timedelta(days=days_overdue)), now_iso(now - timedelta(days=20)), score, conf, qid),
            )
        _seed_question(conn, 3)  # never reviewed: not part of review sessions
        order = [ids[q] for q in srs.due_question_ids(conn, limit=10, now=now)]
        assert srs.due_count(conn, now) == 5
    assert order == ["miss", "a1", "b1", "a2", "c1"]


def test_interleave_keeps_order_when_no_alternative():
    assert srs.interleave([1, 1, 2, 1], key=lambda x: x) == [1, 2, 1, 1]
