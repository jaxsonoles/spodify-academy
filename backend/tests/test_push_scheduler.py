"""Web-push resilience, VAPID key permissions, startup contact warning, and scheduler atomicity."""

from __future__ import annotations

import ipaddress
import logging
import stat
import types
from datetime import UTC, datetime

import pytest
import requests
from fastapi.testclient import TestClient
from pywebpush import WebPushException

from academy import jobs, netsafe, push, scheduler
from academy.db import get_setting, now_iso, set_setting, tx


def test_vapid_key_created_with_0600_mode(fresh_db, tmp_path, monkeypatch):
    key_path = tmp_path / "vapid_private.pem"
    monkeypatch.setattr(push, "_key_path", lambda: key_path)
    pub = push.public_key()
    assert len(pub) == 87
    mode = stat.S_IMODE(key_path.stat().st_mode)
    assert mode == 0o600
    assert not key_path.with_suffix(".pem.tmp").exists()


def test_send_all_isolates_per_subscription_failures(fresh_db, monkeypatch):
    orig_resolve = netsafe.resolve_host
    monkeypatch.setattr(
        netsafe,
        "resolve_host",
        lambda host, port: [ipaddress.ip_address("93.184.216.34")] if host.endswith(".example") else orig_resolve(host, port),
    )
    now = now_iso()
    with tx() as conn:
        # 1. Corrupt JSON keys (ValueError)
        conn.execute("INSERT INTO push_subscriptions VALUES (?, ?, ?)", ("https://badjson.example/1", "{not-json", now))
        # 2. Unsafe stored endpoint (UnsafeURLError)
        conn.execute("INSERT INTO push_subscriptions VALUES (?, ?, ?)", ("https://127.0.0.1/2", '{"p256dh":"a","auth":"b"}', now))
        # 3. Network error (requests.RequestException)
        conn.execute("INSERT INTO push_subscriptions VALUES (?, ?, ?)", ("https://timeout.example/3", '{"p256dh":"a","auth":"b"}', now))
        # 4. Gone subscription (410 WebPushException → removed)
        conn.execute("INSERT INTO push_subscriptions VALUES (?, ?, ?)", ("https://gone.example/4", '{"p256dh":"a","auth":"b"}', now))
        # 5. Healthy subscription → must still receive the push
        conn.execute("INSERT INTO push_subscriptions VALUES (?, ?, ?)", ("https://good.example/5", '{"p256dh":"a","auth":"b"}', now))

    delivered: list[str] = []

    def fake_webpush(info, **kw):
        ep = info["endpoint"]
        if "timeout" in ep:
            raise requests.Timeout("timed out")
        if "gone" in ep:
            raise WebPushException("gone", response=types.SimpleNamespace(status_code=410))
        delivered.append(ep)

    monkeypatch.setattr(push, "webpush", fake_webpush)
    sent = push.send_all("Hi", "Body")
    assert sent == 1
    assert delivered == ["https://good.example/5"]
    with tx() as conn:
        remaining = {r[0] for r in conn.execute("SELECT endpoint FROM push_subscriptions")}
    assert "https://gone.example/4" not in remaining
    assert "https://good.example/5" in remaining


def test_startup_warns_about_localhost_contact_email(fresh_db, caplog, monkeypatch):
    import dataclasses

    from academy import main
    from academy.main import create_app

    monkeypatch.setattr(main, "settings", dataclasses.replace(main.settings, contact_email="mailto:admin@localhost"))
    with caplog.at_level(logging.WARNING, logger="academy"):
        with TestClient(create_app()):
            pass
    assert any("ACADEMY_CONTACT_EMAIL" in r.message and "localhost" in r.message for r in caplog.records)


