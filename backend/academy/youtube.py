"""YouTube: URL parsing, video metadata and search via yt-dlp (no API key needed).

A YouTube Data API key would only add quota-limited search with upload dates;
yt-dlp's `ytsearch` gives titles, channels and durations, which is all the
matcher needs. Caption fetching lives in `academy.transcripts.captions`.
"""

from __future__ import annotations

import logging
import re
import shutil
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

log = logging.getLogger(__name__)

_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com", "youtu.be"}
_PATH_PREFIXES = ("embed", "shorts", "live", "v", "e")
SOCKET_TIMEOUT_S = 20


class YouTubeError(Exception):
    """yt-dlp could not reach or read YouTube. Message is user-readable."""


def parse_video_id(url_or_id: str) -> str | None:
    """Accept a bare 11-char id or any common YouTube URL form; return the id or None."""
    s = (url_or_id or "").strip()
    if not s:
        return None
    if _ID.match(s):
        return s
    if "://" not in s:
        s = "https://" + s
    try:
        u = urlparse(s)
    except ValueError:
        return None
    host = (u.hostname or "").lower().removeprefix("www.")
    if host not in _HOSTS:
        return None
    parts = [p for p in u.path.split("/") if p]
    cand: str | None = None
    if host == "youtu.be":
        cand = parts[0] if parts else None
    elif (parts and parts[0] == "watch") or u.path in ("", "/"):
        cand = (parse_qs(u.query).get("v") or [None])[0]
    elif len(parts) >= 2 and parts[0] in _PATH_PREFIXES:
        cand = parts[1]
    elif parts and parts[0] == "attribution_link":
        inner = (parse_qs(u.query).get("u") or [""])[0]
        return parse_video_id("https://www.youtube.com" + inner) if inner else None
    if cand and _ID.match(cand):
        return cand
    return None


def video_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def js_runtimes() -> dict[str, dict]:
    """yt-dlp needs a JavaScript runtime (plus the yt-dlp-ejs package) to solve
    YouTube's player challenges; without one, audio downloads fail with HTTP 403.
    It only looks for deno by default, so offer node too."""
    found = {name: {} for name in ("deno", "node") if shutil.which(name)}
    return found or {"deno": {}}


def _ydl_opts(**extra: Any) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "js_runtimes": js_runtimes(),
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": SOCKET_TIMEOUT_S,
        "retries": 2,
        "logger": log,
    }
    opts.update(extra)
    return opts


def _extract(url: str, **opts: Any) -> dict:
    """yt-dlp extract_info with one retry. Raises YouTubeError with a readable message."""
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    last: Exception | None = None
    for attempt in range(2):
        try:
            with YoutubeDL(_ydl_opts(**opts)) as ydl:
                info = ydl.extract_info(url, download=False)
            if not info:
                raise YouTubeError("YouTube returned no data")
            return info
        except DownloadError as e:
            msg = re.sub(r"^\[youtube\] [\w-]+: ", "", str(e).removeprefix("ERROR: ").strip())
            # Permanent conditions: don't retry.
            if any(k in msg.lower() for k in ("private video", "unavailable", "removed", "members-only", "age")):
                raise YouTubeError(f"YouTube: {msg}") from e
            last = e
        except YouTubeError:
            raise
        except Exception as e:  # network hiccups inside yt-dlp surface as assorted types
            last = e
        if attempt == 0:
            time.sleep(2)
    raise YouTubeError(f"YouTube request failed: {last}") from last


def _upload_date(info: dict) -> str | None:
    d = info.get("upload_date") or info.get("release_date")
    if d and re.fullmatch(r"\d{8}", str(d)):
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    return None


def _thumb(info: dict) -> str | None:
    if info.get("thumbnail"):
        return info["thumbnail"]
    thumbs = info.get("thumbnails") or []
    if thumbs:
        best = max(thumbs, key=lambda t: (t.get("width") or 0) * (t.get("height") or 0))
        url = best.get("url")
        return ("https:" + url) if url and url.startswith("//") else url
    vid = info.get("id")
    return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg" if vid else None


def _to_video(info: dict) -> dict:
    vid = info.get("id")
    dur = info.get("duration")
    return {
        "id": vid,
        "title": info.get("title") or "",
        "channel": info.get("channel") or info.get("uploader") or "",
        "duration_s": int(dur) if dur else None,
        "upload_date": _upload_date(info),
        "thumbnail": _thumb(info),
        "description": info.get("description") or "",
        "url": video_url(vid) if vid else info.get("url"),
    }


def video_metadata(video_id: str) -> dict:
    """title, channel, duration_s, upload_date (YYYY-MM-DD), thumbnail, description, url (+ id)."""
    vid = parse_video_id(video_id) or video_id
    info = _extract(video_url(vid))
    return _to_video(info)


def search_videos(query: str, limit: int = 5) -> list[dict]:
    """Keyword search without an API key. Same keys as video_metadata; upload_date is
    None because flat search results don't carry it (call video_metadata if needed)."""
    query = re.sub(r"\s+", " ", query or "").strip()
    if not query:
        return []
    # Ask for a few extra: channels/playlists/shorts in the results are filtered out.
    info = _extract(f"ytsearch{min(limit + 3, 20)}:{query}", extract_flat="in_playlist")
    out: list[dict] = []
    for e in info.get("entries") or []:
        if not e or e.get("ie_key") not in (None, "Youtube") or not _ID.match(e.get("id") or ""):
            continue
        if "/shorts/" in (e.get("url") or ""):
            continue
        if e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        out.append(_to_video(e))
        if len(out) >= limit:
            break
    return out
