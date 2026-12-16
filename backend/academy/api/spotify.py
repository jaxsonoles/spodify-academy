"""Spotify connection (OAuth authorization-code flow) and history sync."""

from __future__ import annotations

import logging
import secrets

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from .. import pipeline
from ..config import settings
from ..db import get_setting, set_setting

log = logging.getLogger(__name__)
router = APIRouter()

STATE_KEY = "spotify_oauth_state"


@router.get("/spotify/login")
def login() -> RedirectResponse:
    if not settings.spotify_configured:
        return RedirectResponse("/?spotify=error", status_code=302)
    from ..spotify import authorize_url

    state = secrets.token_urlsafe(24)
    set_setting(STATE_KEY, state)
    return RedirectResponse(authorize_url(state), status_code=302)


@router.get("/spotify/callback")
def callback(code: str | None = None, state: str | None = None, error: str | None = None) -> RedirectResponse:
    expected = get_setting(STATE_KEY)
    set_setting(STATE_KEY, None)
    if error or not code or not state or not expected or not secrets.compare_digest(state, expected):
        log.warning("spotify callback rejected (error=%s, state ok=%s)", error, bool(expected and state == expected))
        return RedirectResponse("/?spotify=error", status_code=302)
    from ..spotify import current_user, exchange_code

    try:
        exchange_code(code)
        user = current_user()
    except Exception:  # noqa: BLE001 — any failure here means "not connected"; details go to the log
        log.exception("spotify token exchange failed")
        return RedirectResponse("/?spotify=error", status_code=302)
    set_setting("spotify_user", {"display_name": user.get("display_name") or user.get("id") or "Spotify user",
                                 "image_url": user.get("image_url")})
    pipeline.start_sync_job()
    return RedirectResponse("/?spotify=connected", status_code=302)


@router.post("/spotify/sync")
def sync() -> dict:
    if not pipeline.spotify_connected():
        raise HTTPException(400, "Connect Spotify first.")
    return pipeline.start_sync_job()


@router.post("/spotify/disconnect")
def disconnect() -> dict:
    pipeline.disconnect_spotify()
    return {"ok": True}
