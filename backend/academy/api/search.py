"""Podcast search (iTunes) and feed episode listing, for adding non-Spotify episodes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import library, netsafe
from ..db import tx

router = APIRouter()


@router.get("/search/podcasts")
def search_podcasts(q: str) -> list[dict]:
    from ..podcasts import search_podcasts as search

    if not q.strip():
        return []
    try:
        results = search(q.strip())
    except Exception as e:  # noqa: BLE001 (network errors all surface the same way)
        raise HTTPException(502, f"Podcast search failed: {e}") from e
    return [{k: r.get(k) for k in ("itunes_id", "title", "publisher", "image_url", "feed_url")} for r in results]


@router.get("/search/episodes")
def search_episodes(feed_url: str) -> list[dict]:
    from ..podcasts import feed_episodes, feed_info

    try:
        feed_url = netsafe.validate_url(feed_url)
        items = feed_episodes(feed_url)
        info = feed_info(feed_url)
    except netsafe.UnsafeURLError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Couldn't read that podcast feed: {e}") from e

    show_title = (info.get("title") or "").strip().casefold() if isinstance(info, dict) else ""
    by_guid: dict[str, int] = {}
    by_title: dict[str, int] = {}
    with tx() as conn:
        for r in conn.execute(
            "SELECT id, rss_guid FROM episodes WHERE rss_guid IS NOT NULL "
            "AND (rss_feed_url = ? OR rss_feed_url IS NULL) ORDER BY (rss_feed_url = ?) DESC, id",
            (feed_url, feed_url),
        ):
            by_guid.setdefault(r["rss_guid"], r["id"])
        if show_title:
            for r in conn.execute(
                "SELECT id, title, show_name FROM episodes WHERE show_name IS NOT NULL ORDER BY id"
            ):
                if r["show_name"].strip().casefold() == show_title:
                    by_title.setdefault(r["title"].strip().casefold(), r["id"])

    out = []
    for i in items:
        guid = i.get("guid")
        if not guid:
            continue
        title = i.get("title")
        eid = by_guid.get(guid)
        if eid is None and title:
            eid = by_title.get(title.strip().casefold())
        out.append({
            "guid": guid,
            "title": title,
            "release_date": library.normalize_date(i.get("release_date")),
            "duration_s": i.get("duration_s"),
            "image_url": i.get("image_url"),
            "has_transcript": bool(i.get("transcript_urls")),
            "episode_id": eid,
        })
    return out
