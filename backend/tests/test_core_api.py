"""End-to-end API flow with the ingest layer and the AI replaced by fakes."""

import sys
import time
import types
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient

from academy import pipeline, scheduler
from academy.db import set_setting, tx

VIDEO_ID = "dQw4w9WgXcQ"


@dataclass
class FakeSegment:
    start: float
    text: str


@dataclass
class FakeTranscript:
    source: str
    language: str | None
    segments: list
    meta: dict = field(default_factory=dict)

    def word_count(self) -> int:
        return sum(len(s.text.split()) for s in self.segments)


class FakeTranscriptNotFound(Exception):
    pass


class FakeProvider:
    name, model = "fake", "fake-opus"

    def __init__(self):
        self.calls = []

    def generate_json(self, system, prompt, schema, *, timeout_s=900):
        n = len(self.calls)
        self.calls.append(prompt)

        def mcq(i, correct):
            return {"type": "mcq", "tier": ["core", "detail", "deep"][i % 3], "concept": f"c{i}",
                    "prompt": f"Round {n} question {i}?",
                    "choices": [correct, f"wrong{i}a", f"wrong{i}b", f"wrong{i}c"],
                    "answer_index": 0, "answer_text": correct, "key_points": [], "explanation": f"Because {i}.",
                    "quote": f"quote {i}", "timestamp_s": 30 * i}

        return {
            "subject": {"name": "Neuroscience"},
            "topics": ["sleep pressure", "caffeine"],
            "guide": {"summary": "About sleep.", "key_ideas": [{"title": "Adenosine", "detail": "Builds up."}],
                      "glossary": [], "takeaways": ["Sleep 8 hours."]},
            "questions": [mcq(0, "right0"), mcq(1, "right1"), mcq(2, "right2"),
                          {"type": "short", "tier": "deep", "concept": "why", "prompt": f"Round {n}: why caffeine?",
                           "choices": [], "answer_index": -1, "answer_text": "It blocks adenosine receptors.",
                           "key_points": ["blocks receptors"], "explanation": "E.", "quote": "q", "timestamp_s": 90}],
        }


@pytest.fixture
def app_env(fresh_db, monkeypatch):
    """TestClient plus fakes for youtube, transcripts, podcasts and the AI provider."""
    provider = FakeProvider()
    monkeypatch.setattr(pipeline, "get_provider", lambda: provider)

    transcripts = types.ModuleType("academy.transcripts")
    transcripts.EpisodeQuery = lambda **kw: types.SimpleNamespace(**kw)
    transcripts.TranscriptNotFound = FakeTranscriptNotFound
    transcripts.queries = []

    def find_transcript(q, progress=None):
        transcripts.queries.append(q)
        if q.title == "No transcript":
            raise FakeTranscriptNotFound("No captions or feed transcript for this episode.")
        progress and progress("Checking YouTube captions…")
        return FakeTranscript("youtube", "en", [FakeSegment(i * 15.0, f"sentence number {i} about sleep")
                                                for i in range(40)], {"youtube_id": VIDEO_ID})

    transcripts.find_transcript = find_transcript
    monkeypatch.setitem(sys.modules, "academy.transcripts", transcripts)

    youtube = types.ModuleType("academy.youtube")
    youtube.parse_video_id = lambda url: VIDEO_ID if VIDEO_ID in url else ("x" * 11 if "notranscript" in url else None)
    youtube.video_metadata = lambda vid: {
        "title": "Why We Sleep" if vid == VIDEO_ID else "No transcript", "channel": "Sleep Show",
        "duration_s": 3600, "upload_date": "20240105", "thumbnail": "https://img/x.jpg", "description": "notes",
        "url": f"https://www.youtube.com/watch?v={vid}"}
    monkeypatch.setitem(sys.modules, "academy.youtube", youtube)

    podcasts = types.ModuleType("academy.podcasts")
    podcasts.search_podcasts = lambda term, limit=10: [
        {"itunes_id": 1, "title": "Huberman Lab", "publisher": "Scicomm", "image_url": "i", "feed_url": "https://f"}]
    podcasts.feed_episodes = lambda url, limit=50: [
        {"guid": "g1", "title": "Ep One", "description": "d", "release_date": "2024-02-03", "duration_s": 600,
         "audio_url": "https://a.mp3", "image_url": None, "transcript_urls": [{"url": "t"}]}]
    podcasts.feed_info = lambda url: {"title": "Huberman Lab", "publisher": "Scicomm", "image_url": "show.jpg"}
    monkeypatch.setitem(sys.modules, "academy.podcasts", podcasts)

    from academy.main import app

    with TestClient(app) as client:
        yield types.SimpleNamespace(client=client, provider=provider, transcripts=transcripts)


