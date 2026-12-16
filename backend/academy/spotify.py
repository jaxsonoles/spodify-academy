"""Spotify Web API: Authorization Code flow, token refresh, podcast listening history.

Spotify exposes no listening *log* for podcasts (`/me/player/recently-played`
returns tracks only), so history is reconstructed from:
  * saved shows → their recent episodes' `resume_point` (fully_played / resume_position_ms)
  * saved episodes ("Your Episodes") with a resume_point
  * the episode playing right now
Episodes of shows the user doesn't follow are only seen while they're playing.

Tokens live in the settings table under `spotify_token`:
  {access_token, refresh_token, expires_at (unix s), scope, token_type}
"""

from __future__ import annotations

import base64
import logging
import threading
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from . import netsafe
from .config import settings
from .db import get_setting, set_setting

log = logging.getLogger(__name__)

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
TOKEN_KEY = "spotify_token"
USER_KEY = "spotify_user"
# Only what listening_history/current_user need. recently-played is not requested:
# it never includes podcast episodes.
SCOPES = ("user-read-playback-position", "user-library-read", "user-read-currently-playing")
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
MAX_RETRY_AFTER_S = 30
REFRESH_MARGIN_S = 120

# Tests swap this for httpx.MockTransport.
_transport: httpx.BaseTransport | None = None
_refresh_lock = threading.Lock()


class SpotifyError(Exception):
    """Spotify request failed. Message is user-readable."""


class SpotifyAuthError(SpotifyError):
    """Not connected, or the connection was revoked/expired. The user must (re)connect."""

    def __init__(self, message: str, *, code: str | None = None):
        super().__init__(message)
        self.code = code


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, transport=_transport)


# ---------------------------------------------------------------------------
# OAuth


def _require_config() -> None:
    if not settings.spotify_configured:
        raise SpotifyAuthError("Spotify isn't set up: add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET to .env")


def authorize_url(state: str) -> str:
    _require_config()
    q = {
        "client_id": settings.spotify_client_id,
        "response_type": "code",
        "redirect_uri": settings.spotify_redirect_uri,
        "scope": " ".join(SCOPES),
        "state": state,
    }
    return f"{AUTHORIZE_URL}?{urlencode(q)}"


def _basic_auth() -> str:
    raw = f"{settings.spotify_client_id}:{settings.spotify_client_secret}".encode()
    return "Basic " + base64.b64encode(raw).decode()


def _token_request(data: dict) -> dict:
    _require_config()
    last: Exception | None = None
    for attempt in range(2):
        try:
            with _client() as c:
                r = c.post(TOKEN_URL, data=data, headers={"Authorization": _basic_auth()})
        except httpx.HTTPError as e:
            last = e
            time.sleep(1)
            continue
        if r.status_code >= 500 and attempt == 0:
            time.sleep(1)
            continue
        if r.status_code != 200:
            try:
                body = r.json()
            except ValueError:
                body = {}
            err, desc = body.get("error", ""), body.get("error_description", "")
            if err == "invalid_client":
                raise SpotifyAuthError(
                    "Spotify rejected the client id/secret — check SPOTIFY_CLIENT_ID/SECRET",
                    code="invalid_client",
                )
            if err == "invalid_grant":
                raise SpotifyAuthError(
                    f"Spotify login expired or was revoked — reconnect Spotify ({desc or err})",
                    code="invalid_grant",
                )
            raise SpotifyError(f"Spotify token request failed (HTTP {r.status_code}: {desc or err or r.text[:120]})")
        return r.json()
    raise SpotifyError(f"Could not reach Spotify ({last})")


def _store(tok: dict, previous: dict | None = None) -> dict:
    stored = {
        "access_token": tok["access_token"],
        # Refresh responses usually omit refresh_token: keep the old one.
        "refresh_token": tok.get("refresh_token") or (previous or {}).get("refresh_token"),
        "expires_at": int(time.time()) + int(tok.get("expires_in", 3600)),
        "scope": tok.get("scope") or (previous or {}).get("scope", ""),
        "token_type": tok.get("token_type", "Bearer"),
    }
    set_setting(TOKEN_KEY, stored)
    return stored


def exchange_code(code: str) -> dict:
    """Trade the callback's ?code for tokens and persist them."""
    tok = _token_request(
        {"grant_type": "authorization_code", "code": code, "redirect_uri": settings.spotify_redirect_uri}
    )
    return _store(tok)


