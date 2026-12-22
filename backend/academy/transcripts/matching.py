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
_WORD_NUMS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5,
    "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10,
}
_SEASON_EP_RE = re.compile(
    r"\b(?:s(\d+)\s*e(\d+)|season\s+(\d+)\s*,?\s*ep(?:isode)?\.?\s*#?(\d+))\b",
    re.IGNORECASE,
)
_PART_RE = re.compile(
    r"\b(?:part|pt\.?)\s*(\d+|one|two|three|four|five|six|seven|eight|nine|ten|i|ii|iii|iv|v|vi|vii|viii|ix|x)\b",
    re.IGNORECASE,
)
_EP_EXPLICIT_RE = re.compile(
    r"(?:^|[\s(\[|:\-\u2013\u2014])(?:#\s*(\d+)|ep(?:isode)?\.?\s*#?(\d+)|no\.\s*(\d+))\b",
    re.IGNORECASE,
)
_EP_LEADING_RE = re.compile(r"^\s*(\d{1,5})\s*[.:\-\u2013\u2014|]\s+")
_NOISE = re.compile(
    r"\b(?:podcast|full episode|official|video|audio|hd|4k|\d{4} remaster(?:ed)?|with)\b",
    re.IGNORECASE,
)
_NON_WORD = re.compile(r"[^\w\s]")


def extract_numbers(title: str) -> tuple[int | None, int | None, tuple[int, int] | None]:
    """Extract (episode_num, part_num, season_ep) from a title."""
    t = title or ""
    season_ep: tuple[int, int] | None = None
    rest = t
    m = _SEASON_EP_RE.search(t)
    if m:
        s = m.group(1) or m.group(3)
        e = m.group(2) or m.group(4)
        season_ep = (int(s), int(e))
        rest = t[: m.start()] + " " + t[m.end() :]

    part: int | None = None
    pm = _PART_RE.search(rest)
    if pm:
        tok = pm.group(1).lower()
        part = int(tok) if tok.isdigit() else _WORD_NUMS.get(tok)

    episode: int | None = None
    em = _EP_EXPLICIT_RE.search(rest)
    if em:
        episode = int(em.group(1) or em.group(2) or em.group(3))
    else:
        lm = _EP_LEADING_RE.match(rest)
        if lm:
            episode = int(lm.group(1))
    return episode, part, season_ep


def numbers_conflict(a: str, b: str) -> str | None:
    """Reject reason when both titles carry an episode/part/season number and they differ."""
    ep_a, part_a, se_a = extract_numbers(a)
    ep_b, part_b, se_b = extract_numbers(b)
    if se_a is not None and se_b is not None and se_a != se_b:
        return f"season/episode differs (S{se_a[0]}E{se_a[1]} vs S{se_b[0]}E{se_b[1]})"
    if ep_a is not None and ep_b is not None and ep_a != ep_b:
        return f"episode number differs ({ep_a} vs {ep_b})"
    if part_a is not None and part_b is not None and part_a != part_b:
        return f"part number differs ({part_a} vs {part_b})"
    return None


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
    t = re.sub(r"^\s*(?:#|ep(?:isode)?\.?\s*)?\d+\s*[.:\-\u2013\u2014|]\s*", "", title or "", flags=re.IGNORECASE)
    t = re.sub(r"\s*[(\[][^)\]]*[)\]]\s*$", "", t)
    return t.strip() or title


def _rank_key(
    score: float,
    release_date: str | None,
    cand_date: str | None,
    expected_s: int | float | None,
    actual_s: int | float | None,
) -> tuple[float, int, int, float]:
    """Higher tuple wins: uncapped score, then date proximity, then duration proximity."""
    days = days_apart(release_date, cand_date)
    dur_diff = abs(expected_s - actual_s) if expected_s and actual_s else None
    return (
        score,
        1 if days is not None else 0,
        -(days if days is not None else 0),
        -(float(dur_diff) if dur_diff is not None else float("inf")),
    )


def rss_rank_key(
    score: float,
    release_date: str | None,
    duration_s: int | None,
    item: dict,
) -> tuple[float, int, int, float]:
    return _rank_key(score, release_date, item.get("release_date"), duration_s, item.get("duration_s"))


def youtube_rank_key(
    score: float,
    release_date: str | None,
    duration_s: int | None,
    video: dict,
) -> tuple[float, int, int, float]:
    return _rank_key(score, release_date, video.get("upload_date"), duration_s, video.get("duration_s"))


def score_youtube_candidate(
    title: str,
    show_name: str | None,
    duration_s: int | None,
    video: dict,
) -> tuple[float, str | None]:
    """Return (score, reject_reason). reject_reason is None when acceptable."""
    vid_title = video.get("title") or ""
    ts = title_score(title, vid_title, show_name)
    # Channel name agreeing with the show is a useful tie-breaker, never a substitute:
    # the boosted score only ranks candidates, the threshold below checks the title alone.
    score = ts + (5.0 if channel_matches(show_name, video.get("channel")) else 0.0)
    conflict = numbers_conflict(title, vid_title)
    if conflict:
        return score, conflict
    vid_dur = video.get("duration_s")
    ok = duration_ok(duration_s, vid_dur)
    if ok is False:
        return score, f"duration differs by {round(100 * (duration_delta(duration_s, vid_dur) or 0))}%"
    if vid_dur and vid_dur < 300:
        return score, "too short (clip or trailer)"
    need = YT_MIN_SCORE if ok else YT_MIN_SCORE_NO_DURATION
    if ts < need:
        return score, f"title similarity {ts:.0f} < {need}"
    return score, None


def score_rss_item(
    title: str,
    release_date: str | None,
    duration_s: int | None,
    item: dict,
    show_name: str | None = None,
) -> tuple[float, str | None]:
    item_title = item.get("title") or ""
    ts = title_score(title, item_title, show_name)
    days = days_apart(release_date, item.get("release_date"))
    dur_ok = duration_ok(duration_s, item.get("duration_s"))
    score = ts
    if days is not None and days <= 2:
        score += 5
    if dur_ok:
        score += 3
    conflict = numbers_conflict(title, item_title)
    if conflict:
        return score, conflict
    if dur_ok is False:
        return score, f"duration differs by {round(100 * (duration_delta(duration_s, item.get('duration_s')) or 0))}%"
    if ts >= RSS_MIN_SCORE:
        return score, None
    if ts >= RSS_MIN_SCORE_WITH_DATE and days is not None and days <= 2:
        return score, None
    return score, f"title similarity {ts:.0f}"
