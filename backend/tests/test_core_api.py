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
    # The end-of-session re-ask: feedback on the new answer, but the first answer still counts.
    again = c.post(f"/api/attempts/{attempt_id}/answer",
                   json={"question_id": mcqs[1]["id"], "response": answer_key(mcqs[1]["id"]), "confidence": 1,
                         "time_ms": 1}).json()
    assert again["correct"] is True and again["repeat"] is True
    c.post(f"/api/attempts/{attempt_id}/answer",
           json={"question_id": mcqs[2]["id"], "response": str(answer_key(mcqs[2]["id"])), "confidence": 2,
                 "time_ms": 2000})
    fb = c.post(f"/api/attempts/{attempt_id}/answer",
                json={"question_id": short["id"], "response": "caffeine blocks it", "confidence": 2,
                      "time_ms": 9000}).json()
    assert fb["correct"] is None and fb["score"] is None and fb["key_points"] == ["blocks receptors"]
    assert c.post(f"/api/attempts/{attempt_id}/self-grade",
                  json={"question_id": short["id"], "score": 0.5}).json() == {"ok": True, "score": 0.5}

    result = c.post(f"/api/attempts/{attempt_id}/finish").json()
    assert result["correct"] == 2.5 and result["total"] == 4 and result["score_pct"] == 62.5
    assert result["grade"] == "D" and result["overconfident"] == 1 and result["streak_days"] == 1
    assert {m["question_id"] for m in result["missed"]} == {mcqs[1]["id"], short["id"]}
    assert result["subject"]["avg_score"] == 62.5 and result["subject"]["grade"] == "D"
    assert result["subject"]["retention"] is None  # newly reviewed (<1 day, 1 rep)
    assert result["episode"] == {
        "id": episode["id"], "title": "Why We Sleep", "image_url": "https://img/x.jpg", "show_name": "Sleep Show",
    }
    assert result["next_review_at"] is not None
    fetched_attempt = c.get(f"/api/attempts/{attempt_id}").json()
    assert fetched_attempt["score_pct"] == 62.5 and fetched_attempt["episode"] == result["episode"]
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

    # Nothing is due yet; move every card (and its last review) into the past and review.
    assert c.post("/api/review/session", json={}).status_code == 404
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z', last_review_at = '2019-12-30T00:00:00Z'")
    rs = c.get("/api/review/summary").json()
    assert rs["due_count"] == 4 and rs["due_by_subject"][0]["due"] == 4 and rs["new_cards"] == 0
    session = c.post("/api/review/session", json={"limit": 10}).json()
    assert {q["id"] for q in session["questions"]} == {q["id"] for q in qs}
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
    assert c.get(f"/api/subjects/{moved['subject']['id']}").status_code == 404  # empty subject pruned
    assert c.get("/api/review/summary").json()["due_count"] == 0


def _quiz_for_new_video(c) -> dict:
    r = c.post("/api/import/youtube", json={"url": f"https://youtu.be/{VIDEO_ID}"}).json()
    job = wait_job(c, r["job"]["id"])
    return c.get(f"/api/quizzes/{job['quiz_id']}").json()


def _answer(c, attempt_id, q, right=True, confidence=2):
    if q["type"] == "mcq":
        key = answer_key(q["id"])
        response = key if right else (key + 1) % 4
    else:
        response = "my recollection"
    return c.post(f"/api/attempts/{attempt_id}/answer",
                  json={"question_id": q["id"], "response": response, "confidence": confidence, "time_ms": 1}).json()


def _card(question_id):
    with tx() as conn:
        return dict(conn.execute("SELECT * FROM cards WHERE question_id = ?", (question_id,)).fetchone())


