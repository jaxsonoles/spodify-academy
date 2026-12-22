# Spodify Academy: rules for agents

A personal, single-user app. It takes Spotify and YouTube podcasts, finds their
transcripts, has Claude write quizzes from them, and then runs spaced review and
per-subject grades. It runs on a home server as the systemd user unit
`spodify-academy`, reachable only over the tailnet through `tailscale serve` on :8446.

## Read first

- `docs/ARCHITECTURE.md`: modules, data model, ingest interfaces (binding)
- `docs/API.md`: the API contract between backend and frontend (binding; change
  it in the same commit as the code)
- `docs/LEARNING_SCIENCE.md`: why the learning features work the way they do;
  keep its feature map current
- `docs/DATA_SOURCES.md`: Spotify API limits, transcript lookup order
- `docs/DESIGN.md`: Spotify-style design tokens and components
- `docs/SETUP.md`: running, deploying, keys

## Hard rules

- AI runs on the `claude` CLI subscription by default (`claude -p --model opus`).
  Never make an API key mandatory. The CLI runs from `data/cli-cwd/` so no
  CLAUDE.md leaks into quiz prompts.
- `data/` is gitignored and holds the user's real library. Never delete it or the DB.
  Tests use a temp `ACADEMY_DATA_DIR` (see `backend/tests/conftest.py`).
- Secrets live in `.env` (gitignored) or the local settings DB under `data/`
  (gitignored; the Anthropic key can be entered in Settings), never in the repo.
  `.env.example` documents every key.
- A wrong transcript is worse than none, so transcript matching must reject weak matches.
- Keep the UI simple and Spotify-like. Design for mobile (iPhone PWA) first.
- Python goes through `uv` (`~/.local/bin/uv`). Tests: `cd backend && .venv/bin/python -m pytest -q`.
  Frontend: `cd frontend && npx tsc --noEmit && npm run build`.
- Restarting the live unit is visible to the user. Only do it when deploying a change.
