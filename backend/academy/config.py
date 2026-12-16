"""Runtime configuration, read once from the environment (and `.env` at the repo root).

Every key is documented in `.env.example`. Nothing here is a secret by default;
Spotify and Anthropic credentials only ever come from the environment.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("ACADEMY_DATA_DIR") or REPO_ROOT / "data"))
    host: str = field(default_factory=lambda: _env("ACADEMY_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(_env("ACADEMY_PORT", "8980")))
    # The URL the browser uses (tailscale serve). Used for the Spotify redirect and push links.
    public_url: str = field(
        default_factory=lambda: _env("ACADEMY_PUBLIC_URL", "https://birdserv.tail746162.ts.net:8446").rstrip("/")
    )
    spotify_client_id: str = field(default_factory=lambda: _env("SPOTIFY_CLIENT_ID"))
    spotify_client_secret: str = field(default_factory=lambda: _env("SPOTIFY_CLIENT_SECRET"))
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    claude_bin: str = field(default_factory=lambda: _env("CLAUDE_BIN") or str(Path.home() / ".local/bin/claude"))
    default_model: str = field(default_factory=lambda: _env("ACADEMY_MODEL", "opus"))
    # VAPID "sub" claim. Apple's push service rejects localhost contacts, so default to the app's own URL.
    contact_email: str = field(default_factory=lambda: _env("ACADEMY_CONTACT_EMAIL"))

    def __post_init__(self) -> None:
        if not self.contact_email:
            object.__setattr__(self, "contact_email", self.public_url)
    # Background reminders + Spotify resync. Tests turn it off ("0").
    scheduler_enabled: bool = field(default_factory=lambda: _env("ACADEMY_SCHEDULER", "1") != "0")

    @property
    def spotify_redirect_uri(self) -> str:
        return _env("SPOTIFY_REDIRECT_URI") or f"{self.public_url}/api/spotify/callback"

    @property
    def spotify_configured(self) -> bool:
        return bool(self.spotify_client_id and self.spotify_client_secret)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "academy.db"


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
