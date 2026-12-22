"""Subjects: the school-style buckets episodes are graded in."""

from __future__ import annotations

import re
import sqlite3
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, Field

from .. import grades, library
from ..db import tx
from .views import episode_summaries

router = APIRouter()


def _hex(v: str) -> str:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        raise ValueError("color must be a hex value like #e8115b")
    return v.lower()


HexColor = Annotated[str, AfterValidator(_hex)]


def _subject_or_404(conn: sqlite3.Connection, subject_id: int) -> dict:
    s = grades.subject(conn, subject_id)
    if s is None:
        raise HTTPException(404, f"Subject {subject_id} not found.")
    return s


@router.get("/subjects")
def list_subjects() -> list[dict]:
    with tx() as conn:
        return grades.subjects(conn)


@router.get("/subjects/{subject_id}")
def get_subject(subject_id: int) -> dict:
    with tx() as conn:
        s = _subject_or_404(conn, subject_id)
        history = grades.score_history(conn, subject_id)
        return {
            **s,
            "episodes": episode_summaries(conn, "e.subject_id = ?", (subject_id,)),
            "score_history": [{"date": h["date"], "score_pct": h["score_pct"]} for h in history],
        }


class SubjectCreate(BaseModel):
    name: str = Field(max_length=60)
    color: HexColor | None = None


@router.post("/subjects")
def create_subject(body: SubjectCreate) -> dict:
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(400, "Subject name can't be blank.")
    with tx() as conn:
        if conn.execute("SELECT 1 FROM subjects WHERE name = ? COLLATE NOCASE", (name,)).fetchone():
            raise HTTPException(409, f"There's already a subject called {name}.")
        subject_id = library.create_subject(conn, name, body.color)
        return _subject_or_404(conn, subject_id)


class SubjectPatch(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    color: HexColor | None = None


@router.patch("/subjects/{subject_id}")
def patch_subject(subject_id: int, body: SubjectPatch) -> dict:
    with tx() as conn:
        _subject_or_404(conn, subject_id)
        if body.name is not None:
            name = " ".join(body.name.split())
            if not name:
                raise HTTPException(400, "Subject name can't be blank.")
            clash = conn.execute("SELECT id FROM subjects WHERE name = ? COLLATE NOCASE AND id != ?",
                                 (name, subject_id)).fetchone()
            if clash:
                raise HTTPException(409, f"There's already a subject called {name}. Merge them instead.")
            conn.execute("UPDATE subjects SET name = ? WHERE id = ?", (name, subject_id))
        if body.color is not None:
            conn.execute("UPDATE subjects SET color = ? WHERE id = ?", (body.color, subject_id))
        return _subject_or_404(conn, subject_id)


class MergeRequest(BaseModel):
    into_id: int


@router.post("/subjects/{subject_id}/merge")
def merge_subject(subject_id: int, body: MergeRequest) -> dict:
    if body.into_id == subject_id:
        raise HTTPException(400, "A subject can't be merged into itself.")
    with tx() as conn:
        _subject_or_404(conn, subject_id)
        _subject_or_404(conn, body.into_id)
        conn.execute("UPDATE episodes SET subject_id = ? WHERE subject_id = ?", (body.into_id, subject_id))
        conn.execute("DELETE FROM subjects WHERE id = ?", (subject_id,))
    return {"ok": True}