def wait_job(client, job_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish: {job}")


def answer_key(question_id):
    with tx() as conn:
        return conn.execute("SELECT answer_index FROM questions WHERE id = ?", (question_id,)).fetchone()[0]


def test_full_learning_flow(app_env):
    c = app_env.client

    # Import a YouTube video → quiz job runs → quiz ready.
    r = c.post("/api/import/youtube", json={"url": f"https://youtu.be/{VIDEO_ID}"})
    assert r.status_code == 200, r.text
    episode, job = r.json()["episode"], r.json()["job"]
    assert episode["source"] == "youtube" and episode["release_date"] == "2024-01-05"
    assert job["kind"] == "quiz"
    job = wait_job(c, job["id"])
    assert job["status"] == "done", job
    assert job["progress"] == 100 and job["message"] == "4 questions ready" and job["quiz_id"]
    assert app_env.transcripts.queries[0].youtube_id == VIDEO_ID

    detail = c.get(f"/api/episodes/{episode['id']}").json()
    assert detail["subject"]["name"] == "Neuroscience" and detail["subject"]["color"].startswith("#")
    assert detail["quiz_status"] == "ready" and detail["guide"]["summary"] == "About sleep."
    assert detail["transcript"] == {"source": "youtube", "word_count": 200}
    assert detail["card_stats"] == {"total": 4, "due": 0, "retention": None}
    assert c.get(f"/api/episodes/{episode['id']}/transcript").json()["segments"][1]["start"] == 15.0

    # Re-importing returns the same episode without a second quiz job.
    again = c.post("/api/import/youtube", json={"url": f"https://www.youtube.com/watch?v={VIDEO_ID}"}).json()
    assert again["episode"]["id"] == episode["id"] and again["job"] is None

    quiz = c.get(f"/api/quizzes/{job['quiz_id']}").json()
    assert quiz["kind"] == "episode" and len(quiz["questions"]) == 4
    assert "answer_index" not in quiz["questions"][0] and "answer_text" not in quiz["questions"][0]

    # Take it: right (confident), wrong (confident → hypercorrection), right, short half-right.
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    attempt_id, qs = start["attempt_id"], start["questions"]
    mcqs = [q for q in qs if q["type"] == "mcq"]
    short = next(q for q in qs if q["type"] == "short")

    fb = c.post(f"/api/attempts/{attempt_id}/answer",
                json={"question_id": mcqs[0]["id"], "response": answer_key(mcqs[0]["id"]), "confidence": 3,
                      "time_ms": 4000}).json()
    assert fb["correct"] is True and fb["score"] == 1 and fb["explanation"] == "Because 0."
    wrong_choice = (answer_key(mcqs[1]["id"]) + 1) % 4
    fb = c.post(f"/api/attempts/{attempt_id}/answer",
                json={"question_id": mcqs[1]["id"], "response": wrong_choice, "confidence": 3, "time_ms": 3000}).json()
    assert fb["correct"] is False and fb["answer_text"] == "right1"
    # A resubmit doesn't change the outcome.
    assert c.post(f"/api/attempts/{attempt_id}/answer",
                  json={"question_id": mcqs[1]["id"], "response": answer_key(mcqs[1]["id"]), "confidence": 1,
                        "time_ms": 1}).json()["correct"] is False
    c.post(f"/api/attempts/{attempt_id}/answer",
           json={"question_id": mcqs[2]["id"], "response": str(answer_key(mcqs[2]["id"])), "confidence": 2,
                 "time_ms": 2000})
    fb = c.post(f"/api/attempts/{attempt_id}/answer",
                json={"question_id": short["id"], "response": "caffeine blocks it", "confidence": 2,
                      "time_ms": 9000}).json()
    assert fb["correct"] is None and fb["score"] is None and fb["key_points"] == ["blocks receptors"]
    assert c.post(f"/api/attempts/{attempt_id}/self-grade",
                  json={"question_id": short["id"], "score": 0.5}).json() == {"ok": True}

    result = c.post(f"/api/attempts/{attempt_id}/finish").json()
    assert result["correct"] == 2.5 and result["total"] == 4 and result["score_pct"] == 62.5
    assert result["grade"] == "D" and result["overconfident"] == 1 and result["streak_days"] == 1
    assert {m["question_id"] for m in result["missed"]} == {mcqs[1]["id"], short["id"]}
    assert result["subject"]["avg_score"] == 62.5 and result["subject"]["grade"] == "D"
    assert result["next_review_at"] is not None
    assert c.get(f"/api/attempts/{attempt_id}").json()["score_pct"] == 62.5
    assert c.post(f"/api/attempts/{attempt_id}/answer",
                  json={"question_id": mcqs[0]["id"], "response": 0, "confidence": 2, "time_ms": 1}).status_code == 200

    # Retake just the misses; it doesn't replace the episode score.
    retake = c.post(f"/api/quizzes/{quiz['id']}/attempts", json={"only_missed_from": attempt_id}).json()
    assert {q["id"] for q in retake["questions"]} == {mcqs[1]["id"], short["id"]}
    c.post(f"/api/attempts/{retake['attempt_id']}/answer",
           json={"question_id": short["id"], "response": "adenosine receptors", "confidence": 2, "time_ms": 1})
    c.post(f"/api/attempts/{retake['attempt_id']}/self-grade", json={"question_id": short["id"], "score": 1})
    assert c.post(f"/api/attempts/{retake['attempt_id']}/finish").json()["score_pct"] == 50.0
    summary = c.get(f"/api/episodes/{episode['id']}").json()
    assert summary["last_score"] == 62.5 and summary["grade"] == "D"

    # Nothing is due yet; move every card into the past and review.
    assert c.post("/api/review/session", json={}).status_code == 404
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z'")
    rs = c.get("/api/review/summary").json()
    assert rs["due_count"] == 4 and rs["due_by_subject"][0]["due"] == 4 and rs["new_cards"] == 0
    session = c.post("/api/review/session", json={"limit": 10}).json()
    assert len(session["questions"]) == 4
    assert session["questions"][0]["id"] == mcqs[1]["id"]  # the confident miss comes first
    review_fb = c.post(f"/api/attempts/{session['attempt_id']}/answer",
                       json={"question_id": mcqs[0]["id"], "response": answer_key(mcqs[0]["id"]), "confidence": 3,
                             "time_ms": 1}).json()
    assert review_fb["correct"] is True
    assert c.get("/api/review/summary").json()["due_count"] == 3

    # Home, stats, subjects reflect it.
    home = c.get("/api/home").json()
    assert home["studied_today"] and home["streak_days"] == 1 and home["done_today"] == 6
    assert home["recent"][0]["id"] == episode["id"] and home["continue_learning"][0]["id"] == episode["id"]
    assert home["subjects"][0]["name"] == "Neuroscience" and home["subjects"][0]["due_count"] == 3
    stats = c.get("/api/stats").json()
    assert stats["total_answers"] == 6 and stats["score_history"][0]["score_pct"] == 62.5

    # A second quiz for the same episode avoids earlier questions.
    job2 = wait_job(c, c.post(f"/api/episodes/{episode['id']}/quiz", json={"focus": "caffeine"}).json()["id"])
    assert job2["status"] == "done"
    assert "Round 0 question 1?" in app_env.provider.calls[1] and "caffeine" in app_env.provider.calls[1]
    assert c.get(f"/api/quizzes/{job2['quiz_id']}").json()["kind"] == "retake"
    assert [q["kind"] for q in c.get(f"/api/episodes/{episode['id']}").json()["quizzes"]] == ["episode", "retake"]

    # Subjects: rename, create, merge, move.
    sid = home["subjects"][0]["id"]
    assert c.patch(f"/api/subjects/{sid}", json={"name": "Sleep Science"}).json()["name"] == "Sleep Science"
    other = c.post("/api/subjects", json={"name": "Biology", "color": "#148A08"}).json()
    assert other["color"] == "#148a08" and other["episode_count"] == 0
    assert c.post("/api/subjects", json={"name": "biology"}).status_code == 409
    moved = c.patch(f"/api/episodes/{episode['id']}", json={"subject_name": "Physiology"}).json()
    assert moved["subject"]["name"] == "Physiology"
    assert c.post(f"/api/subjects/{other['id']}/merge", json={"into_id": moved["subject"]["id"]}).json() == {"ok": True}
    subj = c.get(f"/api/subjects/{moved['subject']['id']}").json()
    assert subj["episodes"][0]["id"] == episode["id"] and subj["score_history"][0]["score_pct"] == 62.5

    assert c.delete(f"/api/episodes/{episode['id']}").json() == {"ok": True}
    assert c.get(f"/api/episodes/{episode['id']}").status_code == 404
    assert c.get("/api/review/summary").json()["due_count"] == 0


def test_missing_transcript_fails_job_readably(app_env):
    c = app_env.client
    r = c.post("/api/import/youtube", json={"url": "https://youtu.be/notranscript"}).json()
    job = wait_job(c, r["job"]["id"])
    assert job["status"] == "failed" and job["error"] == "No captions or feed transcript for this episode."
    assert c.get(f"/api/episodes/{r['episode']['id']}").json()["quiz_status"] == "failed"


def test_bad_youtube_link_is_a_400(app_env):
    r = app_env.client.post("/api/import/youtube", json={"url": "https://example.com"})
    assert r.status_code == 400 and "YouTube" in r.json()["detail"]


def test_podcast_search_and_rss_import(app_env):
    c = app_env.client
    assert c.get("/api/search/podcasts", params={"q": "huberman"}).json()[0]["feed_url"] == "https://f"
    eps = c.get("/api/search/episodes", params={"feed_url": "https://f"}).json()
    assert eps == [{"guid": "g1", "title": "Ep One", "release_date": "2024-02-03", "duration_s": 600,
                    "image_url": None, "has_transcript": True}]
    r = c.post("/api/import/rss", json={"feed_url": "https://f", "guid": "g1", "make_quiz": False}).json()
    assert r["job"] is None and r["episode"]["show_name"] == "Huberman Lab" and r["episode"]["image_url"] == "show.jpg"
    listed = c.get("/api/episodes", params={"filter": "unquizzed", "q": "one"}).json()
    assert [e["id"] for e in listed] == [r["episode"]["id"]]
    assert c.get("/api/episodes", params={"filter": "quizzed"}).json() == []


def test_settings_partial_update_and_validation(app_env):
    c = app_env.client
    s = c.put("/api/settings", json={"daily_goal": 30, "questions_per_quiz": 12, "reminder_time": "07:15"}).json()
    assert (s["daily_goal"], s["questions_per_quiz"], s["reminder_time"], s["model"]) == (30, 12, "07:15", "opus")
    assert len(s["push_public_key"]) == 87  # 65-byte P-256 point, base64url
    s = c.put("/api/settings", json={"questions_per_quiz": None, "anthropic_api_key": "sk-x"}).json()
    assert s["questions_per_quiz"] is None and s["daily_goal"] == 30 and s["anthropic_api_key_set"]
    assert c.put("/api/settings", json={"timezone": "Mars/Base"}).status_code == 400
    assert c.put("/api/settings", json={"reminder_time": "25:00"}).status_code == 400
    bad = c.put("/api/settings", json={"daily_goal": 0})
    assert bad.status_code == 422 and isinstance(bad.json()["detail"], str)


def test_push_subscriptions(app_env, monkeypatch):
    c = app_env.client
    sub = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "k", "auth": "a"}}
    assert c.post("/api/push/subscribe", json=sub).json() == {"ok": True}
    sent = []
    monkeypatch.setattr("academy.push.webpush", lambda info, **kw: sent.append((info, kw)))
    assert c.post("/api/push/test").json() == {"sent": 1}
    assert sent[0][0]["keys"] == {"p256dh": "k", "auth": "a"}
    assert c.post("/api/push/unsubscribe", json={"endpoint": sub["endpoint"]}).json() == {"ok": True}
    assert c.post("/api/push/test").json() == {"sent": 0}


