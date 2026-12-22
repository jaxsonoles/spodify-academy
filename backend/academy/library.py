"""Persistence for the user's library: subjects, episodes and transcripts.

Every way content enters the app (Spotify sync, YouTube link, podcast search)
ends up as an `episodes` row here, keyed by its natural external id so that
re-importing the same thing returns the existing episode.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import timedelta
from typing import Any

from .db import loads, now_iso, parse_iso

# Spotify-like category colors, handed out in order as subjects are created.
PALETTE = ["#e8115b", "#1e3264", "#8d67ab", "#e1118c", "#477d95", "#ba5d07",
           "#148a08", "#509bf5", "#af2896", "#e91429", "#27856a", "#0d73ec"]


class NotFound(Exception):
    """A referenced row doesn't exist. The message is shown to the user."""


# ── subjects ────────────────────────────────────────────────────────────────

def create_subject(conn: sqlite3.Connection, name: str, color: str | None = None) -> int:
    count = conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
    return conn.execute(
        "INSERT INTO subjects(name, color, created_at) VALUES (?, ?, ?)",
        (name, color or PALETTE[count % len(PALETTE)], now_iso()),
    ).lastrowid


def find_or_create_subject(conn: sqlite3.Connection, name: str) -> int:
    name = " ".join(name.split())
    row = conn.execute("SELECT id FROM subjects WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
    return row["id"] if row else create_subject(conn, name)


def subject_names(conn: sqlite3.Connection) -> list[str]:
    return [r["name"] for r in conn.execute("SELECT name FROM subjects ORDER BY name COLLATE NOCASE")]


# ── episodes ────────────────────────────────────────────────────────────────

def get_episode(conn: sqlite3.Connection, episode_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM episodes WHERE id = ?", (episode_id,)).fetchone()
    if row is None:
        raise NotFound(f"Episode {episode_id} not found.")
    return row


def insert_episode(conn: sqlite3.Connection, **fields: Any) -> int:
    now = now_iso()
    fields.setdefault("created_at", now)
    fields.setdefault("updated_at", now)
    cols = ", ".join(fields)
    marks = ", ".join("?" * len(fields))
    return conn.execute(f"INSERT INTO episodes({cols}) VALUES ({marks})", tuple(fields.values())).lastrowid


def episode_query(row: sqlite3.Row):
    """The ingest layer's EpisodeQuery for an episode row."""
    from .transcripts import EpisodeQuery

    return EpisodeQuery(
        title=row["title"],
        show_name=row["show_name"],
        duration_s=row["duration_s"],
        release_date=row["release_date"],
        description=row["description"],
        youtube_id=row["youtube_id"],
        rss_feed_url=row["rss_feed_url"],
        rss_guid=row["rss_guid"],
        audio_url=row["audio_url"],
        spotify_id=row["spotify_id"],
    )


def upsert_spotify_episodes(conn: sqlite3.Connection, items: list[dict]) -> tuple[int, int, list[int]]:
    """Insert/refresh Spotify history items (newest first).

    Returns (added, updated, newly_played_ids). "Newly played" means fully
    played now but not before (or never seen before). `listened_at` is set once,
    staggered by a second per item so the history's order survives.
    """
    added = updated = 0
    newly_played: list[int] = []
    base = now_iso()
    for i, item in enumerate(items):
        listened = "played" if item.get("fully_played") else "in_progress"
        fields = {
            "title": item.get("title") or "Untitled episode",
            "show_name": item.get("show_name"),
            "publisher": item.get("publisher"),
            "description": item.get("description"),
            "image_url": item.get("image_url"),
            "url": item.get("url"),
            "duration_s": int(item["duration_ms"] / 1000) if item.get("duration_ms") else None,
            "release_date": normalize_date(item.get("release_date")),
            "resume_s": int(item["resume_ms"] / 1000) if item.get("resume_ms") is not None else None,
        }
        row = conn.execute(
            "SELECT id, listened FROM episodes WHERE spotify_id = ?", (item["spotify_id"],)
        ).fetchone()
        if row is None:
            eid = insert_episode(
                conn, source="spotify", spotify_id=item["spotify_id"], listened=listened,
                listened_at=_seconds_before(base, i), **fields,
            )
            added += 1
            if listened == "played":
                newly_played.append(eid)
            continue
        # Never downgrade: Spotify reports a replayed episode as in progress again.
        if row["listened"] == "played":
            listened = "played"
        elif listened == "played":
            newly_played.append(row["id"])
        cols = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(
            f"UPDATE episodes SET {cols}, listened = ?, updated_at = ? WHERE id = ?",
            (*fields.values(), listened, now_iso(), row["id"]),
        )
        updated += 1
    return added, updated, newly_played


def import_youtube(conn: sqlite3.Connection, url: str) -> int:
    """Episode id for a YouTube link, fetching metadata only for new videos."""
    from .jobs import UserError
    from .youtube import parse_video_id, video_metadata

    video_id = parse_video_id(url.strip())
    if not video_id:
        raise UserError("That doesn't look like a YouTube video link.")
    row = conn.execute("SELECT id FROM episodes WHERE source = 'youtube' AND youtube_id = ?", (video_id,)).fetchone()
    if row:
        return row["id"]
    try:
        meta = video_metadata(video_id)
    except Exception as e:  # noqa: BLE001 — yt-dlp raises many types; all mean "couldn't read it"
        raise UserError(f"Couldn't read that YouTube video: {e}") from e
    return insert_episode(
        conn, source="youtube", youtube_id=video_id,
        title=meta.get("title") or "YouTube video",
        show_name=meta.get("channel"),
        description=meta.get("description"),
        image_url=meta.get("thumbnail"),
        url=meta.get("url") or f"https://www.youtube.com/watch?v={video_id}",
        duration_s=meta.get("duration_s"),
        release_date=normalize_date(meta.get("upload_date")),
    )


def import_rss(conn: sqlite3.Connection, feed_url: str, guid: str) -> int:
    """Episode id for a podcast-feed episode, reading the feed only for new ones."""
    from . import netsafe
    from .jobs import UserError
    from .podcasts import feed_episodes, feed_info

    try:
        feed_url = netsafe.validate_url(feed_url)
    except netsafe.UnsafeURLError as e:
        raise UserError(str(e)) from e
    row = conn.execute(
        "SELECT id FROM episodes WHERE source = 'rss' AND rss_feed_url = ? AND rss_guid = ?", (feed_url, guid)
    ).fetchone()
    if row:
        return row["id"]
    try:
        items = feed_episodes(feed_url, limit=1000)
        show = feed_info(feed_url)
    except Exception as e:  # noqa: BLE001 — network/parse errors all mean "couldn't read the feed"
        raise UserError(f"Couldn't read that podcast feed: {e}") from e
    item = next((i for i in items if i.get("guid") == guid), None)
    if item is None:
        raise UserError("That episode is no longer in the podcast's feed.")
    return insert_episode(
        conn, source="rss", rss_feed_url=feed_url, rss_guid=guid,
        audio_url=item.get("audio_url"),
        title=item.get("title") or "Untitled episode",
        show_name=show.get("title"),
        publisher=show.get("publisher"),
        description=item.get("description"),
        image_url=item.get("image_url") or show.get("image_url"),
        duration_s=item.get("duration_s"),
        release_date=normalize_date(item.get("release_date")),
    )


def normalize_date(value: Any) -> str | None:
    """YYYY-MM-DD from "2024-05-01", "20240501" (yt-dlp), or Spotify's "2024"/"2024-05"."""
    if not value:
        return None
    s = str(value).strip()
    if re.fullmatch(r"\d{8}", s):
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    m = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", s)
    if not m:
        return None
    return f"{m.group(1)}-{m.group(2) or '01'}-{m.group(3) or '01'}"


def _seconds_before(iso: str, seconds: int) -> str:
    return now_iso(parse_iso(iso) - timedelta(seconds=seconds))


# ── transcripts ─────────────────────────────────────────────────────────────

def load_transcript(conn: sqlite3.Connection, episode_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM transcripts WHERE episode_id = ?", (episode_id,)).fetchone()
    if row is None:
        return None
    return {
        "source": row["source"], "language": row["language"], "word_count": row["word_count"],
        "segments": loads(row["segments"], []), "meta": loads(row["meta"], {}),
    }


def save_transcript(conn: sqlite3.Connection, episode_id: int, transcript) -> dict:
    """Store an ingest `Transcript`; returns the same dict shape as load_transcript."""
    segments = [{"start": round(float(s.start), 2), "text": s.text} for s in transcript.segments if s.text]
    data = {
        "source": transcript.source, "language": transcript.language,
        "word_count": transcript.word_count(), "segments": segments, "meta": transcript.meta or {},
    }
    conn.execute(
        "INSERT OR REPLACE INTO transcripts(episode_id, source, language, segments, word_count, meta, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (episode_id, data["source"], data["language"], json.dumps(segments), data["word_count"],
         json.dumps(data["meta"]), now_iso()),
    )
    return data
