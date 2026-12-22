"""Find a transcript for an episode the user listened to.

Lookup order (first hit wins):
  1. a known YouTube video id → its captions
  2. the podcast's RSS feed → `<podcast:transcript>` tag on the matching item
     (feed found via Apple Podcasts search when we only know the show name)
  3. YouTube search "{show} {title}" → best video by title similarity and
     duration (±15%); weak matches are rejected, since a wrong transcript is worse
     than none
  4. local whisper on the episode audio (RSS enclosure or YouTube audio)

Fetched transcripts are cached as JSON under data/transcripts/ keyed by source
id, so retries and re-quizzes never refetch.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Callable

from .. import netsafe, podcasts, youtube
from ..config import settings
from . import captions, matching, whisper
from .models import EpisodeQuery, Segment, Transcript, TranscriptNotFound
from .parse import parse_transcript_file

__all__ = [
    "EpisodeQuery",
    "Segment",
    "Transcript",
    "TranscriptNotFound",
    "find_transcript",
    "whisper_available",
]

log = logging.getLogger(__name__)

Progress = Callable[[str], None]
MIN_WORDS = 200  # anything shorter is a stub ("transcript coming soon"), not a transcript
YT_CANDIDATES_TO_TRY = 2


def whisper_available() -> bool:
    """For GET /api/settings → whisper_available."""
    return whisper.available()


# ---------------------------------------------------------------------------
# Disk cache


def _cache_dir() -> Path:
    d = settings.data_dir / "transcripts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe(key: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", key)[:80]


def _hash(*parts: str | None) -> str:
    return hashlib.sha1("\x1f".join(p or "" for p in parts).encode()).hexdigest()[:16]


def _cache_path(source: str, key: str) -> Path:
    return _cache_dir() / f"{source}_{_safe(key)}.json"


def _cache_get(source: str, key: str) -> Transcript | None:
    p = _cache_path(source, key)
    if not p.exists():
        return None
    try:
        return Transcript.from_dict(json.loads(p.read_text()))
    except (ValueError, KeyError, TypeError):
        log.warning("ignoring corrupt transcript cache file %s", p)
        return None


def _cache_put(source: str, key: str, t: Transcript) -> None:
    p = _cache_path(source, key)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(t.to_dict(), ensure_ascii=False))
    os.replace(tmp, p)


def _lookup_key(q: EpisodeQuery) -> str:
    # Shows reuse titles ("Listener Q&A"), so the key also carries a per-episode id:
    # the Spotify id when known, else release date and duration.
    episode = f"spotify:{q.spotify_id}" if q.spotify_id else f"{q.release_date or ''}|{q.duration_s or ''}"
    return _hash((q.show_name or "").lower(), q.title.lower(), q.rss_guid, q.youtube_id, episode)


def _lookup_get(q: EpisodeQuery) -> Transcript | None:
    p = _cache_dir() / f"lookup_{_lookup_key(q)}.json"
    if not p.exists():
        return None
    try:
        ref = json.loads(p.read_text())
        return _cache_get(ref["source"], ref["key"])
    except (ValueError, KeyError):
        return None


def _lookup_put(q: EpisodeQuery, source: str, key: str) -> None:
    p = _cache_dir() / f"lookup_{_lookup_key(q)}.json"
    p.write_text(json.dumps({"source": source, "key": key, "title": q.title, "show_name": q.show_name}))


# ---------------------------------------------------------------------------
# Helpers


def _with_estimated_timing(segs: list[Segment], duration_s: int | None) -> tuple[list[Segment], bool]:
    """Untimed transcripts (plain text/HTML) all start at 0. Spread start times by word
    position so timestamped() still produces ~30 s lines. Returns (segments, estimated?)."""
    if len(segs) < 2 or len({s.start for s in segs}) > max(1, len(segs) // 10):
        return segs, False
    total_words = sum(len(s.text.split()) for s in segs) or 1
    wps = (total_words / duration_s) if duration_s else 2.6  # ~155 wpm conversational speech
    out, words_so_far = [], 0
    for s in segs:
        # Long paragraphs: split into ~sentences so lines stay short.
        for piece in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", s.text) if len(s.text) > 600 else [s.text]:
            out.append(Segment(start=round(words_so_far / wps, 1), text=piece))
            words_so_far += len(piece.split())
    return out, True


_TYPE_RANK = {"vtt": 0, "json": 1, "srt": 2, "subrip": 2, "html": 3, "plain": 4}


def _rank_transcript_link(link: dict) -> tuple[int, int]:
    t = (link.get("type") or "").lower()
    url = (link.get("url") or "").lower()
    rank = next((r for k, r in _TYPE_RANK.items() if k in t), None)
    if rank is None:
        rank = next((r for k, r in _TYPE_RANK.items() if url.split("?")[0].endswith("." + k)), 5)
    lang = (link.get("language") or "en").lower()
    return (0 if lang.startswith("en") else 1, rank)


def _describe_video(v: dict) -> str:
    dur = f", {v['duration_s'] // 60} min" if v.get("duration_s") else ""
    return f"“{v.get('title', '')[:70]}”{dur}"


# ---------------------------------------------------------------------------
# Sources


def _from_youtube(video_id: str, say: Progress, meta: dict | None = None) -> Transcript:
    cached = _cache_get("youtube", video_id)
    if cached:
        say(f"Using cached YouTube captions ({cached.word_count():,} words)")
        if meta:
            cached.meta.update(meta)
        return cached
    say("Fetching YouTube captions")
    segs, info = captions.fetch_captions(video_id)
    m = {
        "youtube_id": video_id,
        "url": youtube.video_url(video_id),
        "caption_kind": "auto" if info["is_generated"] else "manual",
    }
    m.update(meta or {})
    t = Transcript(source="youtube", language=info["language"], segments=segs, meta=m)
    if t.word_count() < MIN_WORDS:
        raise captions.CaptionsUnavailable(f"captions are too short ({t.word_count()} words)")
    _cache_put("youtube", video_id, t)
    say(f"Found YouTube captions ({t.word_count():,} words)")
    return t


def _from_rss_item(item: dict, feed_url: str, score: float, duration_s: int | None, say: Progress) -> Transcript:
    links = sorted((l for l in item.get("transcript_urls") or [] if l.get("url")), key=_rank_transcript_link)
    errors = []
    for link in links:
        key = _hash(link["url"])
        cached = _cache_get("rss", key)
        if cached:
            say(f"Using cached RSS transcript ({cached.word_count():,} words)")
            return cached
        try:
            say("Downloading the podcast's published transcript")
            raw, ctype = podcasts.fetch_text(link["url"])
            segs = parse_transcript_file(raw, link.get("type") or ctype, link["url"])
        except (podcasts.PodcastError, ValueError) as e:
            errors.append(str(e))
            continue
        segs, estimated = _with_estimated_timing(segs, duration_s or item.get("duration_s"))
        t = Transcript(
            source="rss",
            language=(link.get("language") or None),
            segments=segs,
            meta={
                "feed_url": feed_url,
                "guid": item.get("guid"),
                "episode_title": item.get("title"),
                "transcript_url": link["url"],
                "transcript_type": link.get("type"),
                "match_score": round(score, 1),
                "timing": "estimated" if estimated else "exact",
            },
        )
        if t.word_count() < MIN_WORDS:
            errors.append(f"transcript at {link['url']} is only {t.word_count()} words")
            continue
        _cache_put("rss", key, t)
        say(f"Found the podcast's own transcript ({t.word_count():,} words)")
        return t
    raise TranscriptNotFound("; ".join(errors) or "no transcript links")


def _verify_by_date(q: EpisodeQuery, scored: list, say: Progress) -> list:
    """Second chance for videos whose title was reworded for YouTube (e.g. "729. Watergate:
    The Rise of Richard Nixon (Part 1)" → "Watergate: The Bizarre Road to Nixon's Political
    Scandal"): accept only if the channel is the show's, the duration agrees, and the upload
    date is within two days of the episode's release date."""
    maybe = [
        s for s in scored
        if matching.title_score(q.title, s[1].get("title") or "", q.show_name) >= matching.DATE_VERIFY_MIN_SCORE
        and not matching.numbers_conflict(q.title, s[1].get("title") or "")
        and matching.channel_matches(q.show_name, s[1].get("channel"))
        and matching.duration_ok(q.duration_s, s[1].get("duration_s"))
    ]
    out = []
    ranked_maybe = sorted(
        maybe,
        key=lambda s: matching.youtube_rank_key(s[0], q.release_date, q.duration_s, s[1]),
        reverse=True,
    )
    for score, v, _ in ranked_maybe[:2]:
        try:
            meta = youtube.video_metadata(v["id"])
        except youtube.YouTubeError:
            continue
        days = matching.days_apart(q.release_date, meta.get("upload_date"))
        if days is not None and days <= matching.DATE_VERIFY_MAX_DAYS:
            say(f"Matched {_describe_video(v)} by channel, duration and date")
            out.append((score, {**v, "upload_date": meta.get("upload_date"), "_verified_by_date": True}, None))
    out.sort(key=lambda s: matching.youtube_rank_key(s[0], q.release_date, q.duration_s, s[1]), reverse=True)
    return out


def _search_youtube(q: EpisodeQuery, say: Progress, reasons: list[str]) -> tuple[Transcript | None, list[dict]]:
    """→ (transcript or None, accepted candidates whose captions failed, for whisper)."""
    queries: list[str] = []
    short = matching.search_title(q.title)
    for cand in (
        f"{q.show_name} {q.title}" if q.show_name else None,
        f"{q.show_name} {short}" if q.show_name and short != q.title else None,
        q.title,
    ):
        if cand and cand not in queries:
            queries.append(cand)
    seen: set[str] = set()
    scored: list[tuple[float, dict, str | None]] = []
    for query in queries:
        say(f"Searching YouTube for “{query[:80]}”")
        try:
            results = youtube.search_videos(query, limit=8)
        except youtube.YouTubeError as e:
            reasons.append(f"YouTube search failed ({e})")
            return None, []
        for v in results:
            if v["id"] in seen:
                continue
            seen.add(v["id"])
            score, why = matching.score_youtube_candidate(q.title, q.show_name, q.duration_s, v)
            scored.append((score, v, why))
        if any(why is None for _, _, why in scored):
            break  # good candidate found; skip the broader queries
    accepted = sorted(
        (s for s in scored if s[2] is None),
        key=lambda s: matching.youtube_rank_key(s[0], q.release_date, q.duration_s, s[1]),
        reverse=True,
    )
    if not accepted and q.release_date:
        accepted = _verify_by_date(q, scored, say)
    failed: list[dict] = []
    for score, v, _ in accepted[:YT_CANDIDATES_TO_TRY]:
        meta = {
            "match_score": score,
            "video_title": v["title"],
            "channel": v["channel"],
            "video_duration_s": v["duration_s"],
            "duration_delta": matching.duration_delta(q.duration_s, v["duration_s"]),
            "matched_by": "search+date" if v.get("_verified_by_date") else "search",
        }
        say(f"Matched YouTube video {_describe_video(v)} (score {score:.0f})")
        try:
            return _from_youtube(v["id"], say, meta), []
        except captions.CaptionsUnavailable as e:
            reasons.append(f"matched YouTube video {_describe_video(v)} but {e}")
            failed.append(v)
    if not accepted:
        if scored:
            best = max(scored, key=lambda s: s[0])
            reasons.append(f"no matching YouTube video (closest: {_describe_video(best[1])}: {best[2]})")
        else:
            reasons.append("no matching YouTube video")
    return None, failed


def _from_whisper(audio_url: str | None, youtube_id: str | None, say: Progress) -> Transcript:
    key = _hash(audio_url or f"yt:{youtube_id}", whisper.model_name())
    cached = _cache_get("whisper", key)
    if cached:
        say(f"Using cached local transcription ({cached.word_count():,} words)")
        return cached
    segs, info = whisper.transcribe(audio_url=audio_url, youtube_id=youtube_id, progress=say)
    meta = {"model": info["model"], "seconds_taken": info["seconds_taken"], "audio_duration_s": info["duration_s"]}
    if audio_url:
        meta["audio_url"] = audio_url
    if youtube_id:
        meta.update(youtube_id=youtube_id, url=youtube.video_url(youtube_id))
    t = Transcript(source="whisper", language=info["language"], segments=segs, meta=meta)
    _cache_put("whisper", key, t)
    say(f"Transcribed audio locally ({t.word_count():,} words)")
    return t


# ---------------------------------------------------------------------------


def find_transcript(q: EpisodeQuery, progress: Progress | None = None) -> Transcript:
    """Return the best available transcript or raise TranscriptNotFound with a readable reason."""
    say: Progress = progress or (lambda _m: None)
    if not (q.title or q.youtube_id):
        raise TranscriptNotFound("No transcript found: the episode has no title to search for")

    hit = _lookup_get(q)
    if hit:
        say(f"Using cached transcript ({hit.word_count():,} words)")
        return hit

    reasons: list[str] = []
    audio_url = q.audio_url
    whisper_yt: str | None = None

    def done(t: Transcript, source: str, key: str) -> Transcript:
        _lookup_put(q, source, key)
        return t

    # 1. Known YouTube video
    if q.youtube_id:
        vid = youtube.parse_video_id(q.youtube_id) or q.youtube_id
        try:
            return done(_from_youtube(vid, say, {"matched_by": "youtube_id"}), "youtube", vid)
        except captions.CaptionsUnavailable as e:
            reasons.append(f"YouTube video {vid}: {e}")
            whisper_yt = vid

    # 2. RSS <podcast:transcript>
    if q.title and (q.rss_feed_url or q.show_name):
        feed = q.rss_feed_url
        try:
            if not feed:
                say("Looking up the podcast's RSS feed")
                feed = podcasts.find_feed_for_show(q.show_name or "")
                if not feed:
                    reasons.append("couldn't find the show's RSS feed in Apple Podcasts")
            if feed:
                say("Checking the RSS feed for a published transcript")
                item, score, note = podcasts.match_feed_episode(
                    feed, q.title, q.release_date, q.duration_s, q.rss_guid, q.show_name
                )
                if not item:
                    reasons.append(f"RSS feed: {note}")
                else:
                    audio_url = audio_url or item.get("audio_url")
                    if item.get("transcript_urls"):
                        try:
                            t = _from_rss_item(item, feed, score, q.duration_s, say)
                            return done(t, "rss", _hash(t.meta["transcript_url"]))
                        except TranscriptNotFound as e:
                            reasons.append(f"RSS transcript unusable ({e})")
                    else:
                        reasons.append("no RSS transcript for this episode")
        except (podcasts.PodcastError, netsafe.UnsafeURLError) as e:
            reasons.append(f"RSS lookup failed ({e})")

    # 3. YouTube search (only when we weren't handed a specific video)
    if not q.youtube_id and q.title:
        t, failed = _search_youtube(q, say, reasons)
        if t:
            return done(t, "youtube", t.meta["youtube_id"])
        if failed and not whisper_yt:
            whisper_yt = failed[0]["id"]

    # 4. Local whisper
    if audio_url or whisper_yt:
        if whisper.available():
            try:
                t = _from_whisper(audio_url, None if audio_url else whisper_yt, say)
                return done(t, "whisper", _hash(audio_url or f"yt:{whisper_yt}", whisper.model_name()))
            except whisper.WhisperUnavailable as e:
                reasons.append(f"local transcription failed ({e})")
            except Exception as e:  # model download, ffmpeg crash, ...: never mask the other reasons
                log.exception("whisper failed")
                reasons.append(f"local transcription failed ({type(e).__name__}: {e})")
        else:
            reasons.append("local transcription (whisper) is not available")
    else:
        reasons.append("no public audio file to transcribe locally")

    raise TranscriptNotFound("No transcript found: " + "; ".join(reasons))
