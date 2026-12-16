import json
from datetime import UTC, datetime, timedelta

from fsrs import Rating

from academy import srs
from academy.db import now_iso, tx


def test_rating_mapping():
    for qtype in ("mcq", "short"):
        assert srs.rating_for(0, 3, qtype) == Rating.Again
        assert srs.rating_for(0, 1, qtype) == Rating.Again
        assert srs.rating_for(1, 1, qtype) == Rating.Hard          # a correct guess is a weak memory
        assert srs.rating_for(1, 2, qtype) == Rating.Good
    assert srs.rating_for(0.5, 3, "short") == Rating.Hard
    assert srs.rating_for(0.5, 1, "short") == Rating.Hard
    assert srs.rating_for(1, 3, "mcq") == Rating.Good              # recognition never earns Easy
    assert srs.rating_for(1, 3, "short") == Rating.Easy


def test_scheduler_settings():
    s = srs._scheduler
    assert s.desired_retention == 0.9 and s.maximum_interval == 365
    assert tuple(s.learning_steps) == () and tuple(s.relearning_steps) == ()


def test_intervals_are_days_and_capped_at_a_year(fresh_db):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with tx() as conn:
        qid = _seed_question(conn, 1)
        due = srs.record_review(conn, qid, 0, 2, now)          # a miss on a new card: still at least a day
        assert _parse(due) - now >= timedelta(hours=23)
        t = _parse(due)
        for _ in range(12):                                   # keep nailing it
            due = srs.record_review(conn, qid, 1, 3, t, qtype="short")
            assert _parse(due) - t <= timedelta(days=366)
            t = _parse(due)
        lapse_due = srs.record_review(conn, qid, 0, 3, t)     # a lapse: no minute-scale relearning step
        assert _parse(lapse_due) - t >= timedelta(hours=23)


def _parse(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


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


def test_session_order_lowest_retrievability_first_interleaved_and_skips_suspended(fresh_db):
    """Real FSRS cards: a card reviewed long ago with a short interval is more
    forgotten than one reviewed yesterday; confidence plays no part in the order."""
    start = datetime(2026, 1, 1, tzinfo=UTC)
    now = datetime(2026, 3, 1, tzinfo=UTC)
    with tx() as conn:
        ids = {}
        # (name, episode, day of first review, score, confidence)
        for name, ep, day, score, conf in [
            ("a_old", 1, 0, 0, 1), ("a_mid", 1, 20, 0, 2), ("b_old", 2, 1, 0, 2),
            ("b_miss_sure", 2, 50, 0, 3), ("c_new", 3, 58, 0, 2), ("c_strong", 3, 40, 1, 3),
            ("suspended", 1, 0, 0, 2),
        ]:
            qid = _seed_question(conn, ep)
            ids[qid] = name
            srs.record_review(conn, qid, score, conf, start + timedelta(days=day), qtype="short")
        by_name = {v: k for k, v in ids.items()}
        srs.set_suspended(conn, by_name["suspended"], True)
        _seed_question(conn, 3)  # never reviewed: not part of review sessions
        order = [ids[q] for q in srs.due_question_ids(conn, limit=10, now=now)]
        due = srs.due_count(conn, now)
        r = {ids[q]: srs.retrievability(c, now) for q, c in conn.execute("SELECT question_id, card FROM cards")
             if q in ids}
    assert "suspended" not in order
    assert due == len(order) == 6
    ranked = sorted(order, key=r.get)
    assert ranked[0] == "a_old" and order[0] == "a_old"
    assert order.index("b_miss_sure") > order.index("b_old")       # no "overconfident first" any more
    eps = [n[0] for n in order]
    assert all(x != y for x, y in zip(eps, eps[1:]))                 # interleaved by episode


def test_interleave_keeps_order_when_no_alternative():
    assert srs.interleave([1, 1, 2, 1], key=lambda x: x) == [1, 2, 1, 1]


def test_interleave_looks_ahead_to_avoid_a_forced_pair():
    order = srs.interleave(["a1", "b1", "a2", "b2", "c1", "c2"], key=lambda x: x[0])
    assert order == ["a1", "b1", "a2", "c1", "b2", "c2"]
    assert srs.interleave(["a1", "a2", "a3", "b1", "b2"], key=lambda x: x[0]) == ["a1", "b1", "a2", "b2", "a3"]


def test_next_due_at_after_filters_out_past_cards(fresh_db):
    now = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
    with tx() as conn:
        q1 = _seed_question(conn, 1)
        q2 = _seed_question(conn, 1)
        srs.record_review(conn, q1, 1, 2, now)
        srs.record_review(conn, q2, 1, 2, now)
        conn.execute("UPDATE cards SET due_at = '2026-05-01T00:00:00Z' WHERE question_id = ?", (q1,))
        conn.execute("UPDATE cards SET due_at = '2026-06-10T00:00:00Z' WHERE question_id = ?", (q2,))
        assert srs.next_due_at(conn, [q1, q2]) == "2026-05-01T00:00:00Z"
        assert srs.next_due_at(conn, [q1, q2], after=now) == "2026-06-10T00:00:00Z"
        assert srs.next_due_at(conn, [q1], after=now) is None


def test_qualifies_for_retention():
    now = datetime(2026, 6, 2, 12, 0, tzinfo=UTC)
    assert srs.qualifies_for_retention(None, 0, now) is False
    assert srs.qualifies_for_retention(now_iso(now), 1, now) is False
    assert srs.qualifies_for_retention(now_iso(now - timedelta(hours=23, minutes=59)), 1, now) is False
    assert srs.qualifies_for_retention(now_iso(now - timedelta(days=1)), 1, now) is True
    assert srs.qualifies_for_retention(now_iso(now), 2, now) is True
