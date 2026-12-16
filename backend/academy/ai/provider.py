"""Where the structured-output calls go.

The default provider is the `claude` CLI on its subscription login, so the app
never needs an API key. An Anthropic API key is an opt-in alternative
(settings: ai_provider = "anthropic_api").

Both providers take a JSON schema and return the parsed object; callers still
validate the content, because a schema-valid quiz can still be a bad quiz.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from typing import Any, Protocol

from ..config import settings
from ..db import get_setting
from ..prefs import pref

log = logging.getLogger(__name__)

API_MODEL_IDS = {
    "opus": "claude-opus-5-5",
    "sonnet": "claude-sonnet-5-5",
    "haiku": "claude-haiku-5-5",
}
MODEL_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._:-]{0,79}\Z")


class AIError(Exception):
    """A provider call failed. The message is shown to the user as-is."""


def validate_model(model: str) -> str:
    """Validate a model identifier (alphanumeric start; rejects CLI flag injection like '-...')."""
    if not isinstance(model, str) or not MODEL_RE.match(model):
        raise AIError("Invalid model name: must start with a letter or digit and use only letters, digits, '.', '_', ':', '-'.")
    return model


class AIProvider(Protocol):
    name: str
    model: str

    def generate_json(self, system: str, prompt: str, schema: dict, *, timeout_s: int = 900) -> dict: ...


class ClaudeCLIProvider:
    """Runs `claude -p` once per call with structured output.

    - The prompt goes over stdin: transcripts run to hundreds of KB, past what
      is comfortable in argv.
    - cwd is an empty directory and setting sources are disabled, so no
      CLAUDE.md, hooks, or MCP servers from this machine leak into the call.
    - ANTHROPIC_API_KEY is removed from the child's environment so the CLI
      always bills the subscription, never an API key that happens to be set.
    - Structured output needs a second internal turn, so there is no --max-turns.
    """

    name = "claude_cli"

    def __init__(self, model: str, claude_bin: str | None = None):
        self.model = validate_model(model)
        self.claude_bin = claude_bin or settings.claude_bin
        self.cwd = settings.data_dir / "cli-cwd"

    def command(self, system: str, schema: dict) -> list[str]:
        return [
            self.claude_bin, "-p",
            "--model", self.model,
            "--output-format", "json",
            "--json-schema", json.dumps(schema),
            "--system-prompt", system,
            "--tools", "",
            "--allowed-tools", "",
            "--mcp-config", '{"mcpServers":{}}',
            "--strict-mcp-config",
            "--setting-sources", "",
            "--no-session-persistence",
        ]

    def generate_json(self, system: str, prompt: str, schema: dict, *, timeout_s: int = 900) -> dict:
        self.cwd.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "CLAUDECODE")}
        try:
            proc = subprocess.run(
                self.command(system, schema),
                input=prompt, capture_output=True, text=True,
                cwd=self.cwd, env=env, timeout=timeout_s,
            )
        except FileNotFoundError as e:
            raise AIError(f"Claude CLI not found at {self.claude_bin}. Install it or set CLAUDE_BIN.") from e
        except subprocess.TimeoutExpired as e:
            raise AIError(f"Claude took longer than {timeout_s // 60} minutes and was stopped.") from e

        envelope = _parse_envelope(proc.stdout)
        if envelope is None:
            detail = (proc.stderr or proc.stdout or "no output").strip()[-500:]
            raise AIError(f"Claude CLI failed (exit {proc.returncode}): {detail}")
        if envelope.get("is_error"):
            raise AIError(f"Claude CLI error: {str(envelope.get('result') or 'unknown error')[:500]}")
        structured = envelope.get("structured_output")
        if isinstance(structured, dict):
            return structured
        if proc.returncode != 0:
            detail = (str(envelope.get("result") or "") or proc.stderr or proc.stdout or "unknown error").strip()[-500:]
            raise AIError(f"Claude CLI failed (exit {proc.returncode}): {detail}")
        return _parse_json_text(envelope.get("result") or "")


class AnthropicAPIProvider:
    """Anthropic Messages API with JSON structured output (`output_config.format`).

    Opus 5.5 rejects forced tool_choice, so structured output — not a forced
    tool call — is what guarantees the shape. Streaming keeps a long
    generation clear of HTTP timeouts.
    """

    name = "anthropic_api"

    def __init__(self, model: str, api_key: str):
        validated = validate_model(model)
        self.model = API_MODEL_IDS.get(validated, validated)
        self.api_key = api_key

    def generate_json(self, system: str, prompt: str, schema: dict, *, timeout_s: int = 900) -> dict:
        import anthropic

        client = anthropic.Anthropic(api_key=self.api_key, timeout=timeout_s)
        try:
            with client.beta.messages.stream(
                model=self.model,
                max_tokens=64000,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema}},
                # Re-run a safety-classifier refusal on a fallback model instead of failing the quiz.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                message = stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise AIError("The Anthropic API key was rejected. Check it in Settings.") from e
        except anthropic.RateLimitError as e:
            raise AIError("Anthropic API rate limit reached. Try again in a few minutes.") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise AIError(f"Could not reach the Anthropic API: {e}") from e

        if message.stop_reason == "refusal":
            raise AIError("Claude declined to write a quiz for this transcript.")
        if message.stop_reason == "max_tokens":
            raise AIError("The quiz was cut off before it finished. Try fewer questions.")
        text = "".join(b.text for b in message.content if b.type == "text")
        return _parse_json_text(text)


def get_provider() -> AIProvider:
    """The provider chosen in settings. The API is only used when a key exists."""
    model = pref("model")
    if pref("ai_provider") == "anthropic_api":
        key = api_key()
        if key:
            return AnthropicAPIProvider(model, key)
        log.warning("ai_provider is anthropic_api but no key is set; using the Claude CLI")
    return ClaudeCLIProvider(model)


def api_key() -> str:
    return settings.anthropic_api_key or get_setting("anthropic_api_key") or ""


def _parse_envelope(stdout: str) -> dict[str, Any] | None:
    """The CLI prints one JSON result object; tolerate stray lines around it."""
    text = stdout.strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    for line in reversed(text.splitlines()):
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


def _parse_json_text(text: str) -> dict:
    """Parse a JSON object from model text, allowing a ```json fence around it."""
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        body = body.rsplit("```", 1)[0]
    start, end = body.find("{"), body.rfind("}")
    if start == -1 or end <= start:
        raise AIError("Claude's reply did not contain a JSON object.")
    try:
        return json.loads(body[start : end + 1])
    except json.JSONDecodeError as e:
        raise AIError(f"Claude's reply was not valid JSON ({e.msg}).") from e