def test_reminder_only_marks_sent_when_a_push_succeeds_and_uses_now(fresh_db, monkeypatch):
    set_setting("timezone", "UTC")
    set_setting("reminder_time", "19:30")
    # Seed a fresh episode waiting to be announced.
    with tx() as conn:
        eid = conn.execute(
            "INSERT INTO episodes(source, title, show_name, created_at, updated_at) "
            "VALUES ('spotify', 'Fresh Ep', 'Show', '2026-05-01T00:00:00Z', '2026-05-01T00:00:00Z')"
        ).lastrowid
    set_setting("fresh_episode_ids", [eid])

    # Send fails (returns 0): neither reminder_last_date nor fresh_episode_ids should be wiped.
    monkeypatch.setattr(scheduler.push, "send_all", lambda *a, **kw: 0)
    t = datetime(2026, 5, 1, 20, 0, tzinfo=UTC)
    assert scheduler.maybe_send_reminder(t) is False
    assert get_setting("reminder_last_date") is None
    assert get_setting("fresh_episode_ids") == [eid]

    # Disabled reminders must suppress fresh-episode pushes too.
    set_setting("reminder_enabled", False)
    calls = []
    monkeypatch.setattr(scheduler.push, "send_all", lambda *a, **kw: calls.append(a) or 1)
    assert scheduler.maybe_send_reminder(t) is False
    assert calls == []
    assert get_setting("fresh_episode_ids") == [eid]

    # Re-enable: now push succeeds, marks today done, and clears fresh_episode_ids.
    set_setting("reminder_enabled", True)
    assert scheduler.maybe_send_reminder(t) is True
    assert get_setting("reminder_last_date") == "2026-05-01"
    assert get_setting("fresh_episode_ids") is None

    # Verify grades.streak receives `now` (historical streak on 2024-03-10 triggers streak copy).
    set_setting("reminder_last_date", None)
    set_setting("reminder_state", None)
    with tx() as conn:
        qid = conn.execute(
            "INSERT INTO questions(episode_id, type, tier, prompt, answer_text, created_at) "
            "VALUES (?, 'mcq', 'core', 'p', 'a', '2024-03-08T00:00:00Z')",
            (eid,),
        ).lastrowid
        zid = conn.execute("INSERT INTO quizzes(episode_id, kind, created_at) VALUES (?, 'episode', '2024-03-08T00:00:00Z')", (eid,)).lastrowid
        aid = conn.execute("INSERT INTO attempts(quiz_id, question_ids, started_at) VALUES (?, ?, '2024-03-08T00:00:00Z')", (zid, f"[{qid}]")).lastrowid
        conn.execute(
            "INSERT INTO answers(attempt_id, question_id, response, score, confidence, answered_at) "
            "VALUES (?, ?, '0', 1, 2, '2024-03-09T12:00:00Z')",
            (aid, qid),
        )
    calls.clear()
    assert scheduler.maybe_send_reminder(datetime(2024, 3, 10, 20, 0, tzinfo=UTC)) is True
    assert "1-day streak" in calls[-1][1]


def test_maybe_sync_spotify_skips_timestamp_when_job_active_and_creates_atomically(fresh_db, monkeypatch):
    set_setting("spotify_token", {"access_token": "AT", "refresh_token": "RT", "expires_at": 9999999999})
    # Pre-seed an active sync job.
    active_id = jobs.create_job("sync", message="Already running")
    t = datetime(2026, 5, 1, 12, 0, tzinfo=UTC)
    ran = []
    monkeypatch.setattr(scheduler.jobs, "run", lambda jid, fn: ran.append(jid))

    scheduler.maybe_sync_spotify(t)
    assert ran == []
    assert get_setting("spotify_last_auto_sync") is None

    # Second atomic check returns the existing job without inserting another.
    jid, created = jobs.create_job_if_inactive("sync")
    assert jid == active_id and created is False

    # Once finished, maybe_sync_spotify creates a job and records spotify_last_auto_sync.
    jobs.update_job(active_id, status="done")
    scheduler.maybe_sync_spotify(t)
    assert len(ran) == 1 and ran[0] != active_id
    assert get_setting("spotify_last_auto_sync") == "2026-05-01T12:00:00Z"
