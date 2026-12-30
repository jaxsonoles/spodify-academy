"""Pure text helpers: caption cleaning, overlap dedupe, and transcript file parsers.

Everything here works on strings and `Segment`s only (no network), so it is
cheap to unit-test. Parsers accept the formats the Podcasting 2.0
`<podcast:transcript>` tag allows: WebVTT, SRT, the podcastindex JSON format,
HTML and plain text.
"""

from __future__ import annotations

import html
import json
import re

from .models import Segment

# Non-speech annotations that captioners insert: [Music], [Applause], (laughs), ♪ ... ♪
_ANNOTATION = re.compile(
    r"\[(?:[^\]]{0,40})\]"  # [Music] [Applause] [inaudible] [ __ ]
    r"|\((?:music|applause|laughter|laughs|laughing|inaudible|crosstalk|silence|sighs|chuckles?)\)"
    r"|♪+[^♪]{0,200}♪+|♪+",
    re.IGNORECASE,
)
_TAG = re.compile(r"</?[a-zA-Z][^>]*>")
_SPEAKER_ARROWS = re.compile(r"(^|\s)>>+\s*")
_WS = re.compile(r"\s+")


def sub_tags(pattern: re.Pattern, repl: str, text: str) -> str:
    """`pattern.sub` for patterns that end in ">", looking no further than the last one.

    Transcripts and feeds come from strangers. Without this, each unclosed "<a" rescans
    the rest of the text, and one 20 MB file of them freezes the server for days.
    """
    end = text.rfind(">") + 1
    return pattern.sub(repl, text[:end]) + text[end:]


def clean_caption_text(text: str) -> str:
    """Strip markup, non-speech annotations and HTML entities from one caption cue."""
    if not text:
        return ""
    text = sub_tags(_TAG, " ", text)
    # Entities may be double-encoded (&amp;#39;) in some caption tracks.
    for _ in range(2):
        text = html.unescape(text)
    text = _ANNOTATION.sub(" ", text)
    text = _SPEAKER_ARROWS.sub(" ", text)
    text = text.replace("​", "").replace("\xa0", " ")
    return _WS.sub(" ", text).strip()


def _norm_word(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower())


def dedupe_segments(
    segments: list[Segment], min_overlap: int = 2, window: int = 40, drop_overlap: bool = True
) -> list[Segment]:
    """Clean every segment and drop text repeated from the previous cue.

    Rolling auto-captions (YouTube VTT, some podcast hosts) repeat the tail of the
    previous cue at the start of the next one. We remove the longest prefix of each
    cue that equals a suffix of the text emitted so far (compared case- and
    punctuation-insensitively). A one-word overlap is ignored unless the whole cue
    is that word, so ordinary speech like "... going to / to the store" survives.
    Empty cues and exact repeats are dropped; output stays in time order.
    With drop_overlap=False it only cleans (for word-level JSON and whisper output,
    where repeated words are real speech).
    """
    out: list[Segment] = []
    tail: list[str] = []  # normalised recent words emitted
    for seg in sorted(segments, key=lambda s: s.start):
        text = clean_caption_text(seg.text)
        if not text:
            continue
        words = text.split()
        normed = [_norm_word(w) for w in words]
        best = 0
        for k in range(min(len(words), len(tail)), 0, -1):
            if tail[-k:] == normed[:k]:
                best = k
                break
        if drop_overlap and (best >= min_overlap or (best and best == len(words))):
            words = words[best:]
            normed = normed[best:]
        if not words:
            continue
        out.append(Segment(start=float(seg.start), text=" ".join(words)))
        tail = (tail + normed)[-window:]
    return out


# ---------------------------------------------------------------------------
# Timestamps


def parse_timestamp(ts: str) -> float:
    """'01:02:03.500', '02:03,5', '1:02:03' or '75.2' → seconds."""
    ts = ts.strip().replace(",", ".")
    if not ts:
        raise ValueError("empty timestamp")
    parts = ts.split(":")
    secs = 0.0
    for p in parts:
        secs = secs * 60 + float(p)
    return secs


def format_timestamp(seconds: float) -> str:
    """3750 → '1:02:30', 95 → '1:35'."""
    s = int(max(0, seconds))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


# ---------------------------------------------------------------------------
# File formats

_CUE_TIME = re.compile(
    r"(?P<start>(?:\d{1,3}:)?\d{1,2}:\d{2}(?:[.,]\d+)?)\s*-->\s*(?P<end>(?:\d{1,3}:)?\d{1,2}:\d{2}(?:[.,]\d+)?)"
)
_VTT_VOICE = re.compile(r"<v(?:\.[^\s<>]*)?\s+([^>]*)>")


