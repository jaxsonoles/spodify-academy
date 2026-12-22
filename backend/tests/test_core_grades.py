from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from academy import grades
from academy.db import now_iso, set_setting, tx


def test_letter_boundaries():
    cases = {100: "A+", 97: "A+", 96.9: "A", 93: "A", 90: "A-", 89.9: "B+", 87: "B+", 83: "B", 80: "B-",
             77: "C+", 73: "C", 70: "C-", 69.9: "D", 60: "D", 59.9: "F", 0: "F"}
    for score, letter in cases.items():
        assert grades.letter(score) == letter, score
    assert grades.letter(None) is None


def _answer_at(conn, when: datetime, score=1.0, confidence=2, tier="core"):
    now = now_iso()
    eid = conn.execute("INSERT INTO episodes(source, title, created_at, updated_at) VALUES ('youtube', 'E', ?, ?)",
                       (now, now)).lastrowid
    qid = conn.execute("INSERT INTO questions(episode_id, type, tier, prompt, answer_text, created_at) "
                       "VALUES (?, 'mcq', ?, 'p', 'a', ?)", (eid, tier, now)).lastrowid
    zid = conn.execute("INSERT INTO quizzes(episode_id, kind, created_at) VALUES (?, 'episode', ?)",
                       (eid, now)).lastrowid
    aid = conn.execute("INSERT INTO attempts(quiz_id, question_ids, started_at) VALUES (?, ?, ?)",
                       (zid, f"[{qid}]", now)).lastrowid
    conn.execute("INSERT INTO answers(attempt_id, question_id, response, score, confidence, answered_at) "
                 "VALUES (?, ?, '0', ?, ?, ?)", (aid, qid, score, confidence, now_iso(when)))


def test_streak_uses_local_days_and_survives_an_unstudied_today(fresh_db):
    set_setting("timezone", "America/Chicago")
    tz = ZoneInfo("America/Chicago")
    today = datetime.now(tz).replace(hour=12, minute=0, second=0, microsecond=0)
    with tx() as conn:
        for days_ago in (1, 2, 3, 6, 7):
            _answer_at(conn, today - timedelta(days=days_ago))
        s = grades.streak(conn)
        assert (s["current"], s["longest"], s["studied_today"]) == (3, 3, False)
        # 23:30 local yesterday is 05:30 UTC today, which still counts as yesterday.
        late = (today - timedelta(days=4)).replace(hour=23, minute=30)
        assert late.astimezone(UTC).date() != late.date()
        _answer_at(conn, late)
        _answer_at(conn, today)
        s = grades.streak(conn)
    assert (s["current"], s["longest"], s["studied_today"], s["done_today"]) == (5, 5, True, 1)


def test_stats_calibration_and_tiers(fresh_db):
    now = datetime.now(UTC)
    with tx() as conn:
        _answer_at(conn, now, score=1, confidence=3, tier="core")
        _answer_at(conn, now, score=0, confidence=3, tier="detail")
        _answer_at(conn, now, score=0.5, confidence=1, tier="deep")
        st = grades.stats(conn)
    assert st["total_answers"] == 3 and st["accuracy"] == 50.0
    assert st["by_tier"]["deep"] == {"correct": 0.5, "total": 1}
    assert st["calibration"][2] == {"confidence": 3, "accuracy": 50.0, "n": 2}
    assert st["calibration"][1]["accuracy"] is None
    assert len(st["activity"]) == 84 and st["activity"][-1]["answers"] == 3
