"""Turn a transcript into a validated quiz + study guide.

The provider guarantees the JSON *shape*; this module guarantees the content
is usable: malformed questions are dropped, MCQ choices are shuffled here (so
the correct answer's position is uniformly random no matter what the model
favours), and duplicates of earlier questions are removed.
"""

from __future__ import annotations

import bisect
import logging
import random
import re
from dataclasses import dataclass, field
from typing import Any

from .prompts import QUIZ_SCHEMA, SYSTEM_PROMPT, build_prompt
from .provider import AIProvider

log = logging.getLogger(__name__)

# Opus has a 1M-token context; ~600k chars (~150k tokens) leaves ample room
# for the prompt and the reply. Only longer transcripts get sampled.
MAX_TRANSCRIPT_CHARS = 600_000
TIERS = ("core", "detail", "deep")
_BANNED_CHOICES = re.compile(r"\b(all|none|both) of the (above|following)\b|^both [a-d] and [a-d]\b", re.I)
_LETTER_PREFIX = re.compile(r"^\s*(?:\(?[A-Da-d][\).:]|[A-Da-d]\s-)\s+")


class QuizGenError(Exception):
    """Generation produced nothing usable. The message is shown to the user."""


@dataclass
class GeneratedQuiz:
    subject: str
    topics: list[str]
    guide: dict[str, Any]
    questions: list[dict[str, Any]] = field(default_factory=list)


def question_count(duration_s: int | None, word_count: int, override: int | None = None) -> int:
    """clamp(round(minutes / 8) + 6, 10, 25), unless the user asked for a number."""
    if override:
        return max(3, min(int(override), 50))
    minutes = duration_s / 60 if duration_s else word_count / 150  # ~150 spoken words per minute
    return max(10, min(round(minutes / 8) + 6, 25))


def mix(total: int) -> dict[str, int]:
    """Target tier (35/35/30 core/detail/deep) and type (60/40 mcq/short) counts for `total` questions."""
    core, deep = round(total * 0.35), round(total * 0.30)
    mcq = round(total * 0.6)
    return {"total": total, "core": core, "detail": total - core - deep, "deep": deep, "mcq": mcq, "short": total - mcq}


def heard_segments(segments: list[dict], resume_s: int | None) -> list[dict]:
    """The part of the transcript the listener has heard: everything before `resume_s`."""
    if resume_s is None:
        return segments
    return [s for s in segments if float(s["start"]) < resume_s]


