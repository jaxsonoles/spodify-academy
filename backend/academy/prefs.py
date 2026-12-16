"""User preferences stored in settings, with their defaults in one place."""

from __future__ import annotations

from typing import Any

from .config import settings
from .db import get_setting

DEFAULTS: dict[str, Any] = {
    "ai_provider": "claude_cli",            # or "anthropic_api"
    "model": settings.default_model,        # "opus" | "sonnet" | "haiku" | full model id
    "daily_goal": 20,                       # questions per day
    "reminder_enabled": True,
    "reminder_time": "19:30",               # local HH:MM
    "timezone": "America/Chicago",
    "questions_per_quiz": None,             # None = scale with episode length
}


def pref(key: str) -> Any:
    value = get_setting(key)
    return DEFAULTS[key] if value is None else value
