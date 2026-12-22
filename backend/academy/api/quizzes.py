"""Quizzes, attempts and answers. All grading happens here, server-side."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import grades, srs
from ..db import loads, now_iso, tx
from ..library import NotFound
from .views import (
    attempt_result,
    episode_summary,
    feedback,
    get_attempt,
    percent,
    questions_by_id,
    questions_out,
    score_attempt,
)

router = APIRouter()


def _quiz(conn, quiz_id: int):
    row = conn.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
    if row is None:
        raise NotFound(f"Quiz {quiz_id} not found.")
    return row


def _quiz_question_ids(conn, quiz_id: int) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT question_id FROM quiz_items WHERE quiz_id = ? ORDER BY position", (quiz_id,))]


@router.get("/quizzes/{quiz_id}")
def get_quiz(quiz_id: int) -> dict:
    with tx() as conn:
        quiz = _quiz(conn, quiz_id)
        return {
            "id": quiz["id"], "kind": quiz["kind"], "status": quiz["status"],
            "episode": episode_summary(conn, quiz["episode_id"]) if quiz["episode_id"] else None,
            "questions": questions_out(conn, _quiz_question_ids(conn, quiz_id)),
        }


class AttemptRequest(BaseModel):
    only_missed_from: int | None = None


def create_attempt(conn, quiz_id: int, question_ids: list[int], only_missed_from: int | None = None) -> int:
    return conn.execute(
        "INSERT INTO attempts(quiz_id, question_ids, only_missed_from, started_at) VALUES (?, ?, ?, ?)",
        (quiz_id, json.dumps(question_ids), only_missed_from, now_iso()),
    ).lastrowid


@router.post("/quizzes/{quiz_id}/attempts")
def start_attempt(quiz_id: int, body: AttemptRequest | None = None) -> dict:
    body = body or AttemptRequest()
    with tx() as conn:
        _quiz(conn, quiz_id)
        qids = _quiz_question_ids(conn, quiz_id)
        if body.only_missed_from is not None:
            prev = get_attempt(conn, body.only_missed_from)
            if prev["quiz_id"] != quiz_id:
                raise HTTPException(400, "That attempt belongs to a different quiz.")
            prev_qids, answers, _, _ = score_attempt(conn, prev)  # only questions that still exist
            qids = [q for q in prev_qids if q not in answers or (answers[q]["score"] or 0) < 1]
            if not qids:
                raise HTTPException(400, "Nothing to retake — every answer in that attempt was right.")
        if not qids:
            raise HTTPException(400, "This quiz has no questions.")
        attempt_id = create_attempt(conn, quiz_id, qids, body.only_missed_from)
        return {"attempt_id": attempt_id, "questions": questions_out(conn, qids)}


class AnswerRequest(BaseModel):
    question_id: int
    response: str | int
    confidence: Literal[1, 2, 3] = 2
    time_ms: int = Field(default=0, ge=0)


def _is_fsrs_review(conn, attempt, question_id: int) -> bool:
    """Whether a first answer in this attempt should update the question's FSRS card.

    Not for "Retake missed" attempts, and not when the card was already reviewed
    today (in the user's timezone): same-day practice would inflate stability.
    """
    if attempt["only_missed_from"] is not None:
        return False
    row = conn.execute("SELECT last_review_at FROM cards WHERE question_id = ?", (question_id,)).fetchone()
    if row is None or not row["last_review_at"]:
        return True
    tz = grades.user_tz()
    return grades.local_date(row["last_review_at"], tz) != grades.today(tz)


@router.post("/attempts/{attempt_id}/answer")
def answer(attempt_id: int, body: AnswerRequest) -> dict:
    """Grade an answer. The first answer to a question in an attempt is the one that
    counts toward the score; it also updates FSRS unless `_is_fsrs_review` says it is
    same-day practice. A second call after a score is recorded is an end-of-session
    re-ask: it gets feedback and is stored beside the first, but changes nothing (`repeat: true`).
    A repeat submission while a short answer still has `score IS NULL` updates the pending
    first-pass row in place instead."""
    with tx(immediate=True) as conn:
        attempt = get_attempt(conn, attempt_id)
        q = questions_by_id(conn, [body.question_id]).get(body.question_id)
        if q is None:  # the player skips it (its episode was deleted mid-session)
            raise NotFound("That question no longer exists (its episode was deleted).")
        if body.question_id not in loads(attempt["question_ids"], []):
            raise HTTPException(400, "That question isn't part of this attempt.")
        score = _grade(q, body.response)
        existing = conn.execute(
            "SELECT id, score FROM answers WHERE attempt_id = ? AND question_id = ?",
            (attempt_id, body.question_id),
        ).fetchone()
        if existing and existing["score"] is not None:
            conn.execute(
                "UPDATE answers SET repeat_response = ?, repeat_score = ?, repeat_at = ? WHERE id = ?",
                (str(body.response), score, now_iso(), existing["id"]),
            )
            return {**feedback(q, score), "repeat": True}
        if attempt["finished_at"]:
            raise HTTPException(409, "This attempt is already finished.")
        if existing:
            cur = conn.execute(
                "UPDATE answers SET response = ?, score = ?, confidence = ?, time_ms = ?, answered_at = ? "
                "WHERE id = ? AND score IS NULL",
                (str(body.response), score, body.confidence, body.time_ms, now_iso(), existing["id"]),
            )
            if cur.rowcount == 0:
                raise HTTPException(409, "This answer was already graded.")
        else:
            conn.execute(
                "INSERT INTO answers(attempt_id, question_id, response, score, confidence, time_ms, answered_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (attempt_id, q["id"], str(body.response), score, body.confidence, body.time_ms, now_iso()),
            )
        if score is not None and _is_fsrs_review(conn, attempt, q["id"]):
            srs.record_review(conn, q["id"], score, body.confidence, qtype=q["type"])
        return {**feedback(q, score), "repeat": False}


def _grade(q, response: str | int) -> float | None:
    """MCQ → 1 or 0; short answers → None until self-graded."""
    if q["type"] != "mcq":
        return None
    try:
        choice = int(response)
    except ValueError:
        raise HTTPException(400, "Multiple-choice answers are a choice index (0–3).") from None
    return 1.0 if choice == q["answer_index"] else 0.0


class SelfGradeRequest(BaseModel):
    question_id: int
    score: Literal[0, 0.5, 1] | None = None
    key_points_hit: list[int] | None = None   # indexes into key_points; the server derives the score


def score_from_key_points(hit: list[int], n_points: int) -> float:
    """All key points → 1, at least half → 0.5, else 0."""
    n_hit = len({i for i in hit if 0 <= i < n_points})
    if n_hit == n_points:
        return 1.0
    return 0.5 if 2 * n_hit >= n_points else 0.0


@router.post("/attempts/{attempt_id}/self-grade")
def self_grade(attempt_id: int, body: SelfGradeRequest) -> dict:
    """Grade a short answer. `key_points_hit` wins over `score` when the question has
    key points. Grading a re-ask (`repeat: true`) is stored for the record only."""
    with tx(immediate=True) as conn:
        attempt = get_attempt(conn, attempt_id)
        row = conn.execute(
            "SELECT a.id, a.score, a.confidence, a.repeat_at, q.type, q.key_points FROM answers a "
            "JOIN questions q ON q.id = a.question_id WHERE a.attempt_id = ? AND a.question_id = ?",
            (attempt_id, body.question_id),
        ).fetchone()
        if row is None:
            if not conn.execute("SELECT 1 FROM questions WHERE id = ?", (body.question_id,)).fetchone():
                raise NotFound("That question no longer exists (its episode was deleted).")
            raise HTTPException(400, "Answer the question before grading it.")
        if row["type"] != "short":
            raise HTTPException(400, "Only short answers are self-graded.")
        points = loads(row["key_points"], [])
        if body.key_points_hit is not None and points:
            score = score_from_key_points(body.key_points_hit, len(points))
        elif body.score is not None:
            score = float(body.score)
        else:
            raise HTTPException(400, "Send key_points_hit (or a score).")

        if row["repeat_at"]:
            conn.execute("UPDATE answers SET repeat_score = ? WHERE id = ?", (score, row["id"]))
            return {"ok": True, "score": score, "repeat": True}
        if attempt["finished_at"]:
            raise HTTPException(409, "This attempt is already finished.")
        if row["score"] is None:
            cur = conn.execute("UPDATE answers SET score = ? WHERE id = ? AND score IS NULL", (score, row["id"]))
            # The first grade schedules the card at most once.
            if cur.rowcount == 1 and _is_fsrs_review(conn, attempt, body.question_id):
                srs.record_review(conn, body.question_id, score, row["confidence"], qtype="short")
        else:
            conn.execute("UPDATE answers SET score = ? WHERE id = ?", (score, row["id"]))
    return {"ok": True, "score": score}


class SuspendRequest(BaseModel):
    suspended: bool = True


@router.post("/cards/{question_id}/suspend")
def suspend_card(question_id: int, body: SuspendRequest) -> dict:
    """"Don't ask me this again": a suspended card never comes up in review."""
    with tx() as conn:
        if not conn.execute("SELECT 1 FROM questions WHERE id = ?", (question_id,)).fetchone():
            raise NotFound(f"Question {question_id} not found.")
        srs.set_suspended(conn, question_id, body.suspended)
    return {"ok": True}


@router.post("/attempts/{attempt_id}/finish")
def finish(attempt_id: int) -> dict:
    with tx(immediate=True) as conn:
        attempt = get_attempt(conn, attempt_id)
        if not attempt["finished_at"]:
            _, _, correct, total = score_attempt(conn, attempt)
            conn.execute(
                "UPDATE attempts SET finished_at = ?, correct = ?, total = ?, score_pct = ? WHERE id = ?",
                (now_iso(), correct, total, percent(correct, total), attempt_id),
            )
        return attempt_result(conn, attempt_id)


@router.get("/attempts/{attempt_id}")
def get_attempt_result(attempt_id: int) -> dict:
    with tx() as conn:
        return attempt_result(conn, attempt_id)
