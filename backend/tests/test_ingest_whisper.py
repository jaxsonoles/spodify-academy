"""Whisper concurrency serialization, YouTube download limits, and max duration enforcement."""

from __future__ import annotations

import threading
import time
import types
import wave
from pathlib import Path

import pytest

from academy.transcripts import whisper


def _write_wav(path: Path, seconds: float = 1.0) -> float:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(whisper.SAMPLE_RATE)
        w.writeframes(b"\x00\x00" * int(seconds * whisper.SAMPLE_RATE))
    return seconds


def test_whisper_serializes_concurrent_transcribe_calls(monkeypatch):
    monkeypatch.setattr(whisper, "available", lambda: True)
    monkeypatch.setattr(whisper, "_download_url", lambda url, dest, cb: dest.write_bytes(b"fake"))
    monkeypatch.setattr(whisper, "_to_wav", lambda src, dst: _write_wav(dst, 1.0))

    active = 0
    max_active = 0
    guard = threading.Lock()

    class FakeModel:
        def transcribe(self, audio, **kw):
            nonlocal active, max_active
            with guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.08)
            with guard:
                active -= 1
            seg = types.SimpleNamespace(start=0.0, end=1.0, text="hello world speech words here")
            return [seg], types.SimpleNamespace(language="en")

    monkeypatch.setattr(whisper, "_get_model", lambda: FakeModel())

    errors: list[Exception] = []

    def worker():
        try:
            segs, info = whisper.transcribe(audio_url="https://example.com/a.mp3")
            assert segs and info["language"] == "en"
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert max_active == 1


def test_whisper_rejects_audio_over_5_hours(monkeypatch):
    monkeypatch.setattr(whisper, "available", lambda: True)
    monkeypatch.setattr(whisper, "_download_url", lambda url, dest, cb: dest.write_bytes(b"fake"))
    monkeypatch.setattr(whisper, "_to_wav", lambda src, dst: float(whisper.MAX_AUDIO_DURATION_S + 1))

    with pytest.raises(whisper.WhisperUnavailable, match="too long"):
        whisper.transcribe(audio_url="https://example.com/long.mp3")


def test_youtube_audio_download_sets_max_filesize_and_duration_filter(monkeypatch, tmp_path):
    captured: dict = {}

    class FakeYDL:
        def __init__(self, opts):
            captured.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def download(self, urls):
            # Simulate a video rejected by match_filter for being > 5h.
            mf = captured["match_filter"]
            assert mf({"duration": 6 * 3600}) is not None
            assert mf({"duration": 2 * 3600}) is None

    import yt_dlp

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    with pytest.raises(whisper.WhisperUnavailable, match="longer than 5 hours"):
        whisper._download_youtube_audio("dQw4w9WgXcQ", tmp_path)
    assert captured["max_filesize"] == whisper.MAX_YT_AUDIO_BYTES == 600_000_000