def test_reasks_only_first_answer_counts(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    mcqs = [q for q in qs if q["type"] == "mcq"]
    short = next(q for q in qs if q["type"] == "short")

    first = _answer(c, aid, mcqs[0], right=False, confidence=3)
    assert first["repeat"] is False and first["correct"] is False
    card_after_first = _card(mcqs[0]["id"])
    for _ in range(2):  # re-asked (up to twice): practice only
        again = _answer(c, aid, mcqs[0], right=True, confidence=3)
        assert again["repeat"] is True and again["correct"] is True and again["answer_text"] == "right0"
    assert _card(mcqs[0]["id"]) == card_after_first       # FSRS untouched by the re-ask
    _answer(c, aid, mcqs[1], right=True)

    # Short answer, self-graded by key points; then re-asked and re-graded: no effect on the score.
    assert _answer(c, aid, short)["score"] is None
    assert c.post(f"/api/attempts/{aid}/self-grade",
                  json={"question_id": short["id"], "key_points_hit": []}).json() == {"ok": True, "score": 0.0}
    short_card = _card(short["id"])
    assert short_card["reps"] == 1 and short_card["last_score"] == 0
    assert _answer(c, aid, short)["repeat"] is True
    g = c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": short["id"], "key_points_hit": [0]}).json()
    assert g == {"ok": True, "score": 1.0, "repeat": True}
    assert _card(short["id"]) == short_card

    result = c.post(f"/api/attempts/{aid}/finish").json()
    assert result["correct"] == 1 and result["total"] == 4      # mcq1 only; mcq2 unanswered, short 0
    assert result["overconfident"] == 1
    assert result["repeat_fixed"] == 2
    by_qid = {m["question_id"]: m for m in result["missed"]}
    assert set(by_qid) == {mcqs[0]["id"], mcqs[2]["id"], short["id"]}
    assert by_qid[mcqs[0]["id"]]["repeat_score"] == 1.0
    assert by_qid[short["id"]]["repeat_score"] == 1.0
    assert by_qid[mcqs[2]["id"]]["repeat_score"] is None
    fetched = c.get(f"/api/attempts/{aid}").json()
    assert fetched["repeat_fixed"] == 2 and fetched["missed"] == result["missed"]
    stats = c.get("/api/stats").json()
    assert stats["total_answers"] == 3 and stats["calibration"][2]["n"] == 1
    # After finishing, a late re-ask still answers (practice) but never reopens the score.
    assert _answer(c, aid, mcqs[1], right=False)["repeat"] is True
    assert c.get(f"/api/attempts/{aid}").json()["correct"] == 1
    assert c.post(f"/api/attempts/{aid}/answer", json={"question_id": mcqs[2]["id"], "response": 0,
                                                       "confidence": 2, "time_ms": 1}).status_code == 409


def test_self_grade_from_key_points():
    from academy.api.quizzes import score_from_key_points

    assert score_from_key_points([0, 1, 2], 3) == 1
    assert score_from_key_points([2, 0], 4) == 0.5          # at least half
    assert score_from_key_points([1], 3) == 0               # under half
    assert score_from_key_points([0, 0, 9, -1], 2) == 0.5   # duplicates and bad indexes ignored
    assert score_from_key_points([0], 1) == 1


def test_self_grade_validation(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid = start["attempt_id"]
    short = next(q for q in start["questions"] if q["type"] == "short")
    mcq = next(q for q in start["questions"] if q["type"] == "mcq")
    assert c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": short["id"], "score": 1}).status_code == 400
    _answer(c, aid, short)
    _answer(c, aid, mcq)
    assert c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": short["id"]}).status_code == 400
    assert c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": mcq["id"], "score": 1}).status_code == 400
    # An explicit score still works; a correction later fixes the score without a second review.
    assert c.post(f"/api/attempts/{aid}/self-grade",
                  json={"question_id": short["id"], "score": 0.5}).json()["score"] == 0.5
    assert c.post(f"/api/attempts/{aid}/self-grade",
                  json={"question_id": short["id"], "key_points_hit": [0]}).json()["score"] == 1
    assert _card(short["id"])["reps"] == 1
    assert c.post(f"/api/attempts/{aid}/finish").json()["correct"] == 2


def test_suspended_cards_leave_review(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    for q in qs:
        _answer(c, aid, q, right=False)
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z'")
    assert c.get("/api/review/summary").json()["due_count"] == 3   # the short answer was never graded
    assert c.post(f"/api/cards/{qs[0]['id']}/suspend", json={"suspended": True}).json() == {"ok": True}
    assert c.get("/api/review/summary").json()["due_count"] == 2
    assert c.get("/api/home").json()["due_count"] == 2
    ep = c.get(f"/api/episodes/{quiz['episode']['id']}").json()
    assert ep["card_stats"]["due"] == 2 and ep["subject"] is not None
    assert c.get("/api/subjects").json()[0]["due_count"] == 2
    session = c.post("/api/review/session", json={}).json()
    assert qs[0]["id"] not in {q["id"] for q in session["questions"]} and len(session["questions"]) == 2
    c.post(f"/api/cards/{qs[0]['id']}/suspend", json={"suspended": False})
    assert c.get("/api/review/summary").json()["due_count"] == 3
    assert c.post("/api/cards/999999/suspend", json={"suspended": True}).status_code == 404


def test_unfinished_attempts_are_tolerated_everywhere(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    eid = quiz["episode"]["id"]
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    _answer(c, aid, next(q for q in qs if q["type"] == "short"))      # never self-graded
    _answer(c, aid, next(q for q in qs if q["type"] == "mcq"), right=True)
    c.post(f"/api/quizzes/{quiz['id']}/attempts")                     # started, nothing answered
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z'")
    c.post("/api/review/session", json={})                            # review left unfinished too

    live = c.get(f"/api/attempts/{aid}").json()
    assert live["correct"] == 1 and live["score_pct"] == 25.0
    ep = c.get(f"/api/episodes/{eid}").json()
    assert ep["attempts"] == [] and ep["last_score"] is None and ep["grade"] is None
    stats = c.get("/api/stats").json()
    assert stats["total_answers"] == 2 and stats["accuracy"] == 100.0 and stats["score_history"] == []
    assert c.get("/api/home").status_code == 200
    subj = c.get("/api/subjects").json()[0]
    assert subj["avg_score"] is None and subj["grade"] is None
    assert c.get(f"/api/subjects/{subj['id']}").status_code == 200
    assert c.get("/api/review/summary").status_code == 200
    retake = c.post(f"/api/quizzes/{quiz['id']}/attempts", json={"only_missed_from": aid}).json()
    assert len(retake["questions"]) == 3


def test_half_heard_episode_is_quizzed_only_up_to_the_resume_point(app_env):
    c = app_env.client
    r = c.post("/api/import/youtube", json={"url": f"https://youtu.be/{VIDEO_ID}", "make_quiz": False}).json()
    eid = r["episode"]["id"]
    with tx() as conn:  # as a Spotify sync would leave it: 5 of the transcript's 10 minutes heard
        conn.execute("UPDATE episodes SET listened = 'in_progress', resume_s = 300 WHERE id = ?", (eid,))
    job = wait_job(c, c.post(f"/api/episodes/{eid}/quiz").json()["id"])
    assert job["status"] == "done"
    prompt = app_env.provider.calls[-1]
    assert "only listened up to 5:00" in prompt
    transcript_part = prompt.split("</transcript>")[0]
    assert "sentence number 19 " in transcript_part and "sentence number 20 " not in transcript_part
    assert "Write exactly 10 questions" in prompt

    with tx() as conn:
        conn.execute("UPDATE episodes SET resume_s = 120 WHERE id = ?", (eid,))
    job = wait_job(c, c.post(f"/api/episodes/{eid}/quiz").json()["id"])
    assert job["status"] == "failed" and "only heard 2 min" in job["error"]

    with tx() as conn:
        conn.execute("UPDATE episodes SET resume_s = 0 WHERE id = ?", (eid,))
    job = wait_job(c, c.post(f"/api/episodes/{eid}/quiz").json()["id"])
    assert job["status"] == "failed" and "only heard 0 min" in job["error"]


def test_missing_transcript_fails_job_readably(app_env):
    c = app_env.client
    r = c.post("/api/import/youtube", json={"url": "https://youtu.be/notranscript"}).json()
    job = wait_job(c, r["job"]["id"])
    assert job["status"] == "failed" and job["error"] == "No captions or feed transcript for this episode."
    assert c.get(f"/api/episodes/{r['episode']['id']}").json()["quiz_status"] == "failed"


def test_bad_youtube_link_is_a_400(app_env):
    r = app_env.client.post("/api/import/youtube", json={"url": "https://example.com"})
    assert r.status_code == 400 and "YouTube" in r.json()["detail"]


def test_podcast_search_and_rss_import(app_env, monkeypatch):
    import ipaddress
    from academy import netsafe

    orig_resolve = netsafe.resolve_host
    monkeypatch.setattr(
        netsafe,
        "resolve_host",
        lambda host, port: [ipaddress.ip_address("93.184.216.34")] if host == "f" else orig_resolve(host, port),
    )
    c = app_env.client
    assert c.get("/api/search/podcasts", params={"q": "huberman"}).json()[0]["feed_url"] == "https://f"
    eps = c.get("/api/search/episodes", params={"feed_url": "https://f"}).json()
    assert eps == [{"guid": "g1", "title": "Ep One", "release_date": "2024-02-03", "duration_s": 600,
                    "image_url": None, "has_transcript": True, "episode_id": None}]
    r = c.post("/api/import/rss", json={"feed_url": "https://f", "guid": "g1", "make_quiz": False}).json()
    assert r["job"] is None and r["episode"]["show_name"] == "Huberman Lab" and r["episode"]["image_url"] == "show.jpg"
    eps_after = c.get("/api/search/episodes", params={"feed_url": "https://f"}).json()
    assert eps_after[0]["episode_id"] == r["episode"]["id"]
    listed = c.get("/api/episodes", params={"filter": "unquizzed", "q": "one"}).json()
    assert [e["id"] for e in listed] == [r["episode"]["id"]]
    assert c.get("/api/episodes", params={"filter": "quizzed"}).json() == []
    # Private / Tailscale / non-http feed URLs are rejected.
    assert c.get("/api/search/episodes", params={"feed_url": "http://127.0.0.1:8980/api/settings"}).status_code == 400
    assert c.post("/api/import/rss", json={"feed_url": "http://100.64.0.1/feed", "guid": "g1"}).status_code == 400


def test_settings_partial_update_and_validation(app_env):
    c = app_env.client
    s = c.put("/api/settings", json={"daily_goal": 30, "questions_per_quiz": 12, "reminder_time": "07:15"}).json()
    assert (s["daily_goal"], s["questions_per_quiz"], s["reminder_time"], s["model"]) == (30, 12, "07:15", "opus")
    assert len(s["push_public_key"]) == 87  # 65-byte P-256 point, base64url
    s = c.put("/api/settings", json={"questions_per_quiz": None, "anthropic_api_key": "sk-x"}).json()
    assert s["questions_per_quiz"] is None and s["daily_goal"] == 30 and s["anthropic_api_key_set"]
    assert c.put("/api/settings", json={"timezone": "Mars/Base"}).status_code == 400
    assert c.put("/api/settings", json={"reminder_time": "25:00"}).status_code == 400
    assert c.put("/api/settings", json={"model": "-evil-flag"}).status_code == 400
    assert c.put("/api/settings", json={"model": "bad model"}).status_code == 400
    assert c.put("/api/settings", json={"model": "claude-sonnet-5-5"}).json()["model"] == "claude-sonnet-5-5"
    bad = c.put("/api/settings", json={"daily_goal": 0})
    assert bad.status_code == 422 and isinstance(bad.json()["detail"], str)


def test_push_subscriptions(app_env, monkeypatch):
    import ipaddress
    from academy import netsafe

    orig_resolve = netsafe.resolve_host
    monkeypatch.setattr(
        netsafe,
        "resolve_host",
        lambda host, port: [ipaddress.ip_address("93.184.216.34")] if host == "push.example" else orig_resolve(host, port),
    )
    c = app_env.client
    sub = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "k", "auth": "a"}}
    assert c.post("/api/push/subscribe", json=sub).json() == {"ok": True}
    # Non-HTTPS and private/Tailscale push endpoints are rejected.
    assert c.post("/api/push/subscribe", json={**sub, "endpoint": "http://push.example/abc"}).status_code == 400
    assert c.post("/api/push/subscribe", json={**sub, "endpoint": "https://127.0.0.1/abc"}).status_code == 400
    assert c.post("/api/push/subscribe", json={**sub, "endpoint": "https://100.64.0.1/abc"}).status_code == 400
    sent = []
    monkeypatch.setattr("academy.push.webpush", lambda info, **kw: sent.append((info, kw)))
    assert c.post("/api/push/test").json() == {"sent": 1}
    assert sent[0][0]["keys"] == {"p256dh": "k", "auth": "a"}
    assert c.post("/api/push/unsubscribe", json={"endpoint": sub["endpoint"]}).json() == {"ok": True}
    assert c.post("/api/push/test").json() == {"sent": 0}


def test_spotify_sync_and_fresh_episode_push(app_env, monkeypatch):
    from academy import spotify as spotify_mod

    c = app_env.client
    assert c.post("/api/spotify/sync").status_code == 400
    history = [{"spotify_id": "s1", "title": "Old one", "show_name": "Show", "show_id": "x", "publisher": "P",
                "description": "d", "image_url": None, "duration_ms": 1_800_000, "release_date": "2024-03",
                "resume_ms": 0, "fully_played": True, "url": "https://open.spotify.com/episode/s1"}]
    monkeypatch.setattr(spotify_mod, "listening_history", lambda limit=50: list(history))
    set_setting("spotify_user", {"display_name": "J", "image_url": None})
    # Without a refresh token, spotify_connected must be False everywhere.
    assert c.get("/api/home").json()["spotify_connected"] is False
    assert c.get("/api/settings").json()["spotify_connected"] is False
    set_setting("spotify_token", {"access_token": "AT", "refresh_token": "RT", "expires_at": int(time.time()) + 3600})
    assert c.get("/api/home").json()["spotify_connected"] is True
    assert c.get("/api/settings").json()["spotify_connected"] is True

    job = wait_job(c, c.post("/api/spotify/sync").json()["id"])
    assert job["status"] == "done" and job["message"] == "1 new episode, 0 updated"
    ep = c.get("/api/episodes").json()[0]
    assert ep["listened"] == "played" and ep["release_date"] == "2024-03-01" and ep["duration_s"] == 1800

    pushes = []
    monkeypatch.setattr(scheduler.push, "send_all", lambda *a, **kw: pushes.append((a, kw)) or 1)
    from academy.db import get_setting
    assert get_setting("fresh_episode_ids") is None  # first sync announces nothing
    history.insert(0, {**history[0], "spotify_id": "s2", "title": "New one", "fully_played": False})
    history[1]["fully_played"] = False  # replays of a played episode don't downgrade it
    from datetime import UTC, datetime
    scheduler.maybe_sync_spotify(datetime.now(UTC))
    assert get_setting("fresh_episode_ids") is None  # s2 only in progress
    history[0]["fully_played"] = True
    set_setting("spotify_last_auto_sync", None)
    scheduler.maybe_sync_spotify(datetime.now(UTC))
    new_id = c.get("/api/episodes", params={"q": "New one"}).json()[0]["id"]
    assert get_setting("fresh_episode_ids") == [new_id]
    assert pushes == []  # no separate push: it waits for the daily reminder
    assert c.get("/api/episodes", params={"q": "Old one"}).json()[0]["listened"] == "played"

    # The daily reminder folds it in, then forgets it.
    set_setting("timezone", "UTC")
    assert scheduler.maybe_send_reminder(datetime(2026, 5, 1, 20, 0, tzinfo=UTC))
    (title, body), kw = pushes[0]
    assert "New one" in body and kw["url"] == f"/episodes/{new_id}"
    assert get_setting("fresh_episode_ids") is None

    assert c.post("/api/spotify/disconnect").json() == {"ok": True}
    assert c.get("/api/settings").json()["spotify_connected"] is False
    assert get_setting("spotify_user") is None and get_setting("spotify_token") is None


def test_spotify_oauth_state_ttl_stray_callback_and_orphan_cleanup(app_env, monkeypatch):
    from academy import spotify as spotify_mod
    from academy.api import spotify as spotify_api
    from academy.db import get_setting

    c = app_env.client
    monkeypatch.setattr(
        spotify_api,
        "settings",
        types.SimpleNamespace(spotify_configured=True),
    )
    monkeypatch.setattr(spotify_mod, "authorize_url", lambda st: f"https://accounts.spotify.com/authorize?state={st}")
    monkeypatch.setattr(spotify_mod, "listening_history", lambda limit=50: [])

    # Start login → stores {state, exp} with ~10 min TTL.
    r = c.get("/api/spotify/login", follow_redirects=False)
    assert r.status_code == 302
    stored = get_setting(spotify_api.STATE_KEY)
    assert isinstance(stored, dict) and isinstance(stored["state"], str)
    assert time.time() + 500 < stored["exp"] <= time.time() + 605

    # A stray callback with the wrong state must NOT wipe the in-flight state.
    stray = c.get("/api/spotify/callback", params={"code": "abc", "state": "wrong"}, follow_redirects=False)
    assert stray.status_code == 302 and stray.headers["location"] == "/?spotify=error"
    assert get_setting(spotify_api.STATE_KEY) == stored

    # If current_user() fails after exchange_code(), no orphan token remains.
    def fake_exchange(code):
        set_setting("spotify_token", {"access_token": "AT", "refresh_token": "RT", "expires_at": int(time.time()) + 3600})
        return get_setting("spotify_token")

    monkeypatch.setattr(spotify_mod, "exchange_code", fake_exchange)
    monkeypatch.setattr(spotify_mod, "current_user", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    fail = c.get("/api/spotify/callback", params={"code": "abc", "state": stored["state"]}, follow_redirects=False)
    assert fail.status_code == 302 and fail.headers["location"] == "/?spotify=error"
    assert get_setting(spotify_api.STATE_KEY) is None
    assert not spotify_mod.is_connected()
    assert get_setting("spotify_token") is None and get_setting("spotify_user") is None

    # Expired state is rejected and cleared.
    set_setting(spotify_api.STATE_KEY, {"state": "expired-st", "exp": time.time() - 1})
    exp_resp = c.get("/api/spotify/callback", params={"code": "abc", "state": "expired-st"}, follow_redirects=False)
    assert exp_resp.status_code == 302 and exp_resp.headers["location"] == "/?spotify=error"
    assert get_setting(spotify_api.STATE_KEY) is None


def _seed_due_cards(n_cards: int, show: str = "Huberman Lab") -> None:
    now = "2026-01-01T00:00:00Z"
    with tx() as conn:
        eid = conn.execute("INSERT INTO episodes(source, title, show_name, created_at, updated_at) "
                           "VALUES ('youtube', 'Ep', ?, ?, ?)", (show, now, now)).lastrowid
        for _ in range(n_cards):
            qid = conn.execute("INSERT INTO questions(episode_id, type, tier, prompt, answer_text, created_at) "
                               "VALUES (?, 'mcq', 'core', 'p', 'a', ?)", (eid, now)).lastrowid
            from academy import srs
            srs.record_review(conn, qid, 0, 2)
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z'")


def _study(when):
    from academy.db import now_iso
    with tx() as conn:
        qid = conn.execute("SELECT id FROM questions LIMIT 1").fetchone()[0]
        zid = conn.execute("INSERT INTO quizzes(kind, created_at) VALUES ('review', ?)", (now_iso(when),)).lastrowid
        aid = conn.execute("INSERT INTO attempts(quiz_id, question_ids, started_at) VALUES (?, ?, ?)",
                           (zid, f"[{qid}]", now_iso(when))).lastrowid
        conn.execute("INSERT INTO answers(attempt_id, question_id, response, score, confidence, answered_at) "
                     "VALUES (?, ?, '0', 1, 2, ?)", (aid, qid, now_iso(when)))


def test_reminder_message_wording():
    t, b = scheduler.reminder_message(14, show="Huberman Lab", wording=0)
    assert (t, b) == ("14 cards due", "About 4 min · Huberman Lab first")
    assert scheduler.reminder_message(1, show="X", wording=0)[0] == "1 card due"
    bodies = {scheduler.reminder_message(10, show="Acquired", wording=i) for i in range(len(scheduler.TEMPLATES))}
    assert len(bodies) == len(scheduler.TEMPLATES) >= 6
    assert all("10 card" in t + b and "3 min" in t + b and "Acquired" in t + b for t, b in bodies)
    fresh = {"id": 3, "title": "LEGO", "show_name": "Acquired"}
    assert scheduler.reminder_message(5, show="X", fresh=fresh)[1].endswith("New: quiz “LEGO”")
    assert "LEGO" in scheduler.reminder_message(0, fresh=fresh, wording=1)[1]
    assert "streak" in scheduler.reminder_message(0, streak_days=4)[1]


def test_reminder_rules(app_env, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from academy.db import get_setting

    sent = []
    monkeypatch.setattr(scheduler.push, "send_all", lambda *a, **kw: sent.append((a, kw)) or 1)
    set_setting("timezone", "UTC")
    set_setting("reminder_time", "19:30")
    day = datetime(2026, 5, 1, tzinfo=UTC)

    # Nothing anywhere: a generic nudge, once a day, at the chosen time.
    assert not scheduler.maybe_send_reminder(day.replace(hour=19))
    assert scheduler.maybe_send_reminder(day.replace(hour=19, minute=31))
    assert not scheduler.maybe_send_reminder(day.replace(hour=21))
    assert sent[-1][0] == ("Learn something today", "Pick an episode you listened to and quiz yourself.")

    # Due cards: specific, and the wording rotates day to day.
    _seed_due_cards(10)
    _study(day + timedelta(days=1, hours=8))           # studied this morning, but cards are still due → send
    assert scheduler.maybe_send_reminder(day + timedelta(days=1, hours=20))
    first = sent[-1]
    assert "10 card" in "".join(first[0]) and "Huberman Lab" in "".join(first[0]) and first[1]["url"] == "/review"
    assert scheduler.maybe_send_reminder(day + timedelta(days=2, hours=20))
    assert sent[-1][0] != first[0]

    # Studied today and nothing due → skip.
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2099-01-01T00:00:00Z'")
    _study(day + timedelta(days=3, hours=9))
    n = len(sent)
    assert not scheduler.maybe_send_reminder(day + timedelta(days=3, hours=20))
    assert len(sent) == n

    # Ignored pushes: after 3 in a row, only every other day.
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z'")
    outcomes = [scheduler.maybe_send_reminder(day + timedelta(days=d, hours=20)) for d in range(4, 12)]
    assert outcomes == [True, True, True, False, True, False, True, False]
    assert get_setting("reminder_state")["ignored"] >= 3
    # Coming back resets it: study after a push → daily again.
    _study(day + timedelta(days=12, hours=8))
    assert scheduler.maybe_send_reminder(day + timedelta(days=12, hours=20))
    assert get_setting("reminder_state")["ignored"] == 0
    assert scheduler.maybe_send_reminder(day + timedelta(days=13, hours=20))

    set_setting("reminder_enabled", False)
    assert not scheduler.maybe_send_reminder(day + timedelta(days=14, hours=20))


def test_attempt_next_review_at_returns_only_future_due_times(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    mcqs = [q for q in qs if q["type"] == "mcq"]
    _answer(c, aid, mcqs[0], right=True)
    _answer(c, aid, mcqs[1], right=True)
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z' WHERE question_id = ?", (mcqs[0]["id"],))
        conn.execute("UPDATE cards SET due_at = '2099-05-01T00:00:00Z' WHERE question_id = ?", (mcqs[1]["id"],))
    res = c.post(f"/api/attempts/{aid}/finish").json()
    assert res["next_review_at"] == "2099-05-01T00:00:00Z"
    assert c.get(f"/api/attempts/{aid}").json()["next_review_at"] == "2099-05-01T00:00:00Z"

    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z'")
    assert c.get(f"/api/attempts/{aid}").json()["next_review_at"] is None


def test_deleting_last_episode_removes_empty_subject_only(app_env):
    c = app_env.client
    subj_a = c.post("/api/subjects", json={"name": "Physics"}).json()
    subj_b = c.post("/api/subjects", json={"name": "Empty Keep"}).json()
    with tx() as conn:
        e1 = conn.execute(
            "INSERT INTO episodes(source, title, subject_id, created_at, updated_at) "
            "VALUES ('youtube', 'Ep 1', ?, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
            (subj_a["id"],),
        ).lastrowid
        e2 = conn.execute(
            "INSERT INTO episodes(source, title, subject_id, created_at, updated_at) "
            "VALUES ('youtube', 'Ep 2', ?, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')",
            (subj_a["id"],),
        ).lastrowid
    assert c.delete(f"/api/episodes/{e1}").json() == {"ok": True}
    assert c.get(f"/api/subjects/{subj_a['id']}").status_code == 200  # still has e2
    assert c.delete(f"/api/episodes/{e2}").json() == {"ok": True}
    assert c.get(f"/api/subjects/{subj_a['id']}").status_code == 404  # now empty → deleted
    assert c.get(f"/api/subjects/{subj_b['id']}").status_code == 200  # unrelated subject kept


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


def test_retention_requires_age_or_second_review(app_env):
    from datetime import UTC, datetime, timedelta
    from academy import srs

    c = app_env.client
    quiz = _quiz_for_new_video(c)
    eid = quiz["episode"]["id"]
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    mcqs = [q for q in qs if q["type"] == "mcq"]
    for q in mcqs:
        _answer(c, aid, q, right=True)
    c.post(f"/api/attempts/{aid}/finish")

    # Right after the first quiz (1 rep, <1 day old): retention is null everywhere.
    ep = c.get(f"/api/episodes/{eid}").json()
    assert ep["card_stats"]["retention"] is None
    assert c.get("/api/subjects").json()[0]["retention"] is None

    # A card reviewed >= 1 day ago qualifies (and only that card is averaged).
    old = datetime.now(UTC) - timedelta(days=2)
    with tx() as conn:
        conn.execute("DELETE FROM cards WHERE question_id = ?", (mcqs[0]["id"],))
        srs.record_review(conn, mcqs[0]["id"], 1, 2, old)
        expected = srs.mean_retention(
            [conn.execute("SELECT card FROM cards WHERE question_id = ?", (mcqs[0]["id"],)).fetchone()[0]]
        )
    ep = c.get(f"/api/episodes/{eid}").json()
    assert ep["card_stats"]["retention"] == expected and expected < 100
    assert c.get("/api/subjects").json()[0]["retention"] == expected

    # Suspending the only qualifying card returns retention to null.
    c.post(f"/api/cards/{mcqs[0]['id']}/suspend", json={"suspended": True})
    assert c.get(f"/api/episodes/{eid}").json()["card_stats"]["retention"] is None
    assert c.get("/api/subjects").json()[0]["retention"] is None

    # A second review (reps >= 2) qualifies immediately even if <1 day old.
    with tx() as conn:
        srs.record_review(conn, mcqs[1]["id"], 1, 2, datetime.now(UTC))
    assert c.get(f"/api/episodes/{eid}").json()["card_stats"]["retention"] is not None
    assert c.get("/api/subjects").json()[0]["retention"] is not None


def test_home_reports_spotify_configured(app_env, monkeypatch):
    from academy.api import home as home_api

    c = app_env.client
    monkeypatch.setattr(home_api, "settings", types.SimpleNamespace(spotify_configured=False))
    assert c.get("/api/home").json()["spotify_configured"] is False
    monkeypatch.setattr(home_api, "settings", types.SimpleNamespace(spotify_configured=True))
    assert c.get("/api/home").json()["spotify_configured"] is True


def test_search_episodes_matches_guid_and_same_show_title(app_env, monkeypatch):
    import ipaddress
    from academy import netsafe

    orig_resolve = netsafe.resolve_host
    monkeypatch.setattr(
        netsafe,
        "resolve_host",
        lambda host, port: [ipaddress.ip_address("93.184.216.34")] if host == "f" else orig_resolve(host, port),
    )
    podcasts_mod = sys.modules["academy.podcasts"]
    monkeypatch.setattr(
        podcasts_mod,
        "feed_episodes",
        lambda url, limit=50: [
            {"guid": "g-rss", "title": "Renamed in Feed", "release_date": "2024-02-01", "duration_s": 600,
             "image_url": None, "transcript_urls": []},
            {"guid": "g-spot", "title": "Spotify Episode", "release_date": "2024-02-02", "duration_s": 600,
             "image_url": None, "transcript_urls": []},
            {"guid": "g-other", "title": "Shared Title", "release_date": "2024-02-03", "duration_s": 600,
             "image_url": None, "transcript_urls": []},
        ],
    )
    with tx() as conn:
        rss_id = conn.execute(
            "INSERT INTO episodes(source, rss_feed_url, rss_guid, title, show_name, created_at, updated_at) "
            "VALUES ('rss', 'https://f', 'g-rss', 'Original Title', 'Huberman Lab', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        ).lastrowid
        spot_id = conn.execute(
            "INSERT INTO episodes(source, spotify_id, title, show_name, created_at, updated_at) "
            "VALUES ('spotify', 'sp1', 'spotify episode', 'Huberman Lab', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        ).lastrowid
        # Same title, different show → must NOT match.
        conn.execute(
            "INSERT INTO episodes(source, spotify_id, title, show_name, created_at, updated_at) "
            "VALUES ('spotify', 'sp2', 'Shared Title', 'Different Show', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')"
        )
    eps = app_env.client.get("/api/search/episodes", params={"feed_url": "https://f"}).json()
    by_guid = {e["guid"]: e["episode_id"] for e in eps}
    assert by_guid == {"g-rss": rss_id, "g-spot": spot_id, "g-other": None}


def test_review_attempt_result_episode_is_null(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    _answer(c, aid, qs[0], right=True)
    with tx() as conn:
        conn.execute("UPDATE cards SET due_at = '2020-01-01T00:00:00Z'")
    session = c.post("/api/review/session", json={}).json()
    _answer(c, session["attempt_id"], session["questions"][0], right=True)
    finished = c.post(f"/api/attempts/{session['attempt_id']}/finish").json()
    assert finished["episode"] is None
    assert c.get(f"/api/attempts/{session['attempt_id']}").json()["episode"] is None


def test_pending_short_answer_updates_in_place_and_late_self_grade_rejected(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    short = next(q for q in qs if q["type"] == "short")

    # Answering a short question twice before self-grading updates the pending row in place.
    first = c.post(f"/api/attempts/{aid}/answer", json={
        "question_id": short["id"], "response": "first draft", "confidence": 1, "time_ms": 100,
    }).json()
    assert first["repeat"] is False and first["score"] is None
    second = c.post(f"/api/attempts/{aid}/answer", json={
        "question_id": short["id"], "response": "better draft", "confidence": 3, "time_ms": 200,
    }).json()
    assert second["repeat"] is False and second["score"] is None
    assert _card(short["id"])["reps"] == 0
    with tx() as conn:
        row = conn.execute(
            "SELECT response, score, confidence, repeat_at, repeat_response FROM answers "
            "WHERE attempt_id = ? AND question_id = ?", (aid, short["id"]),
        ).fetchone()
    assert row["response"] == "better draft" and row["score"] is None and row["confidence"] == 3
    assert row["repeat_at"] is None and row["repeat_response"] is None

    # Grade once (missed), then finish BEFORE the re-ask.
    assert c.post(f"/api/attempts/{aid}/self-grade",
                  json={"question_id": short["id"], "key_points_hit": []}).json() == {"ok": True, "score": 0.0}
    assert _card(short["id"])["reps"] == 1
    finished = c.post(f"/api/attempts/{aid}/finish").json()
    assert finished["correct"] == 0 and finished["repeat_fixed"] == 0

    # Non-repeat self-grade after finish is rejected with 409.
    assert c.post(f"/api/attempts/{aid}/self-grade",
                  json={"question_id": short["id"], "score": 1}).status_code == 409
    assert _card(short["id"])["reps"] == 1

    # Re-ask answer + re-ask self-grade ARE allowed after finish and update repeat_score only.
    reask = c.post(f"/api/attempts/{aid}/answer", json={
        "question_id": short["id"], "response": "blocks adenosine receptors", "confidence": 2, "time_ms": 50,
    }).json()
    assert reask["repeat"] is True and reask["score"] is None
    regrade = c.post(f"/api/attempts/{aid}/self-grade",
                     json={"question_id": short["id"], "key_points_hit": [0]}).json()
    assert regrade == {"ok": True, "score": 1.0, "repeat": True}
    assert _card(short["id"])["reps"] == 1  # FSRS untouched by repeat

    after = c.get(f"/api/attempts/{aid}").json()
    assert after["correct"] == 0 and after["score_pct"] == 0.0
    assert after["repeat_fixed"] == 1
    missed_short = next(m for m in after["missed"] if m["question_id"] == short["id"])
    assert missed_short["repeat_score"] == 1.0

    # Unfinished pending short answer left ungraded at finish rejects both late answer and late self-grade with 409.
    start2 = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid2 = start2["attempt_id"]
    c.post(f"/api/attempts/{aid2}/answer", json={
        "question_id": short["id"], "response": "ungraded", "confidence": 2, "time_ms": 10,
    })
    c.post(f"/api/attempts/{aid2}/finish")
    assert c.post(f"/api/attempts/{aid2}/answer", json={
        "question_id": short["id"], "response": "too late", "confidence": 2, "time_ms": 10,
    }).status_code == 409
    assert c.post(f"/api/attempts/{aid2}/self-grade",
                  json={"question_id": short["id"], "score": 1}).status_code == 409
    assert _card(short["id"])["reps"] == 1


def test_concurrent_answer_and_self_grade_record_fsrs_at_most_once(app_env):
    from concurrent.futures import ThreadPoolExecutor

    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    mcq = next(q for q in qs if q["type"] == "mcq")
    short = next(q for q in qs if q["type"] == "short")
    key = answer_key(mcq["id"])

    def submit_mcq(_):
        return c.post(f"/api/attempts/{aid}/answer", json={
            "question_id": mcq["id"], "response": key, "confidence": 2, "time_ms": 10,
        })

    with ThreadPoolExecutor(max_workers=4) as pool:
        resps = list(pool.map(submit_mcq, range(4)))
    assert all(r.status_code == 200 for r in resps)
    assert sum(1 for r in resps if not r.json()["repeat"]) == 1
    assert _card(mcq["id"])["reps"] == 1

    # Seed short answer, then concurrently self-grade it.
    c.post(f"/api/attempts/{aid}/answer", json={
        "question_id": short["id"], "response": "answer", "confidence": 2, "time_ms": 10,
    })

    def grade_short(_):
        return c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": short["id"], "score": 1})

    with ThreadPoolExecutor(max_workers=4) as pool:
        gresps = list(pool.map(grade_short, range(4)))
    assert all(r.status_code == 200 for r in gresps)
    assert _card(short["id"])["reps"] == 1


def test_finished_attempt_and_retake_missed_handle_deleted_questions(app_env):
    c = app_env.client
    now = "2026-01-01T00:00:00Z"
    with tx() as conn:
        ep1 = conn.execute(
            "INSERT INTO episodes(source, title, created_at, updated_at) VALUES ('youtube', 'Ep 1', ?, ?)", (now, now)
        ).lastrowid
        ep2 = conn.execute(
            "INSERT INTO episodes(source, title, created_at, updated_at) VALUES ('youtube', 'Ep 2', ?, ?)", (now, now)
        ).lastrowid
        q1 = conn.execute(
            "INSERT INTO questions(episode_id, type, tier, prompt, choices, answer_index, answer_text, created_at) "
            "VALUES (?, 'mcq', 'core', 'Q1', '[\"a\",\"b\",\"c\",\"d\"]', 0, 'a', ?)", (ep1, now)
        ).lastrowid
        q2 = conn.execute(
            "INSERT INTO questions(episode_id, type, tier, prompt, choices, answer_index, answer_text, created_at) "
            "VALUES (?, 'mcq', 'core', 'Q2', '[\"a\",\"b\",\"c\",\"d\"]', 0, 'a', ?)", (ep1, now)
        ).lastrowid
        q3 = conn.execute(
            "INSERT INTO questions(episode_id, type, tier, prompt, choices, answer_index, answer_text, created_at) "
            "VALUES (?, 'mcq', 'core', 'Q3', '[\"a\",\"b\",\"c\",\"d\"]', 0, 'a', ?)", (ep2, now)
        ).lastrowid
        rz = conn.execute("INSERT INTO quizzes(kind, created_at) VALUES ('review', ?)", (now,)).lastrowid
        for pos, qid in enumerate((q1, q2, q3)):
            conn.execute("INSERT INTO quiz_items(quiz_id, question_id, position) VALUES (?, ?, ?)", (rz, qid, pos))

    aid = c.post(f"/api/quizzes/{rz}/attempts").json()["attempt_id"]
    # Get q1 right, miss q2 (ep1) and q3 (ep2).
    c.post(f"/api/attempts/{aid}/answer", json={"question_id": q1, "response": 0, "confidence": 2, "time_ms": 1})
    c.post(f"/api/attempts/{aid}/answer", json={"question_id": q2, "response": 1, "confidence": 2, "time_ms": 1})
    c.post(f"/api/attempts/{aid}/answer", json={"question_id": q3, "response": 1, "confidence": 2, "time_ms": 1})
    before = c.post(f"/api/attempts/{aid}/finish").json()
    assert (before["correct"], before["total"], before["score_pct"]) == (1.0, 3, 33.3)

    # Deleting ep1 removes q1 and q2 (and their answers), but finished attempt keeps stored totals.
    assert c.delete(f"/api/episodes/{ep1}").status_code == 200
    after = c.get(f"/api/attempts/{aid}").json()
    assert (after["correct"], after["total"], after["score_pct"]) == (1.0, 3, 33.3)

    # Retaking misses filters out deleted q2 and only includes surviving q3.
    retake = c.post(f"/api/quizzes/{rz}/attempts", json={"only_missed_from": aid}).json()
    assert [q["id"] for q in retake["questions"]] == [q3]
    with tx() as conn:
        stored_qids = conn.execute("SELECT question_ids FROM attempts WHERE id = ?", (retake["attempt_id"],)).fetchone()[0]
    assert stored_qids == f"[{q3}]"

    # If the only remaining missed question is also deleted, retake returns 400 (no empty attempt inserted).
    with tx() as conn:
        conn.execute("DELETE FROM questions WHERE id = ?", (q3,))
    assert c.post(f"/api/quizzes/{rz}/attempts", json={"only_missed_from": aid}).status_code == 400


def test_blank_subject_names_rejected_with_400(app_env):
    c = app_env.client
    assert c.post("/api/subjects", json={"name": "   "}).status_code == 400
    assert c.post("/api/subjects", json={"name": ""}).status_code == 400
    s = c.post("/api/subjects", json={"name": "History"}).json()
    assert c.patch(f"/api/subjects/{s['id']}", json={"name": " \t\n "}).status_code == 400
    assert c.patch(f"/api/subjects/{s['id']}", json={"name": ""}).status_code == 400

    ep = c.post("/api/import/youtube", json={"url": f"https://youtu.be/{VIDEO_ID}", "make_quiz": False}).json()["episode"]
    assert c.patch(f"/api/episodes/{ep['id']}", json={"subject_name": "   "}).status_code == 400
    assert c.patch(f"/api/episodes/{ep['id']}", json={"subject_name": ""}).status_code == 400
    assert c.patch(f"/api/episodes/{ep['id']}", json={"subject_name": "  ", "subject_id": s["id"]}).status_code == 400


def test_retakes_and_same_day_replays_leave_fsrs_alone(app_env):
    c = app_env.client
    quiz = _quiz_for_new_video(c)
    start = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()
    aid, qs = start["attempt_id"], start["questions"]
    mcqs = [q for q in qs if q["type"] == "mcq"]
    short = next(q for q in qs if q["type"] == "short")
    _answer(c, aid, mcqs[0], right=False)
    _answer(c, aid, mcqs[1], right=True)
    _answer(c, aid, short)
    c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": short["id"], "score": 0})
    c.post(f"/api/attempts/{aid}/finish")
    cards = {q["id"]: _card(q["id"]) for q in (mcqs[0], mcqs[1], short)}
    assert all(card["reps"] == 1 for card in cards.values())   # the first quiz is a review

    # "Retake missed": practice only, even for an MCQ or a self-graded short answer.
    retake = c.post(f"/api/quizzes/{quiz['id']}/attempts", json={"only_missed_from": aid}).json()
    assert {q["id"] for q in retake["questions"]} >= {mcqs[0]["id"], short["id"]}
    assert _answer(c, retake["attempt_id"], mcqs[0], right=True)["correct"] is True
    _answer(c, retake["attempt_id"], short)
    c.post(f"/api/attempts/{retake['attempt_id']}/self-grade", json={"question_id": short["id"], "score": 1})
    assert _card(mcqs[0]["id"]) == cards[mcqs[0]["id"]]
    assert _card(short["id"]) == cards[short["id"]]

    # Replaying the whole quiz the same day doesn't review the cards again.
    replay = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()["attempt_id"]
    _answer(c, replay, mcqs[1], right=True)
    assert _card(mcqs[1]["id"]) == cards[mcqs[1]["id"]]

    # A card last reviewed on an earlier day is reviewed again.
    with tx() as conn:
        conn.execute("UPDATE cards SET last_review_at = '2020-01-01T12:00:00Z' WHERE question_id = ?", (mcqs[1]["id"],))
    replay2 = c.post(f"/api/quizzes/{quiz['id']}/attempts").json()["attempt_id"]
    _answer(c, replay2, mcqs[1], right=True)
    assert _card(mcqs[1]["id"])["reps"] == 2


def test_cross_site_writes_are_rejected(app_env, monkeypatch):
    import dataclasses

    from academy import main

    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, public_url="https://academy.example.ts.net:8446"))
    c = app_env.client

    def put(**headers):
        return c.put("/api/settings", json={}, headers=headers).status_code

    # Sec-Fetch-Site is the main check.
    assert put(**{"Sec-Fetch-Site": "same-origin"}) == 200
    assert put(**{"Sec-Fetch-Site": "none"}) == 200  # typed into the address bar / bookmarks
    assert put(**{"Sec-Fetch-Site": "cross-site"}) == 403
    assert put(**{"Sec-Fetch-Site": "same-site", "Origin": "https://academy.example.ts.net:8446"}) == 403
    r = c.post("/api/review/session", json={}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and r.json() == {"detail": "Cross-site requests are not allowed."}
    assert c.delete("/api/episodes/1", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403

    # Without it, Origin must be the public URL or the request's own scheme://host.
    assert put(Origin="https://academy.example.ts.net:8446") == 200
    assert put(Origin="https://ACADEMY.example.ts.net:8446") == 200
    assert put(Origin="http://testserver") == 200
    assert put(Origin="https://evil.example") == 403
    assert put(Origin="https://academy.example.ts.net") == 403  # wrong port
    assert put(Origin="null") == 403

    # No browser headers at all (curl, scripts): allowed. Reads are never blocked.
    assert put() == 200
    assert c.get("/api/settings", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200
    assert c.post("/not-api", headers={"Sec-Fetch-Site": "cross-site"}).status_code != 403


def test_origin_normalisation():
    from academy.main import _origin_of

    assert _origin_of("https://Host.example:443/x") == "https://host.example"
    assert _origin_of("http://host:8980") == "http://host:8980"
    assert _origin_of("http://[::1]:8980") == "http://[::1]:8980"
    assert _origin_of("null") is None and _origin_of("ftp://x") is None


def test_open_attempt_drops_questions_deleted_mid_session(app_env):
    c = app_env.client
    now = "2026-01-01T00:00:00Z"
    with tx() as conn:
        eps = [conn.execute("INSERT INTO episodes(source, title, created_at, updated_at) VALUES ('youtube', ?, ?, ?)",
                            (f"Ep {i}", now, now)).lastrowid for i in (1, 2)]
        qids = []
        for ep, kind in ((eps[0], "mcq"), (eps[1], "mcq"), (eps[1], "short")):
            qids.append(conn.execute(
                "INSERT INTO questions(episode_id, type, tier, prompt, choices, answer_index, answer_text, created_at) "
                "VALUES (?, ?, 'core', 'Q', '[\"a\",\"b\",\"c\",\"d\"]', 0, 'a', ?)", (ep, kind, now)).lastrowid)
        rz = conn.execute("INSERT INTO quizzes(kind, created_at) VALUES ('review', ?)", (now,)).lastrowid
        for pos, qid in enumerate(qids):
            conn.execute("INSERT INTO quiz_items(quiz_id, question_id, position) VALUES (?, ?, ?)", (rz, qid, pos))
    q1, q2, q3 = qids
    aid = c.post(f"/api/quizzes/{rz}/attempts").json()["attempt_id"]
    c.post(f"/api/attempts/{aid}/answer", json={"question_id": q1, "response": 0, "confidence": 2, "time_ms": 1})
    c.post(f"/api/attempts/{aid}/answer", json={"question_id": q3, "response": "x", "confidence": 2, "time_ms": 1})

    # Ep 2 is deleted while the session is open: q2 (unanswered) and q3 (awaiting a grade) are gone.
    assert c.delete(f"/api/episodes/{eps[1]}").status_code == 200
    live = c.get(f"/api/attempts/{aid}").json()
    assert (live["correct"], live["total"], live["score_pct"]) == (1, 1, 100.0)
    # The player gets a 404 for the gone questions (and skips them), never a stuck 400.
    gone = c.post(f"/api/attempts/{aid}/answer", json={"question_id": q2, "response": 0, "confidence": 2, "time_ms": 1})
    assert gone.status_code == 404
    assert c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": q3, "score": 1}).status_code == 404
    assert c.post(f"/api/attempts/{aid}/self-grade", json={"question_id": q1, "score": 1}).status_code == 400
    done = c.post(f"/api/attempts/{aid}/finish").json()
    assert (done["correct"], done["total"], done["score_pct"]) == (1, 1, 100.0)


def test_settings_never_return_the_api_key(app_env, monkeypatch):
    import dataclasses

    from academy.ai import provider

    monkeypatch.setattr(provider, "settings", dataclasses.replace(provider.settings, anthropic_api_key=""))
    c = app_env.client
    secret = "sk-ant-test-0123456789abcdef"
    put = c.put("/api/settings", json={"anthropic_api_key": f"  {secret}  "})
    got = c.get("/api/settings")
    for r in (put, got):
        assert r.status_code == 200 and secret not in r.text
        assert r.json()["anthropic_api_key_set"] is True and "anthropic_api_key" not in r.json()
    cleared = c.put("/api/settings", json={"anthropic_api_key": ""}).json()
    assert cleared["anthropic_api_key_set"] is False


def test_a_foreign_host_name_gets_nothing(app_env, monkeypatch):
    """DNS rebinding: a site can point its own name at this server. The browser then sends
    Sec-Fetch-Site: same-origin and lets the page read answers; only Host gives it away."""
    import dataclasses

    from academy import main

    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, public_url="https://academy.example.org"))
    c = app_env.client

    def status(host):
        headers = {"Host": host, "Sec-Fetch-Site": "same-origin"}
        read = c.get("/api/settings", headers=headers).status_code
        assert c.put("/api/settings", json={}, headers=headers).status_code == read
        return read

    for host in ("evil.example", "evil.example:8980", "127.0.0.1.evil.example", "evilts.net", "evil.example.", ""):
        assert status(host) == 403, host
    for host in ("127.0.0.1:8980", "localhost:5173", "[::1]:8980", "100.101.102.103:8980", "server",
                 "server.tail1234.ts.net:8446", "server.local", "academy.example.org"):
        assert status(host) == 200, host
