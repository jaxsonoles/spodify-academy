"""Spotify connection (OAuth authorization-code flow) and history sync."""

from __future__ import annotations

import logging
import secrets
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from .. import pipeline, spotify
from ..config import settings
from ..db import get_setting, set_setting

log = logging.getLogger(__name__)
router = APIRouter()

STATE_KEY = "spotify_oauth_state"
OAUTH_STATE_TTL_S = 600  # 10 minutes


@router.get("/spotify/login")
def login() -> RedirectResponse:
    if not settings.spotify_configured:
        return RedirectResponse("/?spotify=error", status_code=302)

    state = secrets.token_urlsafe(24)
    set_setting(STATE_KEY, {"state": state, "exp": time.time() + OAUTH_STATE_TTL_S})
    return RedirectResponse(spotify.authorize_url(state), status_code=302)


@router.get("/spotify/callback")
def callback(code: str | None = None, state: str | None = None, error: str | None = None) -> RedirectResponse:
    stored = get_setting(STATE_KEY)
    now = time.time()
    expected: str | None = None
    if isinstance(stored, dict):
        exp = stored.get("exp")
        if not isinstance(exp, (int, float)) or exp <= now:
            set_setting(STATE_KEY, None)
        else:
            expected = stored.get("state") if isinstance(stored.get("state"), str) else None
    elif stored is not None:
        set_setting(STATE_KEY, None)

    state_ok = bool(state and expected and secrets.compare_digest(state, expected))
    if state_ok:
        set_setting(STATE_KEY, None)

    if error or not code or not state_ok:
        log.warning("spotify callback rejected (error=%s, state ok=%s)", error, state_ok)
        return RedirectResponse("/?spotify=error", status_code=302)

    try:
        spotify.exchange_code(code)
        user = spotify.current_user()
    except Exception:  # noqa: BLE001 (any failure here means "not connected"; details go to the log)
        spotify.disconnect()
        log.exception("spotify token exchange failed")
        return RedirectResponse("/?spotify=error", status_code=302)
    set_setting("spotify_user", {"display_name": user.get("display_name") or user.get("id") or "Spotify user",
                                 "image_url": user.get("image_url")})
    pipeline.start_sync_job()
    return RedirectResponse("/?spotify=connected", status_code=302)


@router.post("/spotify/sync")
def sync() -> dict:
    if not spotify.is_connected():
        raise HTTPException(400, "Connect Spotify first.")
    return pipeline.start_sync_job()


@router.post("/spotify/disconnect")
def disconnect() -> dict:
    pipeline.disconnect_spotify()
    return {"ok": True}