def _parse_cues(raw: str) -> list[Segment]:
    """Shared VTT/SRT cue parser: a timing line followed by text lines until a blank line."""
    raw = raw.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    segments: list[Segment] = []
    for block in re.split(r"\n\s*\n", raw):
        lines = block.strip("\n").split("\n")
        for i, line in enumerate(lines):
            m = _CUE_TIME.search(line)
            if m:
                body = " ".join(lines[i + 1 :])
                body = sub_tags(_VTT_VOICE, "", body)  # drop <v Speaker> voice tags, keep the words
                text = clean_caption_text(body)
                if text:
                    segments.append(Segment(start=parse_timestamp(m.group("start")), text=text))
                break
    return segments


def parse_vtt(raw: str) -> list[Segment]:
    return dedupe_segments(_parse_cues(raw))


def parse_srt(raw: str) -> list[Segment]:
    return dedupe_segments(_parse_cues(raw))


def parse_json_transcript(raw: str | dict) -> list[Segment]:
    """Podcastindex JSON: {"version": "1.0.0", "segments": [{"startTime", "endTime", "body", "speaker"}]}."""
    data = json.loads(raw) if isinstance(raw, str) else raw
    items = data.get("segments") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise ValueError("JSON transcript has no 'segments' list")
    segs: list[Segment] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        body = it.get("body") or it.get("text") or ""
        start = it.get("startTime", it.get("start", 0)) or 0
        try:
            start = float(start) if not isinstance(start, str) else parse_timestamp(start)
        except ValueError:
            start = 0.0
        segs.append(Segment(start=start, text=str(body)))
    # Some hosts emit one word per segment; merge happens later in Transcript.timestamped().
    return dedupe_segments(segs, drop_overlap=False)  # words legitimately repeat


_BLOCK_TAGS = re.compile(r"</?(?:p|br|div|li|h\d|tr|section|article)[^>]*>", re.IGNORECASE)
# Like a browser, an unclosed block runs to the end of the page. That also means a match never
# fails after a long scan, so a page full of "<script>" takes linear time.
_SCRIPT = re.compile(
    r"<(script|style)\b[^>]*(?:>.*?(?:</\1\s*>?|\Z)|\Z)", re.IGNORECASE | re.DOTALL
)
# "00:12:34", "[12:34]", "(1:02:03)" at the start of a paragraph, common in HTML/text transcripts
_LEADING_TS = re.compile(r"^\s*[\[(]?((?:\d{1,2}:)?\d{1,2}:\d{2})[\])]?\s*[-\u2013\u2014:]?\s*")


def parse_text_transcript(raw: str, is_html: bool = False) -> list[Segment]:
    """Plain text or HTML. Uses leading paragraph timestamps when present, else start=0."""
    if is_html:
        raw = _SCRIPT.sub(" ", raw)
        raw = sub_tags(_BLOCK_TAGS, "\n", raw)
        raw = sub_tags(_TAG, " ", raw)
        raw = html.unescape(raw)
    segs: list[Segment] = []
    last = 0.0
    for para in raw.replace("\r", "").split("\n"):
        para = para.strip()
        if not para:
            continue
        m = _LEADING_TS.match(para)
        if m:
            try:
                last = parse_timestamp(m.group(1))
            except ValueError:
                pass
            para = para[m.end() :]
        text = clean_caption_text(para)
        if text:
            segs.append(Segment(start=last, text=text))
    return segs


def parse_transcript_file(raw: str, mime: str | None = None, url: str = "") -> list[Segment]:
    """Dispatch on MIME type (falling back to the URL extension and content sniffing)."""
    mime = (mime or "").lower()
    path = url.lower().split("?")[0]
    head = raw.lstrip("﻿ \n\r\t")[:200]
    if "vtt" in mime or path.endswith(".vtt") or head.startswith("WEBVTT"):
        return parse_vtt(raw)
    if "subrip" in mime or "srt" in mime or path.endswith(".srt"):
        return parse_srt(raw)
    if "json" in mime or path.endswith(".json") or head.startswith("{"):
        return parse_json_transcript(raw)
    if "html" in mime or path.endswith((".html", ".htm")) or head.lower().startswith(("<!doctype", "<html", "<p", "<div")):
        return parse_text_transcript(raw, is_html=True)
    if _CUE_TIME.search(raw[:2000]):  # unlabelled SRT
        return parse_srt(raw)
    return parse_text_transcript(raw)