def format_transcript(
    segments: list[dict], every_s: int = 30, max_chars: int = MAX_TRANSCRIPT_CHARS
) -> tuple[str, bool]:
    """Timestamped lines ("[1:02:30] ...") about `every_s` apart.

    Returns (text, sampled). Over `max_chars`, keeps the same fraction of every
    ~10-minute window so the whole episode stays represented.
    """
    blocks: list[str] = []
    start: float | None = None
    buf: list[str] = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        if start is None:
            start = float(seg["start"])
        elif float(seg["start"]) - start >= every_s and buf:
            blocks.append(f"[{_hms(start)}] {' '.join(buf)}")
            start, buf = float(seg["start"]), []
        buf.append(text)
    if buf and start is not None:
        blocks.append(f"[{_hms(start)}] {' '.join(buf)}")

    total = sum(len(b) + 1 for b in blocks)
    if total <= max_chars:
        return "\n".join(blocks), False

    keep_ratio = max_chars / total
    window = max(1, 600 // every_s)
    parts: list[str] = []
    for i in range(0, len(blocks), window):
        group = blocks[i : i + window]
        keep = max(1, int(len(group) * keep_ratio))
        parts.append("\n".join(group[:keep]))
    return "\n[...]\n".join(parts), True


def _hms(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def generate_quiz(
    provider: AIProvider,
    *,
    episode: dict[str, Any],
    segments: list[dict],
    transcript_source: str,
    word_count: int,
    existing_subjects: list[str],
    n_questions: int,
    focus: str | None = None,
    avoid_prompts: list[str] | None = None,
    heard_until_s: int | None = None,
    timeout_s: int = 900,
) -> GeneratedQuiz:
    """`heard_until_s`: the listener stopped there; `segments` must already be cut to it."""
    transcript, sampled = format_transcript(segments)
    prompt = build_prompt(
        transcript=transcript,
        transcript_source=transcript_source,
        word_count=word_count,
        sampled=sampled,
        title=episode["title"],
        show_name=episode.get("show_name"),
        duration_s=episode.get("duration_s"),
        release_date=episode.get("release_date"),
        description=episode.get("description"),
        existing_subjects=existing_subjects,
        counts=mix(n_questions),
        focus=focus,
        avoid_prompts=avoid_prompts or [],
        heard_until_s=heard_until_s,
    )
    raw = provider.generate_json(SYSTEM_PROMPT, prompt, QUIZ_SCHEMA, timeout_s=timeout_s)
    return validate_output(raw, avoid_prompts=avoid_prompts or [], segments=segments)


def validate_output(
    raw: dict[str, Any], *, avoid_prompts: list[str] = (), rng: random.Random | None = None,
    segments: list[dict] | None = None,
) -> GeneratedQuiz:
    rng = rng or random.Random()
    if not isinstance(raw, dict):
        raise QuizGenError("The AI returned something that isn't a quiz.")

    seen = {k for p in avoid_prompts if (k := _norm(p))}
    questions = []
    for q in raw.get("questions") or []:
        clean = _clean_question(q, rng)
        if not clean:
            continue
        key = _norm(clean["prompt"])
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        questions.append(clean)
    if not questions:
        raise QuizGenError("The AI's quiz had no usable questions. Try generating again.")
    _warn_mcq_length_bias(questions)
    if segments:
        index = _WordIndex(segments)
        for q in questions:
            found = index.locate(q["quote"], q["timestamp_s"]) if q["quote"] else None
            if found is not None:
                q["timestamp_s"] = found

    subject = _text((raw.get("subject") or {}).get("name"))[:40] or "General Studies"
    topics = _unique_strings(raw.get("topics"), limit=6, max_len=40, drop_long=True)
    return GeneratedQuiz(subject=subject, topics=topics, guide=_clean_guide(raw.get("guide")), questions=questions)


def _clean_question(q: Any, rng: random.Random) -> dict[str, Any] | None:
    if not isinstance(q, dict):
        return None
    qtype, prompt = q.get("type"), _text(q.get("prompt"))
    if qtype not in ("mcq", "short") or not prompt:
        return None
    tier = q.get("tier") if q.get("tier") in TIERS else "core"
    out: dict[str, Any] = {
        "type": qtype,
        "tier": tier,
        "concept": _text(q.get("concept"))[:80],
        "prompt": prompt,
        "explanation": _text(q.get("explanation")),
        "quote": _text(q.get("quote")).strip("\"'“”‘’ ") or None,
        "timestamp_s": _timestamp(q.get("timestamp_s")),
        "choices": None,
        "answer_index": None,
        "key_points": [],
    }

    if qtype == "mcq":
        choices = [_LETTER_PREFIX.sub("", _text(c)) for c in (q.get("choices") or [])]
        index = q.get("answer_index")
        if (
            len(choices) != 4
            or not all(choices)
            or len({c.lower() for c in choices}) != 4
            or any(_BANNED_CHOICES.search(c) for c in choices)
            or not isinstance(index, int)
            or isinstance(index, bool)
            or not 0 <= index < 4
        ):
            return None
        correct = choices[index]
        rng.shuffle(choices)
        out["choices"] = choices
        out["answer_index"] = choices.index(correct)
        out["answer_text"] = correct
    else:
        answer = _text(q.get("answer_text"))
        if not answer:
            return None
        out["answer_text"] = answer
        out["key_points"] = _unique_strings(q.get("key_points"), limit=6, max_len=200)
    return out


def _warn_mcq_length_bias(questions: list[dict[str, Any]]) -> None:
    """Log a warning (without rejecting) when the correct option is strictly longest in >50% of MCQs."""
    mcqs = [q for q in questions if q["type"] == "mcq"]
    if not mcqs:
        return
    strictly_longest = sum(
        1
        for q in mcqs
        if len(q["choices"][q["answer_index"]])
        > max(len(c) for i, c in enumerate(q["choices"]) if i != q["answer_index"])
    )
    pct = 100.0 * strictly_longest / len(mcqs)
    if pct > 50.0:
        log.warning(
            "MCQ length bias: correct choice is strictly longest in %.0f%% (%d/%d) of MCQs",
            pct,
            strictly_longest,
            len(mcqs),
        )


def _clean_guide(guide: Any) -> dict[str, Any]:
    guide = guide if isinstance(guide, dict) else {}
    return {
        "summary": _text(guide.get("summary")),
        "key_ideas": _pairs(guide.get("key_ideas"), "title", "detail")[:10],
        "glossary": _pairs(guide.get("glossary"), "term", "definition")[:20],
        "takeaways": _unique_strings(guide.get("takeaways"), limit=10, max_len=400),
    }


def _pairs(items: Any, a: str, b: str) -> list[dict[str, str]]:
    """Keep only {a, b} objects where both fields are non-empty strings."""
    return [
        {a: _text(i.get(a)), b: _text(i.get(b))}
        for i in (items if isinstance(items, list) else [])
        if isinstance(i, dict) and _text(i.get(a)) and _text(i.get(b))
    ]


_EMPHASIS = re.compile(r"(\*\*|\*|__)(?=\S)(.+?)(?<=\S)\1")


def _text(value: Any) -> str:
    """Whitespace-normalised plain text; markdown emphasis (*x*, **x**, __x__) is unwrapped,
    since the player shows text as-is."""
    return _EMPHASIS.sub(r"\2", " ".join(value.split())) if isinstance(value, str) else ""


def _unique_strings(values: Any, *, limit: int, max_len: int, drop_long: bool = False) -> list[str]:
    out: list[str] = []
    for v in values if isinstance(values, list) else []:
        s = _text(v)
        if not s:
            continue
        if len(s) > max_len:
            if drop_long:
                continue
            s = s[:max_len]
        if s.lower() not in (o.lower() for o in out):
            out.append(s)
    return out[:limit]


def _timestamp(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        return None
    return int(value)


class _WordIndex:
    """Finds where a quote occurs in the transcript, to pin `timestamp_s` to the
    segment that actually contains it (the model only sees ~30 s markers)."""

    def __init__(self, segments: list[dict]):
        self.words: list[str] = []
        self.starts: list[float] = []
        for seg in segments:
            for w in _words(seg.get("text") or ""):
                self.words.append(w)
                self.starts.append(float(seg["start"]))
        self.text = " " + " ".join(self.words) + " "
        # character offset of each word in self.text → word index
        self.offsets: list[int] = []
        pos = 1
        for w in self.words:
            self.offsets.append(pos)
            pos += len(w) + 1

    def locate(self, quote: str, hint_s: int | None = None) -> int | None:
        """Start (s) of the segment where the quote begins, or None if it isn't in the
        transcript. A phrase said more than once resolves to the occurrence nearest `hint_s`."""
        q = _words(quote)
        if len(q) < 4:
            return None
        # Try the opening words first, then later windows (models sometimes tweak the start).
        size = min(6, len(q))
        for begin in range(0, len(q) - size + 1, 2):
            needle = " " + " ".join(q[begin:begin + size]) + " "
            hits, at = [], self.text.find(needle)
            while at != -1:
                i = bisect.bisect_left(self.offsets, at + 1) - begin  # word where the quote starts
                hits.append(int(self.starts[max(0, min(i, len(self.starts) - 1))]))
                at = self.text.find(needle, at + 1)
            if hits:
                return min(hits, key=lambda t: abs(t - hint_s)) if hint_s is not None else hits[0]
        return None


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold().replace("’", "'").replace("'", ""))


def _norm(prompt: str) -> str:
    return re.sub(r"[\W_]+", " ", prompt.casefold()).strip()
