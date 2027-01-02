"""Podcast directory + RSS: iTunes Search (no key), feed parsing, episode matching.

Feeds are parsed with ElementTree rather than feedparser because we need every
`<podcast:transcript>` tag with its attributes (feedparser keeps only one).
"""

from __future__ import annotations

import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from collections import OrderedDict
from email.utils import parsedate_to_datetime
import httpx
from rapidfuzz import fuzz

from . import netsafe
from .transcripts.matching import normalize_title, rss_rank_key, score_rss_item
from .transcripts.parse import sub_tags

log = logging.getLogger(__name__)

ITUNES_SEARCH = "https://itunes.apple.com/search"
USER_AGENT = "SpodifyAcademy/0.1 (personal podcast study app; +https://github.com/)"
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
MAX_TITLE_CHARS = 500  # titles go through fuzzy matching, which is slow on a huge one
MAX_FEED_BYTES = 60_000_000  # some feeds (Tim Ferriss) are ~30 MB
FEED_CACHE_TTL_S = 600
FEED_CACHE_MAX = 8  # parsed feeds can be tens of MB; keep only the most recently used few

NS = {
    "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd",
    "podcast": "https://podcastindex.org/namespace/1.0",
    "content": "http://purl.org/rss/1.0/modules/content/",
    "media": "http://search.yahoo.com/mrss/",
}
# Some feeds use the legacy namespace URI for the podcast namespace.
_PODCAST_NS_ALIASES = ("https://podcastindex.org/namespace/1.0", "https://github.com/Podcastindex-org/podcast-namespace/blob/main/docs/1.0.md")

_feed_cache: OrderedDict[str, tuple[float, list[dict], dict]] = OrderedDict()  # LRU, oldest first
_cache_lock = threading.Lock()
# Tests swap this for httpx.MockTransport.
_transport: httpx.BaseTransport | None = None


class PodcastError(Exception):
    """Directory or feed failure. Message is user-readable."""


