"""The long-running work behind the API, run as jobs.

Quiz job: transcript (cached per episode) → one structured AI call → persist
subject, topics, guide, questions, quiz items and FSRS cards in one transaction.
Sync job: Spotify listening history → episodes.
"""

from __future__ import annotations

import json
import math
import threading
import time

from . import jobs, srs
from .ai.provider import get_provider
from .ai.quizgen import GeneratedQuiz, generate_quiz, heard_segments, question_count
from .db import get_setting, now_iso, set_setting, tx
from .jobs import JobContext, UserError
from .library import find_or_create_subject, get_episode, load_transcript, save_transcript, subject_names
from .prefs import pref

# Below this, a half-heard episode has too little to quiz.
MIN_HEARD_S = 5 * 60

_SOURCE_MESSAGES = {
    "rss": "Found the publisher's transcript ({:,} words)",
    "youtube": "Found YouTube captions ({:,} words)",
    "whisper": "Transcribed the audio ({:,} words)",
}


# ── quiz generation ─────────────────────────────────────────────────────────

def start_quiz_job(episode_id: int, *, question_count: int | None = None, focus: str | None = None) -> dict:
    """Queue a quiz for the episode, or return the one already in progress."""
    with tx() as conn:
        get_episode(conn, episode_id)
        existing = jobs.active_job_for(conn, "quiz", episode_id)
    if existing:
        return existing
    job_id = jobs.create_job("quiz", episode_id=episode_id)
    jobs.submit(job_id, lambda ctx: make_quiz(ctx, episode_id, requested=question_count, focus=focus))
    return jobs.get_job(job_id)


def make_quiz(ctx: JobContext, episode_id: int, *, requested: int | None = None, focus: str | None = None) -> int:
    transcript = ensure_transcript(ctx, episode_id)
    words = transcript["word_count"]
    ctx.update(stage="transcript", progress=25,
               message=_SOURCE_MESSAGES.get(transcript["source"], "Found a transcript ({:,} words)").format(words))

    with tx() as conn:
        episode = dict(get_episode(conn, episode_id))
        subjects = subject_names(conn)
        avoid = [r["prompt"] for r in conn.execute("SELECT prompt FROM questions WHERE episode_id = ?", (episode_id,))]

    # Half-heard episode: quiz only what was heard (Spotify's resume point).
    segments, heard_until, duration = transcript["segments"], None, episode["duration_s"]
    if episode["listened"] == "in_progress" and episode["resume_s"]:
        heard_until = episode["resume_s"]
        segments = heard_segments(segments, heard_until)
        if heard_until < MIN_HEARD_S or not segments:
            raise UserError(f"You've only heard {heard_until // 60} min of this episode so far — "
                            "listen a bit further, then make the quiz.")
        words = sum(len(s["text"].split()) for s in segments)
        duration = heard_until
    n = question_count(duration, words, requested or pref("questions_per_quiz"))
    provider = get_provider()

    ctx.update(stage="reading", progress=30, message=f"Claude ({provider.model}) is reading {words:,} words…")
    with _Heartbeat(ctx, expected_s=90 + n * 8 + words / 400, n_questions=n):
        generated = generate_quiz(
            provider, episode=episode, segments=segments, transcript_source=transcript["source"],
            word_count=words, existing_subjects=subjects, n_questions=n, focus=focus, avoid_prompts=avoid,
            heard_until_s=heard_until,
        )

    ctx.update(stage="saving", progress=95, message="Saving your quiz…")
    quiz_id = persist_quiz(episode_id, generated, model=f"{provider.name}:{provider.model}", focus=focus)
    ctx.update(stage="done", quiz_id=quiz_id, message=f"{len(generated.questions)} questions ready")
    return quiz_id


def ensure_transcript(ctx: JobContext, episode_id: int) -> dict:
    """The stored transcript, or find one with the ingest layer and store it."""
    with tx() as conn:
        cached = load_transcript(conn, episode_id)
        row = get_episode(conn, episode_id)
    if cached:
        return cached

    from .library import episode_query
    from .transcripts import TranscriptNotFound, find_transcript

    ctx.update(stage="transcript", progress=5, message="Looking for a transcript…")
    try:
        transcript = find_transcript(episode_query(row), progress=lambda m: ctx.update(message=m))
    except TranscriptNotFound as e:
        raise UserError(str(e) or "Couldn't find a transcript for this episode.") from e
    if not transcript.segments:
        raise UserError("The transcript we found was empty.")
    with tx() as conn:
        return save_transcript(conn, episode_id, transcript)