def is_connected() -> bool:
    tok = get_setting(TOKEN_KEY)
    return bool(tok and tok.get("refresh_token"))


def disconnect() -> None:
    set_setting(TOKEN_KEY, None)
    set_setting(USER_KEY, None)


def _refresh(tok: dict) -> dict:
    if not tok.get("refresh_token"):
        raise SpotifyAuthError("Spotify is not connected")
    try:
        new = _token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"]})
    except SpotifyAuthError as e:
        if e.code == "invalid_grant":
            disconnect()  # revoked: show "Connect Spotify" again rather than failing forever
        raise
    return _store(new, previous=tok)


def get_valid_token(force_refresh: bool = False) -> str:
    tok = get_setting(TOKEN_KEY)
    if not tok or not tok.get("access_token"):
        raise SpotifyAuthError("Spotify is not connected")
    if force_refresh or tok.get("expires_at", 0) - REFRESH_MARGIN_S <= time.time():
        with _refresh_lock:
            latest = get_setting(TOKEN_KEY) or tok  # another thread may have refreshed already
            if force_refresh and latest.get("access_token") != tok.get("access_token"):
                return latest["access_token"]
            if force_refresh or latest.get("expires_at", 0) - REFRESH_MARGIN_S <= time.time():
                latest = _refresh(latest)
            return latest["access_token"]
    return tok["access_token"]


# ---------------------------------------------------------------------------
# API calls


def _api(path: str, params: dict | None = None) -> Any:
    """GET an API path (or absolute `next` URL). Handles 401 (refresh once), 429 (Retry-After), 5xx (retry once)."""
    url = path if path.startswith("http") else f"{API}{path}"
    refreshed = False
    attempts_429 = 0
    server_retry = False
    token = get_valid_token()
    while True:
        try:
            with _client() as c:
                r = c.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
        except httpx.HTTPError as e:
            if server_retry:
                raise SpotifyError(f"Could not reach Spotify ({e})") from e
            server_retry = True
            time.sleep(1)
            continue
        if r.status_code == 204:
            return None
        if r.status_code == 401 and not refreshed:
            refreshed = True
            token = get_valid_token(force_refresh=True)
            continue
        if r.status_code == 429:
            wait = netsafe.parse_retry_after(r.headers.get("retry-after"), default=5.0)
            try:
                reason = r.json().get("reason") or (r.json().get("error") or {}).get("reason")
            except (ValueError, AttributeError):
                reason = None
            if reason == "QUOTA_EXCEEDED":  # Personal-tier account quota: Spotify says don't auto-retry
                hours = max(1, round(wait / 3600))
                raise SpotifyError(f"Spotify API quota for this app is used up — it resets in about {hours} h")
            attempts_429 += 1
            if wait > MAX_RETRY_AFTER_S or attempts_429 > 3:
                raise SpotifyError(f"Spotify rate limit hit — try again in {max(1, round(wait / 60))} min")
            time.sleep(wait)
            continue
        if r.status_code >= 500 and not server_retry:
            server_retry = True
            time.sleep(1)
            continue
        if r.status_code >= 400:
            try:
                msg = (r.json().get("error") or {}).get("message", "")
            except (ValueError, AttributeError):
                msg = r.text[:200]
            if r.status_code == 401:
                raise SpotifyAuthError("Spotify session expired — reconnect Spotify")
            if r.status_code == 403:
                raise SpotifyError(
                    "Spotify refused the request (403). In Development/Personal mode your Spotify account must be "
                    f"added under User Management in the app dashboard, and the app owner needs Premium. ({msg})"
                )
            raise SpotifyError(f"Spotify API error {r.status_code} on {path.split('?')[0]}: {msg}")
        return r.json()


def _paged(path: str, params: dict, max_items: int) -> list[dict]:
    items: list[dict] = []
    page = _api(path, params)
    while page:
        items.extend(page.get("items") or [])
        if len(items) >= max_items or not page.get("next"):
            break
        page = _api(page["next"])
    return items[:max_items]


def current_user() -> dict:
    me = _api("/me") or {}
    images = me.get("images") or []
    return {
        "display_name": me.get("display_name") or me.get("id") or "Spotify user",
        "id": me.get("id"),
        "image_url": images[0]["url"] if images else None,
    }