def _get(url: str, params: dict | None = None, max_bytes: int | None = None) -> httpx.Response:
    """GET with one retry on network errors / 5xx / 429, validating URL and every redirect hop."""
    last: Exception | None = None
    for attempt in range(2):
        try:
            with netsafe.safe_stream(
                url,
                params=params,
                timeout=TIMEOUT,
                headers={"User-Agent": USER_AGENT},
                transport=_transport,
            ) as s:
                if max_bytes is None:
                    content = s.read()
                else:
                    buf = bytearray()
                    for chunk in s.iter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise PodcastError(f"File is larger than {max_bytes // 1_000_000} MB: {url}")
                    content = bytes(buf)
                # Body is already decoded; drop encoding headers so httpx doesn't decode it again.
                hdrs = [(k, v) for k, v in s.headers.items() if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
                r = httpx.Response(s.status_code, headers=hdrs, content=content, request=s.request)
            if r.status_code == 429 or r.status_code >= 500:
                last = PodcastError(f"HTTP {r.status_code} from {httpx.URL(url).host}")
                if attempt == 0:
                    time.sleep(netsafe.parse_retry_after(r.headers.get("retry-after"), default=2.0, max_s=10.0))
                    continue
                raise last
            if r.status_code >= 400:
                raise PodcastError(f"HTTP {r.status_code} fetching {url}")
            return r
        except (PodcastError, netsafe.UnsafeURLError):
            raise
        except httpx.HTTPError as e:
            last = e
            if attempt == 0:
                time.sleep(1.5)
    raise PodcastError(f"Could not reach {httpx.URL(url).host}: {last}") from last


# ---------------------------------------------------------------------------
# iTunes directory


def search_podcasts(term: str, limit: int = 10) -> list[dict]:
    """itunes_id, title, publisher, image_url, feed_url. Shows without a public feed are skipped."""
    term = (term or "").strip()
    if not term:
        return []
    r = _get(ITUNES_SEARCH, params={"term": term, "media": "podcast", "entity": "podcast", "limit": min(limit + 5, 50)})
    try:
        results = r.json().get("results", [])
    except ValueError as e:
        raise PodcastError("Apple Podcasts search returned an unreadable response") from e
    out = []
    for it in results:
        if not it.get("feedUrl"):
            continue
        out.append(
            {
                "itunes_id": it.get("collectionId"),
                "title": it.get("collectionName") or it.get("trackName") or "",
                "publisher": it.get("artistName") or "",
                "image_url": it.get("artworkUrl600") or it.get("artworkUrl100"),
                "feed_url": it["feedUrl"],
            }
        )
        if len(out) >= limit:
            break
    return out


def find_feed_for_show(show_name: str, publisher: str | None = None) -> str | None:
    """Best iTunes match for a show name (and publisher, when known) → feed URL, or None."""
    if not show_name:
        return None
    results = search_podcasts(show_name, limit=10)
    want = normalize_title(show_name)
    best, best_score = None, 0.0
    for r in results:
        score = fuzz.token_sort_ratio(want, normalize_title(r["title"]))
        if publisher and r["publisher"]:
            pscore = fuzz.token_set_ratio(publisher.lower(), r["publisher"].lower())
            score += 8 if pscore >= 80 else (-5 if pscore < 40 else 0)
        if score > best_score:
            best, best_score = r, score
    if best and best_score >= 85:
        return best["feed_url"]
    return None


# ---------------------------------------------------------------------------
# RSS


def parse_duration(raw: str | None) -> int | None:
    """itunes:duration: '5025', '1:23:45', '83:45', '1:23:45.5' → seconds."""
    if not raw:
        return None
    raw = raw.strip()
    try:
        if ":" in raw:
            secs = 0.0
            for p in raw.split(":"):
                secs = secs * 60 + float(p or 0)
            return int(secs) or None
        return int(float(raw)) or None
    except ValueError:
        return None


def _parse_date(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw.strip()).date().isoformat()
    except (TypeError, ValueError, IndexError):
        m = re.search(r"\d{4}-\d{2}-\d{2}", raw)
        return m.group(0) if m else None


def _text(el: ET.Element | None) -> str | None:
    if el is None or el.text is None:
        return None
    return el.text.strip() or None


def _strip_html(s: str | None) -> str | None:
    if not s:
        return s
    import html as _html

    return re.sub(r"\s+", " ", _html.unescape(sub_tags(re.compile(r"<[^>]+>"), " ", s))).strip()


def _findall_podcast(item: ET.Element, tag: str) -> list[ET.Element]:
    out: list[ET.Element] = []
    for ns in _PODCAST_NS_ALIASES:
        out.extend(item.findall(f"{{{ns}}}{tag}"))
    return out


def parse_feed(xml_bytes: bytes) -> tuple[dict, list[dict]]:
    """(channel info, items) from raw RSS bytes. Items in feed order (usually newest first)."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as e:
        raise PodcastError(f"Feed is not valid XML ({e})") from e
    channel = root.find("channel")
    if channel is None:
        raise PodcastError("Feed has no <channel> (not an RSS podcast feed)")
    ch_image = channel.find("itunes:image", NS)
    ch_img = ch_image.get("href") if ch_image is not None else _text(channel.find("image/url"))
    ch_lang = _text(channel.find("language"))
    info = {
        "title": (_text(channel.find("title")) or "")[:MAX_TITLE_CHARS],
        "publisher": _text(channel.find("itunes:author", NS)) or "",
        "image_url": ch_img,
        "language": ch_lang,
    }
    items: list[dict] = []
    for it in channel.findall("item"):
        enc = it.find("enclosure")
        img = it.find("itunes:image", NS)
        transcripts = [
            {
                "url": t.get("url"),
                "type": (t.get("type") or "").lower(),
                "language": t.get("language") or ch_lang,
                "rel": t.get("rel"),
            }
            for t in _findall_podcast(it, "transcript")
            if t.get("url")
        ]
        guid = _text(it.find("guid")) or (enc.get("url") if enc is not None else None) or _text(it.find("title"))
        desc = _text(it.find("description")) or _text(it.find("itunes:summary", NS)) or _text(it.find("content:encoded", NS))
        items.append(
            {
                "guid": guid,
                "title": (_text(it.find("title")) or "")[:MAX_TITLE_CHARS],
                "description": _strip_html(desc),
                "release_date": _parse_date(_text(it.find("pubDate"))),
                "duration_s": parse_duration(_text(it.find("itunes:duration", NS))),
                "audio_url": enc.get("url") if enc is not None else None,
                "image_url": (img.get("href") if img is not None else None) or ch_img,
                "transcript_urls": transcripts,
            }
        )
    return info, items


def _load_feed(feed_url: str) -> tuple[dict, list[dict]]:
    now = time.time()
    with _cache_lock:
        hit = _feed_cache.get(feed_url)
        if hit and now - hit[0] < FEED_CACHE_TTL_S:
            _feed_cache.move_to_end(feed_url)
            return hit[2], hit[1]
    r = _get(feed_url, max_bytes=MAX_FEED_BYTES)
    info, items = parse_feed(r.content)
    with _cache_lock:
        _feed_cache[feed_url] = (now, items, info)
        _feed_cache.move_to_end(feed_url)
        for url in [u for u, (at, _, _) in _feed_cache.items() if now - at >= FEED_CACHE_TTL_S]:
            del _feed_cache[url]
        while len(_feed_cache) > FEED_CACHE_MAX:
            _feed_cache.popitem(last=False)
    return info, items


def feed_info(feed_url: str) -> dict:
    """Channel-level info: title, publisher, image_url, language."""
    return _load_feed(feed_url)[0]


def feed_episodes(feed_url: str, limit: int = 50) -> list[dict]:
    """guid, title, description, release_date, duration_s, audio_url, image_url, transcript_urls.

    transcript_urls is a list of {url, type, language, rel} from `<podcast:transcript>` tags.
    """
    items = _load_feed(feed_url)[1]
    return [dict(i) for i in items[: limit if limit and limit > 0 else None]]


def match_feed_episode(
    feed_url: str,
    title: str,
    release_date: str | None = None,
    duration_s: int | None = None,
    guid: str | None = None,
    show_name: str | None = None,
) -> tuple[dict | None, float, str]:
    """Find the item in a feed that is this episode → (item, score, note).

    An exact guid match wins outright. Otherwise the best fuzzy title match is
    accepted only above the thresholds in transcripts.matching.
    """
    items = _load_feed(feed_url)[1]
    if guid:
        for it in items:
            if it["guid"] == guid:
                return dict(it), 100.0, "guid"
    best: dict | None = None
    best_key: tuple | None = None
    best_score, best_reason = 0.0, "feed has no episodes"
    for it in items:
        score, reason = score_rss_item(title, release_date, duration_s, it, show_name)
        if reason is None:
            key = rss_rank_key(score, release_date, duration_s, it)
            if best_key is None or key > best_key:
                best, best_key, best_score, best_reason = it, key, score, "title"
        elif best is None and score > best_score:
            best_score, best_reason = score, reason or ""
    if best is None:
        return None, best_score, f"no episode in the feed matches the title (best {best_reason})"
    return dict(best), best_score, best_reason


def fetch_text(url: str, max_bytes: int = 20_000_000) -> tuple[str, str]:
    """Download a transcript file → (text, content-type)."""
    r = _get(url, max_bytes=max_bytes)
    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
    try:
        text = r.content.decode(r.encoding or "utf-8")
    except (LookupError, UnicodeDecodeError):
        text = r.content.decode("utf-8", errors="replace")
    return text, ctype

