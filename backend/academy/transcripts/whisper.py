"""Local speech-to-text fallback with faster-whisper (CTranslate2, CPU int8).

Measured on an 8-core box with no GPU: `base.en` transcribes ~14x realtime,
so a 2-hour episode takes ~8–9 minutes; `small.en` is ~3x realtime (~40 min).
The model (~145 MB for base.en) downloads on first use into data/models/.

Audio is decoded by the system ffmpeg into a 16 kHz mono WAV on disk and fed to
the model in 20-minute chunks, so memory stays flat even for 4-hour episodes.

Env (read here, not in config.py):
  ACADEMY_WHISPER=0              disable the fallback entirely
  ACADEMY_WHISPER_MODEL=base.en  any faster-whisper model name
  ACADEMY_WHISPER_THREADS=6      CPU threads
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Callable

import httpx

from .. import netsafe
from ..config import settings
from .models import Segment
from .parse import dedupe_segments, format_timestamp

log = logging.getLogger(__name__)

CHUNK_S = 20 * 60
# Speech runs ~150 words/min. Far below this, the audio is music, ambience or silence:
# not worth quizzing, and not worth transcribing hours of.
MIN_WORDS_PER_MIN = 15
SAMPLE_RATE = 16000
MAX_AUDIO_BYTES = 800_000_000
MAX_YT_AUDIO_BYTES = 600_000_000
MAX_AUDIO_DURATION_S = 5 * 3600
MAX_DOWNLOAD_S = 30 * 60
_model = None
_model_name: str | None = None
_transcribe_lock = threading.RLock()


class WhisperUnavailable(Exception):
    """Message is user-readable."""


def model_name() -> str:
    return os.environ.get("ACADEMY_WHISPER_MODEL", "base.en").strip() or "base.en"


def available() -> bool:
    """faster-whisper importable, ffmpeg on PATH, and not disabled by env."""
    if os.environ.get("ACADEMY_WHISPER", "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    if not shutil.which("ffmpeg"):
        return False
    try:
        import faster_whisper  # noqa: F401
    except Exception:
        return False
    return True


def _get_model():
    global _model, _model_name
    with _transcribe_lock:
        name = model_name()
        if _model is None or _model_name != name:
            from faster_whisper import WhisperModel

            threads = int(os.environ.get("ACADEMY_WHISPER_THREADS") or max(2, (os.cpu_count() or 4) - 2))
            root = settings.data_dir / "models"
            root.mkdir(parents=True, exist_ok=True)
            _model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=threads, download_root=str(root))
            _model_name = name
        return _model


def _download_url(url: str, dest: Path, progress: Callable[[str], None]) -> None:
    last_err: Exception | None = None
    for attempt in range(2):
        try:
            with netsafe.safe_stream(
                url,
                timeout=httpx.Timeout(60.0, connect=15.0),
                headers={"User-Agent": "SpodifyAcademy/0.1"},
                max_seconds=MAX_DOWNLOAD_S,
            ) as r:
                r.raise_for_status()
                total = int(r.headers.get("content-length") or 0)
                n, last_report = 0, 0.0
                with open(dest, "wb") as f:
                    for chunk in r.iter_bytes(1 << 16):
                        f.write(chunk)
                        n += len(chunk)
                        if n > MAX_AUDIO_BYTES:
                            raise WhisperUnavailable("episode audio file is too large to transcribe")
                        if total and time.monotonic() - last_report > 3:
                            progress(f"Downloading audio… {100 * n // total}%")
                            last_report = time.monotonic()
            return
        except netsafe.UnsafeURLError as e:
            raise WhisperUnavailable(f"refused audio URL ({e})") from e
        except WhisperUnavailable:
            raise
        except httpx.HTTPError as e:
            last_err = e
            time.sleep(2)
    raise WhisperUnavailable(f"could not download the episode audio ({last_err})")


def _download_youtube_audio(video_id: str, tmpdir: Path) -> Path:
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadError

    from ..youtube import js_runtimes

    rejected: list[str] = []

    def _match_filter(info, *, incomplete=False):
        dur = info.get("duration")
        if dur and dur > MAX_AUDIO_DURATION_S:
            msg = f"audio is longer than {MAX_AUDIO_DURATION_S // 3600} hours"
            rejected.append(msg)
            return msg
        return None

    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True, "format": "bestaudio/best", "noplaylist": True,
        "js_runtimes": js_runtimes(),
        "max_filesize": MAX_YT_AUDIO_BYTES,
        "match_filter": _match_filter,
        "outtmpl": str(tmpdir / "yt.%(ext)s"), "socket_timeout": 30, "retries": 2,
    }
    try:
        with YoutubeDL(opts) as ydl:
            ydl.download([f"https://www.youtube.com/watch?v={video_id}"])
    except DownloadError as e:
        raise WhisperUnavailable(f"couldn't download the YouTube audio ({str(e).removeprefix('ERROR: ')[:160]})") from e
    if rejected:
        raise WhisperUnavailable(f"YouTube audio refused ({rejected[0]})")
    files = [p for p in tmpdir.iterdir() if p.name.startswith("yt.")]
    if not files:
        raise WhisperUnavailable("YouTube audio could not be downloaded (may exceed the 600 MB size limit)")
    if files[0].stat().st_size > MAX_YT_AUDIO_BYTES:
        files[0].unlink(missing_ok=True)
        raise WhisperUnavailable("YouTube audio file is too large to transcribe")
    return files[0]


def _to_wav(src: Path, dest: Path) -> float:
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-protocol_whitelist", "file", "-i", str(src),
         "-t", str(MAX_AUDIO_DURATION_S + 1), "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(dest)],
        capture_output=True, text=True, timeout=1800,
    )
    if proc.returncode != 0:
        raise WhisperUnavailable(f"could not decode the audio ({proc.stderr.strip()[:200]})")
    with wave.open(str(dest)) as w:
        return w.getnframes() / w.getframerate()


def _check_speech(segments: list[Segment], seconds: float) -> None:
    words = sum(len(s.text.split()) for s in segments)
    minutes = seconds / 60
    if minutes >= 2 and words < MIN_WORDS_PER_MIN * minutes:
        raise WhisperUnavailable(
            f"the audio has almost no speech ({words} words in {minutes:.0f} min). Is it music or ambient sound?"
        )


def transcribe(
    audio_url: str | None = None,
    youtube_id: str | None = None,
    progress: Callable[[str], None] | None = None,
) -> tuple[list[Segment], dict]:
    """Download audio, transcribe it locally → (segments, info{language, model, duration_s, seconds_taken})."""
    import numpy as np

    say = progress or (lambda _m: None)
    if not available():
        raise WhisperUnavailable("local transcription (whisper) is not available on this server")
    if not audio_url and not youtube_id:
        raise WhisperUnavailable("no audio file is available for this episode")
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="academy-whisper-") as td:
        tmp = Path(td)
        say("Downloading episode audio for local transcription")
        if audio_url:
            src = tmp / "audio.bin"
            _download_url(audio_url, src, say)
        else:
            src = _download_youtube_audio(youtube_id, tmp)  # type: ignore[arg-type]
        wav = tmp / "audio.wav"
        total_s = _to_wav(src, wav)
        src.unlink(missing_ok=True)
        if total_s > MAX_AUDIO_DURATION_S:
            raise WhisperUnavailable(
                f"episode audio is too long to transcribe locally ({total_s / 3600:.1f} h; max {MAX_AUDIO_DURATION_S // 3600} h)"
            )
        segments: list[Segment] = []
        language = None
        last_say = 0.0
        with _transcribe_lock:
            say(f"Loading speech model ({model_name()})")
            model = _get_model()
            with wave.open(str(wav)) as w:
                offset = 0.0
                while True:
                    frames = w.readframes(CHUNK_S * SAMPLE_RATE)
                    if not frames:
                        break
                    audio = np.frombuffer(frames, np.int16).astype(np.float32) / 32768.0
                    lang = "en" if model_name().endswith(".en") else None
                    segs, info = model.transcribe(audio, language=lang, beam_size=1, vad_filter=True)
                    language = language or info.language
                    for s in segs:
                        segments.append(Segment(start=offset + s.start, text=s.text.strip()))
                        done = offset + s.end
                        if total_s and time.monotonic() - last_say > 5:
                            last_say = time.monotonic()
                            say(f"Transcribing audio locally… {format_timestamp(done)} of {format_timestamp(total_s)} "
                                f"({min(99, int(100 * done / total_s))}%)")
                    offset += len(audio) / SAMPLE_RATE
                    if total_s > offset + 60:  # more to come: give up early on audio without speech
                        _check_speech(segments, offset)
    segments = dedupe_segments(segments, drop_overlap=False)
    if not segments:
        raise WhisperUnavailable("no speech in the audio. Is it silent or music only?")
    _check_speech(segments, total_s)
    return segments, {
        "language": language,
        "model": model_name(),
        "duration_s": round(total_s),
        "seconds_taken": round(time.monotonic() - t0),
    }
