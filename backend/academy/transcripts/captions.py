"""YouTube captions via youtube-transcript-api (1.x instance API).

Preference: manual English → auto-generated English → manual (any language)
→ auto-generated (any language). Manual tracks are human-edited and carry
punctuation; auto tracks are serviceable but unpunctuated.
"""

from __future__ import annotations

import logging
import time

from .models import Segment
from .parse import dedupe_segments

log = logging.getLogger(__name__)


HTTP_TIMEOUT_S = 30


def _session():
    """requests.Session with a default timeout (youtube-transcript-api sets none)."""
    import requests

    class _TimeoutSession(requests.Session):
        def request(self, *args, **kwargs):
            kwargs.setdefault("timeout", HTTP_TIMEOUT_S)
            return super().request(*args, **kwargs)

    return _TimeoutSession()


class CaptionsUnavailable(Exception):
    """This video has no usable captions (or YouTube refused). Message is user-readable."""


def _pick(transcript_list):
    manual, generated = [], []
    for t in transcript_list:
        (generated if t.is_generated else manual).append(t)

    def english(ts):
        exact = [t for t in ts if t.language_code == "en"]
        return exact or [t for t in ts if t.language_code.lower().startswith("en")]

    for group in (english(manual), english(generated), manual, generated):
        if group:
            return group[0]
    return None


def fetch_captions(video_id: str) -> tuple[list[Segment], dict]:
    """→ (cleaned segments, info{language, is_generated, language_name}). Retries once on network errors."""
    from youtube_transcript_api import (
        AgeRestricted,
        CouldNotRetrieveTranscript,
        InvalidVideoId,
        IpBlocked,
        NoTranscriptFound,
        RequestBlocked,
        TranscriptsDisabled,
        VideoUnavailable,
        YouTubeTranscriptApi,
    )

    permanent = (TranscriptsDisabled, NoTranscriptFound, VideoUnavailable, InvalidVideoId, AgeRestricted)
    last: Exception | None = None
    for attempt in range(2):
        try:
            api = YouTubeTranscriptApi(http_client=_session())
            chosen = _pick(api.list(video_id))
            if chosen is None:
                raise CaptionsUnavailable("this YouTube video has no captions")
            fetched = chosen.fetch()
            raw = [Segment(start=float(s.start), text=s.text) for s in fetched.snippets]
            segs = dedupe_segments(raw)
            if not segs:
                raise CaptionsUnavailable("this YouTube video's captions are empty")
            return segs, {
                "language": chosen.language_code,
                "language_name": chosen.language,
                "is_generated": bool(chosen.is_generated),
            }
        except CaptionsUnavailable:
            raise
        except TranscriptsDisabled as e:
            raise CaptionsUnavailable("captions are disabled for this YouTube video") from e
        except permanent as e:
            raise CaptionsUnavailable(f"no captions available ({type(e).__name__})") from e
        except (RequestBlocked, IpBlocked) as e:
            # Retrying immediately won't help; YouTube blocks for a while.
            raise CaptionsUnavailable("YouTube is temporarily blocking caption requests from this server") from e
        except CouldNotRetrieveTranscript as e:
            last = e
        except Exception as e:  # requests/network errors
            last = e
        if attempt == 0:
            log.info("caption fetch for %s failed (%s), retrying", video_id, last)
            time.sleep(2)
    raise CaptionsUnavailable(f"could not fetch YouTube captions: {type(last).__name__}") from last
