"""Spaced-repetition review: what's due, and building a session from it."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import grades, srs
from ..db import now_iso, tx
from ..prefs import pref
from .quizzes import create_attempt
from .views import questions_out

router = APIRouter()


@router.get("/review/summary")
def summary() -> dict:
    with tx() as conn:
        subjects = {s["id"]: s for s in grades.subjects(conn)}
        return {
            "due_count": srs.due_count(conn),
            "due_by_subject": [{"subject": s, "due": s["due_count"]} for s in subjects.values() if s["due_count"]],
            "next_due_at": srs.next_due_at(conn),
            "new_cards": conn.execute("SELECT COUNT(*) FROM cards WHERE last_review_at IS NULL").fetchone()[0],
        }


class SessionRequest(BaseModel):
    limit: int | None = Field(default=None, ge=1, le=200)   # default: the daily goal
    subject_id: int | None = None


@router.post("/review/session")
def start_session(body: SessionRequest | None = None) -> dict:
    body = body or SessionRequest()
    with tx() as conn:
        limit = body.limit or pref("daily_goal")
        qids = srs.due_question_ids(conn, limit=limit, subject_id=body.subject_id)
        if not qids:
            raise HTTPException(404, "Nothing is due for review right now.")
        quiz_id = conn.execute(
            "INSERT INTO quizzes(episode_id, kind, status, created_at) VALUES (NULL, 'review', 'ready', ?)",
            (now_iso(),),
        ).lastrowid
        conn.executemany("INSERT INTO quiz_items(quiz_id, question_id, position) VALUES (?, ?, ?)",
                         [(quiz_id, qid, i) for i, qid in enumerate(qids)])
        attempt_id = create_attempt(conn, quiz_id, qids)
        return {"quiz_id": quiz_id, "attempt_id": attempt_id, "questions": questions_out(conn, qids)}
