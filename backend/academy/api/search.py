"""Podcast search (iTunes) and feed episode listing, for adding non-Spotify episodes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import library, netsafe

router = APIRouter()


@router.get("/search/podcasts")
def search_podcasts(q: str) -> list[dict]:
    from ..podcasts import search_podcasts as search

    if not q.strip():
        return []
    try:
        results = search(q.strip())
    except Exception as e:  # noqa: BLE001 — network errors all surface the same way
        raise HTTPException(502, f"Podcast search failed: {e}") from e
    return [{k: r.get(k) for k in ("itunes_id", "title", "publisher", "image_url", "feed_url")} for r in results]


@router.get("/search/episodes")
def search_episodes(feed_url: str) -> list[dict]:
    from ..podcasts import feed_episodes

    try:
        feed_url = netsafe.validate_url(feed_url)
        items = feed_episodes(feed_url)
    except netsafe.UnsafeURLError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Couldn't read that podcast feed: {e}") from e
    return [
        {"guid": i.get("guid"), "title": i.get("title"), "release_date": library.normalize_date(i.get("release_date")),
         "duration_s": i.get("duration_s"), "image_url": i.get("image_url"),
         "has_transcript": bool(i.get("transcript_urls"))}
        for i in items if i.get("guid")
    ]
