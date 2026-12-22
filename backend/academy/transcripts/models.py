"""Data types shared by the transcript finders. Re-exported from `academy.transcripts`."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Segment:
    start: float  # seconds
    text: str


@dataclass
class Transcript:
    source: str  # "rss" | "youtube" | "whisper"
    language: str | None
    segments: list[Segment]
    meta: dict = field(default_factory=dict)  # youtube_id, url, match_score, ...

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments if s.text)

    def timestamped(self, every_s: int = 30) -> str:
        """Merge segments into roughly `every_s`-second lines: "[1:02:30] text"."""
        from .parse import format_timestamp

        lines: list[str] = []
        cur_start: float | None = None
        buf: list[str] = []
        for seg in self.segments:
            if not seg.text:
                continue
            if cur_start is None:
                cur_start = seg.start
            elif seg.start - cur_start >= every_s and buf:
                lines.append(f"[{format_timestamp(cur_start)}] {' '.join(buf)}")
                cur_start, buf = seg.start, []
            buf.append(seg.text)
        if buf and cur_start is not None:
            lines.append(f"[{format_timestamp(cur_start)}] {' '.join(buf)}")
        return "\n".join(lines)

    def word_count(self) -> int:
        return sum(len(s.text.split()) for s in self.segments)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "language": self.language,
            "meta": self.meta,
            "segments": [{"start": round(s.start, 2), "text": s.text} for s in self.segments],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Transcript":
        return cls(
            source=d["source"],
            language=d.get("language"),
            meta=dict(d.get("meta") or {}),
            segments=[Segment(start=float(s["start"]), text=s["text"]) for s in d.get("segments", [])],
        )


@dataclass
class EpisodeQuery:
    title: str
    show_name: str | None = None
    duration_s: int | None = None
    release_date: str | None = None  # YYYY-MM-DD
    description: str | None = None
    youtube_id: str | None = None  # known YouTube video → use it directly
    rss_feed_url: str | None = None
    rss_guid: str | None = None
    audio_url: str | None = None
    spotify_id: str | None = None  # keeps same-titled episodes of one show apart in the lookup cache

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TranscriptNotFound(Exception):
    """No usable transcript. The message is shown to the user as-is."""
