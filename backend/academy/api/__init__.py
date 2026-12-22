"""HTTP API (docs/API.md). Every router is mounted under /api by main.py."""

from fastapi import APIRouter

from . import episodes, home, jobs, push, quizzes, review, search, settings, spotify, subjects

router = APIRouter(prefix="/api")
for module in (home, episodes, quizzes, review, subjects, settings, push, spotify, jobs, search):
    router.include_router(module.router)