def test_spotify_sync_and_fresh_episode_push(app_env, monkeypatch):
    c = app_env.client
    assert c.post("/api/spotify/sync").status_code == 400
    history = [{"spotify_id": "s1", "title": "Old one", "show_name": "Show", "show_id": "x", "publisher": "P",
                "description": "d", "image_url": None, "duration_ms": 1_800_000, "release_date": "2024-03",
                "resume_ms": 0, "fully_played": True, "url": "https://open.spotify.com/episode/s1"}]
    spotify = types.ModuleType("academy.spotify")
    spotify.listening_history = lambda limit=50: list(history)
    monkeypatch.setitem(sys.modules, "academy.spotify", spotify)
    set_setting("spotify_user", {"display_name": "J", "image_url": None})

    job = wait_job(c, c.post("/api/spotify/sync").json()["id"])
    assert job["status"] == "done" and job["message"] == "1 new episode, 0 updated"
    ep = c.get("/api/episodes").json()[0]
    assert ep["listened"] == "played" and ep["release_date"] == "2024-03-01" and ep["duration_s"] == 1800

    pushes = []
    monkeypatch.setattr(scheduler.push, "send_all", lambda *a, **kw: pushes.append((a, kw)) or 1)
    history.insert(0, {**history[0], "spotify_id": "s2", "title": "New one", "fully_played": False})
    history[1]["fully_played"] = False  # replays of a played episode don't downgrade it
    from datetime import UTC, datetime
    scheduler.maybe_sync_spotify(datetime.now(UTC))
    assert pushes == []  # s2 only in progress
    history[0]["fully_played"] = True
    set_setting("spotify_last_auto_sync", None)
    scheduler.maybe_sync_spotify(datetime.now(UTC))
    assert len(pushes) == 1 and "New one" in pushes[0][0][1]
    assert c.get("/api/episodes", params={"q": "Old one"}).json()[0]["listened"] == "played"
    set_setting("spotify_last_auto_sync", None)
    scheduler.maybe_sync_spotify(datetime.now(UTC))
    assert len(pushes) == 1  # max one per day

    assert c.post("/api/spotify/disconnect").json() == {"ok": True}
    assert c.get("/api/settings").json()["spotify_connected"] is False


