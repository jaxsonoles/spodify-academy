"""Fuzzy matching of a listened-to episode against RSS items and YouTube videos.

A wrong transcript is worse than none (the quiz would be about a different
conversation), so these scores are deliberately conservative: callers reject
anything under the thresholds below.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from rapidfuzz import fuzz

# Accept thresholds (0–100).
YT_MIN_SCORE = 75  # title score needed for a YouTube match when durations agree
YT_MIN_SCORE_NO_DURATION = 88  # ...when either duration is unknown
RSS_MIN_SCORE = 85  # title alone
RSS_MIN_SCORE_WITH_DATE = 70  # title + release date within 2 days
DURATION_TOLERANCE = 0.15  # relative
DURATION_SLACK_S = 240  # absolute floor: ad reads / intros differ between platforms

_EP_MARKERS = re.compile(
    r"(?:^|\s)(?:#\s?\d+|ep(?:isode)?\.?\s*#?\d+|no\.\s*\d+|part\s+\d+\s+of\s+\d+|s\d+\s*e\d+)\b",
    re.IGNORECASE,
)
_NOISE = re.compile(
    r"\b(?:podcast|full episode|official|video|audio|hd|4k|\d{4} remaster(?:ed)?|with)\b",
    re.IGNORECASE,
)
_NON_WORD = re.compile(r"[^\w\s]")


def normalize_title(title: str, show_name: str | None = None) -> str:
    """Lowercase, strip accents, episode numbers, the show's name, separators and filler words."""
    t = unicodedata.normalize("NFKD", title or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    t = t.replace("&", " and ")
    if show_name:
        s = unicodedata.normalize("NFKD", show_name).lower().replace("&", " and ")
        s = re.sub(r"^the\s+", "", s).strip()
        if s and len(s) >= 4:
            t = re.sub(re.escape(s), " ", t)
    t = _EP_MARKERS.sub(" ", t)
    t = _NON_WORD.sub(" ", t)
    t = _NOISE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def title_score(a: str, b: str, show_name: str | None = None) -> float:
    """0–100 similarity of two episode titles.

    Blends token_set (tolerates "Guest: Topic | Show Name #123" decoration on one
    side) with token_sort (penalises a short title that is merely a subset of a
    longer one). Very short titles must match almost exactly.
    """
    na, nb = normalize_title(a, show_name), normalize_title(b, show_name)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 100.0
    tset = fuzz.token_set_ratio(na, nb)
    tsort = fuzz.token_sort_ratio(na, nb)
    shorter = min(len(na.split()), len(nb.split()))
    if shorter < 3:
        return float(min(tset, tsort))
    return round((2 * tset + tsort) / 3, 1)


def duration_ok(expected_s: int | float | None, actual_s: int | float | None) -> bool | None:
    """True/False when both known, None when either is missing."""
    if not expected_s or not actual_s:
        return None
    tol = max(DURATION_TOLERANCE * expected_s, DURATION_SLACK_S)
    return abs(expected_s - actual_s) <= tol


def duration_delta(expected_s: int | float | None, actual_s: int | float | None) -> float | None:
    if not expected_s or not actual_s:
        return None
    return round(abs(expected_s - actual_s) / expected_s, 3)


def _parse_date(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def days_apart(a: str | None, b: str | None) -> int | None:
    da, db = _parse_date(a), _parse_date(b)
    if not da or not db:
        return None
    return abs((da - db).days)


DATE_VERIFY_MIN_SCORE = 50  # weaker titles may still match if channel, duration and upload date all agree
DATE_VERIFY_MAX_DAYS = 2


def channel_matches(show_name: str | None, channel: str | None) -> bool:
    if not show_name or not channel:
        return False
    return fuzz.token_set_ratio(normalize_title(show_name), normalize_title(channel)) >= 85


def search_title(title: str) -> str:
    """Title stripped of a leading episode number and trailing "(Part 1)"-style notes, for a second search."""
    t = re.sub(r"^\s*(?:#|ep(?:isode)?\.?\s*)?\d+\s*[.:\-–—|]\s*", "", title or "", flags=re.IGNORECASE)
    t = re.sub(r"\s*[(\[][^)\]]*[)\]]\s*$", "", t)
    return t.strip() or title


def score_youtube_candidate(
    title: str,
    show_name: str | None,
    duration_s: int | None,
    video: dict,
) -> tuple[float, str | None]:
    """Return (score, reject_reason). reject_reason is None when acceptable."""
    ts = title_score(title, video.get("title") or "", show_name)
    # Channel name agreeing with the show is a useful tie-breaker, never a substitute.
    if channel_matches(show_name, video.get("channel")):
        ts = min(100.0, ts + 5)
    vid_dur = video.get("duration_s")
    ok = duration_ok(duration_s, vid_dur)
    if ok is False:
        return ts, f"duration differs by {round(100 * (duration_delta(duration_s, vid_dur) or 0))}%"
    if vid_dur and vid_dur < 300:
        return ts, "too short (clip or trailer)"
    need = YT_MIN_SCORE if ok else YT_MIN_SCORE_NO_DURATION
    if ts < need:
        return ts, f"title similarity {ts:.0f} < {need}"
    return ts, None


def score_rss_item(
    title: str,
    release_date: str | None,
    duration_s: int | None,
    item: dict,
    show_name: str | None = None,
) -> tuple[float, str | None]:
    ts = title_score(title, item.get("title") or "", show_name)
    days = days_apart(release_date, item.get("release_date"))
    dur_ok = duration_ok(duration_s, item.get("duration_s"))
    score = ts
    if days is not None and days <= 2:
        score = min(100.0, score + 5)
    if dur_ok:
        score = min(100.0, score + 3)
    if ts >= RSS_MIN_SCORE:
        return score, None
    if ts >= RSS_MIN_SCORE_WITH_DATE and days is not None and days <= 2 and dur_ok is not False:
        return score, None
    return score, f"title similarity {ts:.0f}"
