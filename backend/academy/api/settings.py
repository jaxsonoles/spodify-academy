"""GET/PUT /api/settings — user preferences plus read-only integration status."""

from __future__ import annotations

import importlib.util
import re
import shutil
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import push, spotify
from ..ai.provider import MODEL_RE, api_key
from ..config import settings
from ..db import get_setting, set_setting
from ..prefs import pref

router = APIRouter()


def settings_payload() -> dict:
    connected = spotify.is_connected()
    return {
        "ai_provider": pref("ai_provider"),
        "model": pref("model"),
        "anthropic_api_key_set": bool(api_key()),
        "daily_goal": pref("daily_goal"),
        "reminder_enabled": pref("reminder_enabled"),
        "reminder_time": pref("reminder_time"),
        "timezone": pref("timezone"),
        "questions_per_quiz": pref("questions_per_quiz"),
        "spotify_configured": settings.spotify_configured,
        "spotify_connected": connected,
        "spotify_user": get_setting("spotify_user") if connected else None,
        "push_public_key": push.public_key(),
        "whisper_available": whisper_available(),
    }


def whisper_available() -> bool:
    """Ask the ingest layer if it exposes a check; otherwise look for a Whisper install."""
    try:
        from .. import transcripts

        check = getattr(transcripts, "whisper_available", None)
        if callable(check):
            return bool(check())
    except ImportError:
        pass
    return any(importlib.util.find_spec(m) for m in ("faster_whisper", "whisper")) or bool(shutil.which("whisper"))


class SettingsUpdate(BaseModel):
    ai_provider: Literal["claude_cli", "anthropic_api"] | None = None
    model: str | None = Field(default=None, min_length=1, max_length=80)
    anthropic_api_key: str | None = None            # "" clears the stored key
    daily_goal: int | None = Field(default=None, ge=1, le=500)
    reminder_enabled: bool | None = None
    reminder_time: str | None = None
    timezone: str | None = None
    questions_per_quiz: int | None = Field(default=None, ge=3, le=50)   # explicit null = scale with length


@router.get("/settings")
def get_settings() -> dict:
    return settings_payload()


@router.put("/settings")
def put_settings(body: SettingsUpdate) -> dict:
    sent = body.model_fields_set
    if "model" in sent and not MODEL_RE.match(body.model or ""):
        raise HTTPException(400, "model must start with a letter or digit and contain only letters, digits, '.', '_', ':', or '-' (max 80 chars).")
    if "reminder_time" in sent and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", body.reminder_time or ""):
        raise HTTPException(400, "reminder_time must be HH:MM (24-hour).")
    if "timezone" in sent:
        try:
            ZoneInfo(body.timezone or "")
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(400, f"Unknown timezone: {body.timezone}") from None

    for key in sent:
        value = getattr(body, key)
        if key == "anthropic_api_key":
            set_setting(key, (value or "").strip() or None)
        elif key == "questions_per_quiz" or value is not None:
            set_setting(key, value)
    return settings_payload()
