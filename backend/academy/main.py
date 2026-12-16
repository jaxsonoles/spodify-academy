"""FastAPI app: the JSON API under /api plus the built React PWA at /.

Static caching: Vite's hashed files under /assets/ never change, so they are
cached for a year; everything that names them (index.html), the service
worker and the manifest must be revalidated on every load or the app would
never update.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import jobs, scheduler
from .api import router as api_router
from .config import REPO_ROOT, settings
from .db import init_db
from .jobs import UserError
from .library import NotFound

log = logging.getLogger("academy")
DIST = REPO_ROOT / "frontend" / "dist"
NO_CACHE = {"Cache-Control": "no-cache"}
IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    failed = jobs.fail_stale_jobs()
    if failed:
        log.warning("marked %d interrupted job(s) as failed", failed)
    if "localhost" in settings.contact_email.lower():
        log.warning(
            "ACADEMY_CONTACT_EMAIL is %r; some web-push services may reject a localhost contact — "
            "set a real mailto: email or https: URL in .env",
            settings.contact_email,
        )
    task = asyncio.create_task(scheduler.run_forever()) if settings.scheduler_enabled else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


def create_app() -> FastAPI:
    app = FastAPI(title="Spodify Academy", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json",
                  redoc_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    _add_error_handlers(app)
    app.include_router(api_router)

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "No such API endpoint.")
        index = DIST / "index.html"
        if not index.exists():
            return JSONResponse({"detail": "Frontend not built. Run `npm run build` in frontend/."}, status_code=404)
        file = _static_file(path)
        if file is None:
            return FileResponse(index, headers=NO_CACHE)
        immutable = path.startswith("assets/")
        return FileResponse(file, headers=IMMUTABLE if immutable else NO_CACHE)

    return app


def _static_file(path: str) -> Path | None:
    """A file inside dist/, or None (unknown paths fall back to the SPA)."""
    if not path:
        return None
    candidate = (DIST / path).resolve()
    if not candidate.is_relative_to(DIST.resolve()) or not candidate.is_file():
        return None
    return candidate


def _add_error_handlers(app: FastAPI) -> None:
    """Every error is {"detail": "<human readable>"} (docs/API.md)."""

    @app.exception_handler(NotFound)
    async def not_found(_: Request, e: NotFound):
        return JSONResponse({"detail": str(e)}, status_code=404)

    @app.exception_handler(UserError)
    async def user_error(_: Request, e: UserError):
        return JSONResponse({"detail": str(e)}, status_code=400)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, e: RequestValidationError):
        parts = []
        for err in e.errors():
            where = ".".join(str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path"))
            parts.append(f"{where}: {err.get('msg')}" if where else str(err.get("msg")))
        return JSONResponse({"detail": "; ".join(parts) or "Invalid request."}, status_code=422)

    @app.exception_handler(Exception)
    async def crashed(_: Request, e: Exception):
        log.exception("unhandled error")
        return JSONResponse({"detail": f"Something went wrong on the server ({type(e).__name__})."}, status_code=500)


app = create_app()
