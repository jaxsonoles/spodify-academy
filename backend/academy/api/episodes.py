"""Episodes, adding content (YouTube / podcast feed), and starting quiz jobs."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import jobs, library, pipeline
from ..db import now_iso, tx
from .views import QUIZZED, episode_detail, episode_summaries, episode_summary

router = APIRouter()


@router.get("/episodes")
def list_episodes(
    filter: Literal["all", "quizzed", "unquizzed"] = "all", subject_id: int | None = None, q: str | None = None
) -> list[dict]:
    where, params = [], []
    if filter == "quizzed":
        where.append(QUIZZED)
    elif filter == "unquizzed":
        where.append(f"NOT {QUIZZED}")
    if subject_id is not None:
        where.append("e.subject_id = ?")
        params.append(subject_id)
    if q and q.strip():
        where.append("(e.title LIKE ? OR e.show_name LIKE ?)")
        params += [f"%{q.strip()}%"] * 2
    with tx() as conn:
        return episode_summaries(conn, " AND ".join(where), params)


@router.get("/episodes/{episode_id}")
def get_episode(episode_id: int) -> dict:
    with tx() as conn:
        return episode_detail(conn, episode_id)


class EpisodePatch(BaseModel):
    subject_id: int | None = None
    subject_name: str | None = Field(default=None, max_length=60)


@router.patch("/episodes/{episode_id}")
def patch_episode(episode_id: int, body: EpisodePatch) -> dict:
    with tx() as conn:
        library.get_episode(conn, episode_id)
        if body.subject_name is not None:
            name = " ".join(body.subject_name.split())
            if not name:
                raise HTTPException(400, "Subject name can't be blank.")
            subject_id = library.find_or_create_subject(conn, name)
        elif body.subject_id is not None:
            if not conn.execute("SELECT 1 FROM subjects WHERE id = ?", (body.subject_id,)).fetchone():
                raise HTTPException(404, f"Subject {body.subject_id} not found.")
            subject_id = body.subject_id
        else:
            raise HTTPException(400, "Send subject_id or subject_name.")
        conn.execute("UPDATE episodes SET subject_id = ?, updated_at = ? WHERE id = ?",
                     (subject_id, now_iso(), episode_id))
        return episode_detail(conn, episode_id)


@router.delete("/episodes/{episode_id}")
def delete_episode(episode_id: int) -> dict:
    with tx() as conn:
        ep = library.get_episode(conn, episode_id)
        subject_id = ep["subject_id"]
        conn.execute("DELETE FROM episodes WHERE id = ?", (episode_id,))
        # Review sessions don't belong to an episode, so the cascade can't reach them;
        # drop the ones this deletion left empty.
        conn.execute("DELETE FROM quizzes WHERE kind = 'review' "
                     "AND NOT EXISTS (SELECT 1 FROM quiz_items i WHERE i.quiz_id = quizzes.id)")
        if subject_id is not None:
            conn.execute(
                "DELETE FROM subjects WHERE id = ? "
                "AND NOT EXISTS (SELECT 1 FROM episodes e WHERE e.subject_id = subjects.id)",
                (subject_id,),
            )
    return {"ok": True}


@router.get("/episodes/{episode_id}/transcript")
def get_transcript(episode_id: int) -> dict:
    with tx() as conn:
        library.get_episode(conn, episode_id)
        t = library.load_transcript(conn, episode_id)
    if t is None:
        raise HTTPException(404, "No transcript yet — it's fetched when the first quiz is made.")
    return {"source": t["source"], "segments": t["segments"]}


class QuizRequest(BaseModel):
    question_count: int | None = Field(default=None, ge=3, le=50)
    focus: str | None = Field(default=None, max_length=300)


@router.post("/episodes/{episode_id}/quiz")
def make_quiz(episode_id: int, body: QuizRequest | None = None) -> dict:
    body = body or QuizRequest()
    return pipeline.start_quiz_job(episode_id, question_count=body.question_count, focus=body.focus)


# ── imports ─────────────────────────────────────────────────────────────────

class YouTubeImport(BaseModel):
    url: str = Field(min_length=1)
    make_quiz: bool = True


@router.post("/import/youtube")
def import_youtube(body: YouTubeImport) -> dict:
    with tx() as conn:
        episode_id = library.import_youtube(conn, body.url)
    return _import_result(episode_id, body.make_quiz)


class RSSImport(BaseModel):
    feed_url: str = Field(min_length=1)
    guid: str = Field(min_length=1)
    make_quiz: bool = True


@router.post("/import/rss")
def import_rss(body: RSSImport) -> dict:
    with tx() as conn:
        episode_id = library.import_rss(conn, body.feed_url, body.guid)
    return _import_result(episode_id, body.make_quiz)


def _import_result(episode_id: int, make_quiz: bool) -> dict:
    """Start a quiz unless the episode already has one (re-importing is a no-op)."""
    job = None
    if make_quiz:
        with tx() as conn:
            summary = episode_summary(conn, episode_id)
        if summary["quiz_status"] == "generating":
            job = jobs.get_job(summary["active_job_id"])
        elif summary["quiz_status"] != "ready":
            job = pipeline.start_quiz_job(episode_id)
    with tx() as conn:
        return {"episode": episode_summary(conn, episode_id), "job": job}