# ---------------------------------------------------------------------------
# Listening history


def _release_date(ep: dict) -> str | None:
    d = ep.get("release_date")
    if not d:
        return None
    prec = ep.get("release_date_precision") or "day"
    if prec == "year" and len(d) == 4:
        return f"{d}-01-01"
    if prec == "month" and len(d) == 7:
        return f"{d}-01"
    return d[:10]


def _episode_dict(ep: dict, show: dict | None = None, progress_ms: int | None = None) -> dict:
    show = show or ep.get("show") or {}
    rp = ep.get("resume_point") or {}
    images = ep.get("images") or show.get("images") or []
    resume_ms = int(rp.get("resume_position_ms") or 0)
    if progress_ms is not None:
        resume_ms = max(resume_ms, int(progress_ms))
    return {
        "spotify_id": ep.get("id"),
        "title": ep.get("name") or "",
        "show_name": show.get("name"),
        "show_id": show.get("id"),
        "publisher": show.get("publisher"),  # dropped from Dev Mode in Feb 2026, restored in the Personal tier
        "description": ep.get("description") or "",
        "image_url": images[0]["url"] if images else None,
        "duration_ms": ep.get("duration_ms"),
        "release_date": _release_date(ep),
        "resume_ms": resume_ms,
        "fully_played": bool(rp.get("fully_played")),
        "url": (ep.get("external_urls") or {}).get("spotify") or (f"https://open.spotify.com/episode/{ep['id']}" if ep.get("id") else None),
        "currently_playing": progress_ms is not None,
    }


def _listened(d: dict) -> bool:
    return d["fully_played"] or d["resume_ms"] > 0 or d["currently_playing"]


def merge_history(candidates: list[dict], limit: int) -> list[dict]:
    """Dedupe by spotify_id (keeping the strongest listening signal), keep listened ones,
    newest first: the playing episode, then by release date."""
    by_id: dict[str, dict] = {}
    for d in candidates:
        if not d.get("spotify_id"):
            continue
        cur = by_id.get(d["spotify_id"])
        if cur is None:
            by_id[d["spotify_id"]] = dict(d)
            continue
        cur["fully_played"] = cur["fully_played"] or d["fully_played"]
        cur["resume_ms"] = max(cur["resume_ms"], d["resume_ms"])
        cur["currently_playing"] = cur["currently_playing"] or d["currently_playing"]
        for k, v in d.items():
            if cur.get(k) in (None, "") and v not in (None, ""):
                cur[k] = v
    out = [d for d in by_id.values() if _listened(d)]
    out.sort(key=lambda d: (d["currently_playing"], d["release_date"] or ""), reverse=True)
    return out[:limit]


def listening_history(limit: int = 50, max_shows: int = 50, episodes_per_show: int = 20) -> list[dict]:
    """Episodes the user listened to (fully played or in progress), newest first.

    Keys: spotify_id, title, show_name, show_id, publisher, description, image_url,
    duration_ms, release_date, resume_ms, fully_played, url (+ currently_playing).
    Costs 1 + ceil(shows/50) + shows + 1–2 requests.
    """
    candidates: list[dict] = []

    # 1. Currently playing (also catches shows the user doesn't follow).
    now = _api("/me/player/currently-playing", {"additional_types": "episode", "market": "from_token"})
    if now and now.get("currently_playing_type") == "episode" and now.get("item"):
        candidates.append(_episode_dict(now["item"], progress_ms=now.get("progress_ms") or 0))

    # 2. Saved episodes ("Your Episodes").
    for it in _paged("/me/episodes", {"limit": 50, "market": "from_token"}, max_items=100):
        if it.get("episode"):
            candidates.append(_episode_dict(it["episode"]))

    # 3. Followed shows → recent episodes with a resume point.
    shows = [it["show"] for it in _paged("/me/shows", {"limit": 50}, max_items=max_shows) if it.get("show")]
    for show in shows:
        try:
            page = _api(f"/shows/{show['id']}/episodes", {"limit": episodes_per_show, "market": "from_token"})
        except SpotifyAuthError:
            raise
        except SpotifyError as e:
            log.warning("skipping show %s: %s", show.get("name"), e)
            continue
        for ep in (page or {}).get("items") or []:
            if ep:  # Spotify returns null entries for unavailable episodes
                candidates.append(_episode_dict(ep, show=show))

    return merge_history(candidates, limit)
