"""Row → JSON shapes from docs/API.md, shared by the routers.

Kept separate from the routers so every endpoint returning an
`EpisodeSummary`, `Question` or attempt result builds it the same way.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from .. import grades, srs
from ..db import loads, now_iso
from ..library import NotFound, get_episode

TIERS = grades.TIERS
RECENT_ORDER = "ORDER BY COALESCE(e.listened_at, e.created_at) DESC, e.id DESC"
QUIZZED = (
    "EXISTS (SELECT 1 FROM quizzes q WHERE q.episode_id = e.id AND q.kind != 'review' AND q.status = 'ready')"
)


def episode_summaries(
    conn: sqlite3.Connection, where: str = "", params: tuple | list = (), *, order: str = RECENT_ORDER,
    limit: int | None = None,
) -> list[dict]:
    sql = (
        "SELECT e.*, s.name AS subject_name, s.color AS subject_color FROM episodes e "
        f"LEFT JOIN subjects s ON s.id = e.subject_id {('WHERE ' + where) if where else ''} {order}"
    )
    if limit:
        sql += f" LIMIT {int(limit)}"
    rows = conn.execute(sql, params).fetchall()
    if not rows:
        return []

    scores = grades.episode_scores(conn)
    ready = {r[0] for r in conn.execute(
        "SELECT DISTINCT episode_id FROM quizzes WHERE kind != 'review' AND status = 'ready'")}
    active: dict[int, int] = {}
    last_job_status: dict[int, str] = {}
    for r in conn.execute("SELECT id, episode_id, status FROM jobs WHERE kind = 'quiz' AND episode_id IS NOT NULL "
                          "ORDER BY id"):
        last_job_status[r["episode_id"]] = r["status"]
        if r["status"] in ("queued", "running"):
            active[r["episode_id"]] = r["id"]

    out = []
    for e in rows:
        eid = e["id"]
        if eid in active:
            status = "generating"
        elif eid in ready:
            status = "ready"
        elif last_job_status.get(eid) == "failed":
            status = "failed"
        else:
            status = "none"
        score = scores.get(eid, {})
        out.append({
            "id": eid,
            "source": e["source"],
            "title": e["title"],
            "show_name": e["show_name"],
            "image_url": e["image_url"],
            "duration_s": e["duration_s"],
            "release_date": e["release_date"],
            "listened": e["listened"],
            "subject": {"id": e["subject_id"], "name": e["subject_name"], "color": e["subject_color"]}
            if e["subject_id"] else None,
            "best_score": score.get("best"),
            "last_score": score.get("last"),
            "grade": grades.letter(score.get("last")),
            "quiz_status": status,
            "active_job_id": active.get(eid),
            "url": e["url"],
        })
    return out


def episode_summary(conn: sqlite3.Connection, episode_id: int) -> dict:
    found = episode_summaries(conn, "e.id = ?", (episode_id,))
    if not found:
        raise NotFound(f"Episode {episode_id} not found.")
    return found[0]


def episode_detail(conn: sqlite3.Connection, episode_id: int) -> dict:
    out = episode_summary(conn, episode_id)
    e = get_episode(conn, episode_id)
    t = conn.execute("SELECT source, word_count FROM transcripts WHERE episode_id = ?", (episode_id,)).fetchone()
    quizzes = conn.execute(
        "SELECT z.id, z.kind, z.status, z.created_at, COUNT(i.question_id) AS question_count FROM quizzes z "
        "LEFT JOIN quiz_items i ON i.quiz_id = z.id WHERE z.episode_id = ? GROUP BY z.id ORDER BY z.id",
        (episode_id,),
    ).fetchall()
    attempts = conn.execute(
        "SELECT a.id, a.quiz_id, a.score_pct, a.correct, a.total, a.finished_at FROM attempts a "
        "JOIN quizzes z ON z.id = a.quiz_id WHERE z.episode_id = ? AND a.finished_at IS NOT NULL "
        "ORDER BY a.finished_at DESC",
        (episode_id,),
    ).fetchall()
    cards = conn.execute(
        "SELECT c.card, c.due_at, c.last_review_at, c.reps, c.suspended FROM cards c JOIN questions q ON q.id = c.question_id "
        "WHERE q.episode_id = ?",
        (episode_id,),
    ).fetchall()
    reviewed = [c for c in cards if c["last_review_at"] and not c["suspended"]]
    now = datetime.now(UTC)
    now_s = now_iso(now)
    retention_cards = [c["card"] for c in reviewed if srs.qualifies_for_retention(c["last_review_at"], c["reps"], now)]
    out.update(
        description=e["description"],
        topics=loads(e["topics"], []),
        guide=loads(e["guide"]),
        transcript={"source": t["source"], "word_count": t["word_count"]} if t else None,
        quizzes=[dict(q) for q in quizzes],
        attempts=[dict(a) for a in attempts],
        card_stats={
            "total": len(cards),
            "due": sum(c["due_at"] <= now_s for c in reviewed),
            "retention": srs.mean_retention(retention_cards, now),
        },
    )
    return out


# ── questions & attempts ────────────────────────────────────────────────────

QUESTION_SELECT = (
    "SELECT q.*, e.title AS episode_title, e.image_url AS episode_image_url, e.show_name AS episode_show_name "
    "FROM questions q JOIN episodes e ON e.id = q.episode_id"
)


def questions_by_id(conn: sqlite3.Connection, ids: list[int]) -> dict[int, sqlite3.Row]:
    if not ids:
        return {}
    rows = conn.execute(f"{QUESTION_SELECT} WHERE q.id IN ({','.join('?' * len(ids))})", ids).fetchall()
    return {r["id"]: r for r in rows}


def question_out(q: sqlite3.Row) -> dict:
    """A question as sent to the player, without the answer fields."""
    return {
        "id": q["id"], "type": q["type"], "tier": q["tier"], "concept": q["concept"], "prompt": q["prompt"],
        "choices": loads(q["choices"]),
        "episode": {"id": q["episode_id"], "title": q["episode_title"], "image_url": q["episode_image_url"],
                    "show_name": q["episode_show_name"]},
    }


def questions_out(conn: sqlite3.Connection, ids: list[int]) -> list[dict]:
    rows = questions_by_id(conn, ids)
    return [question_out(rows[i]) for i in ids if i in rows]


def feedback(q: sqlite3.Row, score: float | None) -> dict:
    """What the player shows after an answer."""
    return {
        "question_id": q["id"],
        "correct": None if score is None else score >= 1,
        "score": score,
        "answer_index": q["answer_index"] if q["type"] == "mcq" else None,
        "answer_text": q["answer_text"],
        "key_points": loads(q["key_points"], []),
        "explanation": q["explanation"],
        "quote": q["quote"],
        "timestamp_s": q["timestamp_s"],
    }


def score_attempt(
    conn: sqlite3.Connection, attempt: sqlite3.Row
) -> tuple[list[int], dict[int, sqlite3.Row], float, int]:
    """(question ids, answers by question, correct, total). Unanswered and
    not-yet-self-graded questions count as 0. Questions deleted with their
    episode since the attempt started are left out of the ids and the total."""
    qids = loads(attempt["question_ids"], [])
    if qids:
        found = conn.execute(f"SELECT id FROM questions WHERE id IN ({','.join('?' * len(qids))})", qids)
        existing = {r[0] for r in found}
        qids = [q for q in qids if q in existing]
    rows = conn.execute("SELECT * FROM answers WHERE attempt_id = ?", (attempt["id"],))
    answers = {r["question_id"]: r for r in rows}
    correct = sum(answers[q]["score"] or 0 for q in qids if q in answers)
    return qids, answers, correct, len(qids)


def attempt_result(conn: sqlite3.Connection, attempt_id: int) -> dict:
    attempt = get_attempt(conn, attempt_id)
    qids, answers, live_correct, live_total = score_attempt(conn, attempt)
    if attempt["finished_at"]:
        correct = attempt["correct"] if attempt["correct"] is not None else live_correct
        total = attempt["total"] if attempt["total"] is not None else live_total
        score_pct = attempt["score_pct"] if attempt["score_pct"] is not None else percent(correct, total)
    else:
        correct, total = live_correct, live_total
        score_pct = percent(correct, total)
    questions = questions_by_id(conn, qids)

    by_tier = {t: {"correct": 0.0, "total": 0} for t in TIERS}
    missed = []
    for qid in qids:
        q = questions.get(qid)
        if q is None:
            continue
        a = answers.get(qid)
        score = (a["score"] or 0) if a else 0
        by_tier[q["tier"]]["correct"] += score
        by_tier[q["tier"]]["total"] += 1
        if score < 1:
            missed.append({
                "question_id": qid,
                "prompt": q["prompt"],
                "answer_text": q["answer_text"],
                "explanation": q["explanation"],
                "timestamp_s": q["timestamp_s"],
                "repeat_score": a["repeat_score"] if a is not None else None,
            })

    quiz = conn.execute(
        "SELECT q.episode_id, e.id AS ep_id, e.title AS ep_title, e.image_url AS ep_image_url, "
        "e.show_name AS ep_show_name, e.subject_id "
        "FROM quizzes q LEFT JOIN episodes e ON e.id = q.episode_id WHERE q.id = ?",
        (attempt["quiz_id"],),
    ).fetchone()
    episode = (
        {
            "id": quiz["ep_id"],
            "title": quiz["ep_title"],
            "image_url": quiz["ep_image_url"],
            "show_name": quiz["ep_show_name"],
        }
        if quiz and quiz["ep_id"] is not None
        else None
    )
    return {
        "attempt_id": attempt["id"],
        "quiz_id": attempt["quiz_id"],
        "score_pct": score_pct,
        "correct": correct,
        "total": total,
        "grade": grades.letter(score_pct),
        "by_tier": by_tier,
        "missed": missed,
        "repeat_fixed": sum(1 for m in missed if m["repeat_score"] is not None and m["repeat_score"] >= 1),
        "overconfident": sum(1 for a in answers.values() if a["score"] == 0 and a["confidence"] == 3),
        "next_review_at": srs.next_due_at(conn, qids, after=datetime.now(UTC)),
        "subject": grades.subject(conn, quiz["subject_id"]) if quiz and quiz["subject_id"] else None,
        "episode": episode,
        "streak_days": grades.streak(conn)["current"],
    }


def get_attempt(conn: sqlite3.Connection, attempt_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    if row is None:
        raise NotFound(f"Attempt {attempt_id} not found.")
    return row


def percent(correct: float, total: int) -> float:
    return round(100 * correct / total, 1) if total else 0.0
