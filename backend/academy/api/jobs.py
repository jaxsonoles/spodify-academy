"""Job status, polled by the UI while quizzes generate."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import jobs
from ..db import tx

router = APIRouter()


@router.get("/jobs")
def list_jobs(active: bool = False) -> list[dict]:
    with tx() as conn:
        return jobs.list_jobs(conn, active=active)


@router.get("/jobs/{job_id}")
def get_job(job_id: int) -> dict:
    job = jobs.get_job(job_id)
    if job is None:
        raise HTTPException(404, f"Job {job_id} not found.")
    return job
