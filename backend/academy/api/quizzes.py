"""Quizzes, attempts and answers. All grading happens here, server-side."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import srs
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
            prev_qids, answers, _, _ = score_attempt(conn, prev)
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


@router.post("/attempts/{attempt_id}/answer")
def answer(attempt_id: int, body: AnswerRequest) -> dict:
    with tx() as conn:
        attempt = get_attempt(conn, attempt_id)
        if body.question_id not in loads(attempt["question_ids"], []):
            raise HTTPException(400, "That question isn't part of this attempt.")
        q = questions_by_id(conn, [body.question_id]).get(body.question_id)
        if q is None:
            raise NotFound("That question no longer exists (its episode was deleted).")
        existing = conn.execute("SELECT score FROM answers WHERE attempt_id = ? AND question_id = ?",
                                (attempt_id, body.question_id)).fetchone()
        if existing:  # a resubmit (double tap, retry): same feedback, no second review
            return feedback(q, existing["score"])
        if attempt["finished_at"]:
            raise HTTPException(409, "This attempt is already finished.")

        if q["type"] == "mcq":
            try:
                choice = int(body.response)
            except ValueError:
                raise HTTPException(400, "Multiple-choice answers are a choice index (0–3).") from None
            score: float | None = 1.0 if choice == q["answer_index"] else 0.0
        else:
            score = None  # awaits /self-grade
        conn.execute(
            "INSERT INTO answers(attempt_id, question_id, response, score, confidence, time_ms, answered_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (attempt_id, q["id"], str(body.response), score, body.confidence, body.time_ms, now_iso()),
        )
        if score is not None:
            srs.record_review(conn, q["id"], score, body.confidence)
        return feedback(q, score)


class SelfGradeRequest(BaseModel):
    question_id: int
    score: Literal[0, 0.5, 1]


@router.post("/attempts/{attempt_id}/self-grade")
def self_grade(attempt_id: int, body: SelfGradeRequest) -> dict:
    with tx() as conn:
        get_attempt(conn, attempt_id)
        row = conn.execute(
            "SELECT a.score, a.confidence, q.type FROM answers a JOIN questions q ON q.id = a.question_id "
            "WHERE a.attempt_id = ? AND a.question_id = ?", (attempt_id, body.question_id),
        ).fetchone()
        if row is None:
            raise HTTPException(400, "Answer the question before grading it.")
        if row["type"] != "short":
            raise HTTPException(400, "Only short answers are self-graded.")
        conn.execute("UPDATE answers SET score = ? WHERE attempt_id = ? AND question_id = ?",
                     (float(body.score), attempt_id, body.question_id))
        if row["score"] is None:  # first grade schedules the card; a correction only fixes the score
            srs.record_review(conn, body.question_id, float(body.score), row["confidence"])
    return {"ok": True}


@router.post("/attempts/{attempt_id}/finish")
def finish(attempt_id: int) -> dict:
    with tx() as conn:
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
