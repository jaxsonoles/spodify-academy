"""FastAPI app: the JSON API under /api plus the built React PWA at /.

Static caching: Vite's hashed files under /assets/ never change, so they are
cached for a year; everything that names them (index.html), the service
worker and the manifest must be revalidated on every load or the app would
never update.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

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
            "ACADEMY_CONTACT_EMAIL is %r; some web-push services may reject a localhost contact, so "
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

    @app.middleware("http")
    async def reject_cross_site_writes(request: Request, call_next):
        if _is_api(request.url.path) and not is_own_host(request.headers.get("host", "")):
            log.warning("blocked %s %s for an unknown host name", request.method, request.url.path)
            return JSONResponse({"detail": "Unknown host name. Set ACADEMY_PUBLIC_URL to the address you use."},
                                status_code=403)
        why = cross_site_reason(request)
        if why:
            log.warning("blocked cross-site %s %s (%s)", request.method, request.url.path, why)
            return JSONResponse({"detail": "Cross-site requests are not allowed."}, status_code=403)
        return await call_next(request)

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


# CSRF: any web page can make the browser POST here, so state-changing API calls
# must come from the app's own pages. Sec-Fetch-Site (sent by every current
# browser) is the main check, since `tailscale serve` may rewrite Host. Older
# browsers get an Origin check instead. Requests with neither header (curl,
# tests) aren't from a browser and pass.
_STATE_CHANGING = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


def _origin_of(url: str) -> str | None:
    """scheme://host[:port] with the default port dropped, lowercased; None if unparseable."""
    try:
        parts = urlsplit(url.strip())
        scheme, host, port = parts.scheme.lower(), (parts.hostname or "").lower(), parts.port
    except ValueError:
        return None
    if scheme not in _DEFAULT_PORTS or not host:
        return None
    if ":" in host:
        host = f"[{host}]"
    return f"{scheme}://{host}" + (f":{port}" if port and port != _DEFAULT_PORTS[scheme] else "")


def _is_api(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def is_own_host(host: str) -> bool:
    """Whether a Host header names this server.

    DNS rebinding: a site can point its own name at this machine, and its pages then count
    as same-origin and can read every answer. It can't do that with an IP address, a name
    without a dot, .local or Tailscale's ts.net, so only those and ACADEMY_PUBLIC_URL pass.
    """
    try:
        name = urlsplit(f"//{host}").hostname or ""
        public = urlsplit(settings.public_url).hostname
    except ValueError:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and ("." not in name or name.endswith((".ts.net", ".local")) or name == public)


def cross_site_reason(request: Request) -> str | None:
    """Why a request must be rejected as cross-site, or None to let it through."""
    if request.method not in _STATE_CHANGING:
        return None
    if not _is_api(request.url.path):
        return None
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return None if site.strip().lower() in ("same-origin", "none") else f"Sec-Fetch-Site: {site}"
    origin = request.headers.get("origin")
    if origin is None:
        return None
    allowed = {_origin_of(settings.public_url)}
    host = request.headers.get("host")
    if host:
        allowed.add(_origin_of(f"{request.url.scheme}://{host}"))
    got = _origin_of(origin)
    return None if got is not None and got in allowed else f"Origin: {origin}"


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