def persist_quiz(episode_id: int, gen: GeneratedQuiz, *, model: str, focus: str | None) -> int:
    with tx() as conn:
        episode = get_episode(conn, episode_id)
        updates: dict = {}
        if episode["subject_id"] is None:
            updates["subject_id"] = find_or_create_subject(conn, gen.subject)
        if episode["guide"] is None:
            updates["guide"] = json.dumps(gen.guide)
        if episode["topics"] is None:
            updates["topics"] = json.dumps(gen.topics)
        if updates:
            cols = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(f"UPDATE episodes SET {cols}, updated_at = ? WHERE id = ?",
                         (*updates.values(), now_iso(), episode_id))

        has_quiz = conn.execute(
            "SELECT 1 FROM quizzes WHERE episode_id = ? AND kind != 'review'", (episode_id,)
        ).fetchone()
        now = now_iso()
        quiz_id = conn.execute(
            "INSERT INTO quizzes(episode_id, kind, status, model, focus, created_at) VALUES (?, ?, 'ready', ?, ?, ?)",
            (episode_id, "retake" if has_quiz else "episode", model, focus, now),
        ).lastrowid
        for position, q in enumerate(gen.questions):
            qid = conn.execute(
                "INSERT INTO questions(episode_id, origin_quiz_id, type, tier, concept, prompt, choices, answer_index, "
                "answer_text, key_points, explanation, quote, timestamp_s, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (episode_id, quiz_id, q["type"], q["tier"], q["concept"], q["prompt"],
                 json.dumps(q["choices"]) if q["choices"] is not None else None, q["answer_index"],
                 q["answer_text"], json.dumps(q["key_points"]), q["explanation"], q["quote"], q["timestamp_s"], now),
            ).lastrowid
            conn.execute("INSERT INTO quiz_items(quiz_id, question_id, position) VALUES (?, ?, ?)",
                         (quiz_id, qid, position))
            srs.create_card(conn, qid)
        return quiz_id


class _Heartbeat:
    """Moves the progress bar while the single, opaque AI call runs.

    Progress eases from 30 toward 90 on an exponential curve scaled to the
    expected duration, so it never stalls and never claims to be done.
    """

    def __init__(self, ctx: JobContext, *, expected_s: float, n_questions: int, every_s: float = 5):
        self.ctx, self.expected_s, self.n, self.every_s = ctx, expected_s, n_questions, every_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()

    def _run(self) -> None:
        started = time.monotonic()
        writing = False
        while not self._stop.wait(self.every_s):
            elapsed = time.monotonic() - started
            fields: dict = {"progress": 30 + 60 * (1 - math.exp(-elapsed / self.expected_s))}
            if not writing and elapsed > self.expected_s * 0.35:
                writing = True
                fields.update(stage="writing", message=f"Writing {self.n} questions and your study guide…")
            self.ctx.update(**fields)


# ── Spotify sync ────────────────────────────────────────────────────────────

def start_sync_job() -> dict:
    with tx() as conn:
        existing = jobs.active_job_for(conn, "sync")
    if existing:
        return existing
    job_id = jobs.create_job("sync", message="Checking Spotify…")
    jobs.submit(job_id, sync_spotify)
    return jobs.get_job(job_id)


def sync_spotify(ctx: JobContext) -> list[int]:
    """Pull listening history. Returns newly fully-played episode ids — empty on
    the very first sync, so connecting Spotify doesn't announce 50 old episodes —
    and queues them for the next daily reminder (scheduler.py)."""
    from .library import upsert_spotify_episodes
    from .spotify import listening_history

    ctx.update(stage="fetching", progress=10, message="Reading your Spotify listening history…")
    items = listening_history(limit=50)
    ctx.update(stage="saving", progress=70, message=f"Saving {len(items)} episodes…")
    with tx() as conn:
        first_sync = conn.execute("SELECT 1 FROM episodes WHERE source = 'spotify' LIMIT 1").fetchone() is None
        added, updated, newly_played = upsert_spotify_episodes(conn, items)
    ctx.update(stage="done", message=f"{added} new episode{'s' * (added != 1)}, {updated} updated")
    fresh = [] if first_sync else newly_played
    remember_fresh_episodes(fresh)
    return fresh


def remember_fresh_episodes(episode_ids: list[int]) -> None:
    """Queue newly finished episodes (newest first) for the daily reminder."""
    if not episode_ids:
        return
    queued = get_setting("fresh_episode_ids") or []
    set_setting("fresh_episode_ids", list(dict.fromkeys([*episode_ids, *queued]))[:20])


def spotify_connected() -> bool:
    """True once the OAuth callback succeeded; the profile is stored at that point."""
    return get_setting("spotify_user") is not None


def disconnect_spotify() -> None:
    """Forget tokens, profile and OAuth state — every `spotify*` setting, whichever
    key names the ingest layer uses for its tokens."""
    with tx() as conn:
        conn.execute("DELETE FROM settings WHERE key LIKE 'spotify%'")