def test_reminder_rules(app_env, monkeypatch):
    from datetime import UTC, datetime

    assert scheduler.reminder_message(12, 4, True) == ("Time to review", "12 cards due — keep your 4-day streak 🔥")
    assert scheduler.reminder_message(0, 4, True) is None
    assert "streak alive" in scheduler.reminder_message(0, 4, False)[1]

    sent = []
    monkeypatch.setattr(scheduler.push, "send_all", lambda *a, **kw: sent.append(a) or 1)
    set_setting("timezone", "UTC")
    set_setting("reminder_time", "19:30")
    assert not scheduler.maybe_send_reminder(datetime(2026, 5, 1, 19, 0, tzinfo=UTC))
    assert scheduler.maybe_send_reminder(datetime(2026, 5, 1, 19, 31, tzinfo=UTC))
    assert not scheduler.maybe_send_reminder(datetime(2026, 5, 1, 21, 0, tzinfo=UTC))  # once a day
    assert sent == [("Learn something today", "Pick an episode you listened to and quiz yourself.")]


def test_spa_static_serving(app_env, tmp_path, monkeypatch):
    import academy.main as main

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets" / "index-abc123.js").write_text("js")
    (tmp_path / "sw.js").write_text("sw")
    monkeypatch.setattr(main, "DIST", tmp_path)
    c = app_env.client

    r = c.get("/assets/index-abc123.js")
    assert r.text == "js" and "immutable" in r.headers["cache-control"]
    assert c.get("/sw.js").headers["cache-control"] == "no-cache"
    r = c.get("/episodes/5")
    assert r.text == "<html>app</html>" and r.headers["cache-control"] == "no-cache"
    assert c.get("/../../etc/passwd").text == "<html>app</html>"
    assert c.get("/api/does-not-exist").status_code == 404
