# Spodify Academy — rules for agents

Personal, single-user app: Spotify/YouTube podcasts → transcripts → Claude-made
quizzes → spaced review and grades per subject. Runs on `birdserv` as the systemd
user unit `spodify-academy`, exposed tailnet-only via `tailscale serve` on :8446.

## Read first

- `docs/ARCHITECTURE.md` — modules, data model, ingest interfaces (binding)
- `docs/API.md` — the API contract between backend and frontend (binding; change
  it in the same commit as the code)
- `docs/LEARNING_SCIENCE.md` — why the learning features work the way they do;
  keep its feature map current
- `docs/DATA_SOURCES.md` — Spotify API limits, transcript lookup order
- `docs/DESIGN.md` — Spotify-native design tokens and components
- `docs/SETUP.md` — running, deploying, keys

## Hard rules

- **AI runs on the `claude` CLI subscription by default** (`claude -p --model opus`).
  Never make an API key mandatory. The CLI runs from `data/cli-cwd/` so no
  CLAUDE.md leaks into quiz prompts.
- `data/` is gitignored and holds the user's real library. Never delete it or the DB.
  Tests use a temp `ACADEMY_DATA_DIR` (see `backend/tests/conftest.py`).
- Secrets only in `.env` (gitignored). `.env.example` documents every key.
- A wrong transcript is worse than none: transcript matching must reject weak matches.
- Keep the UI simple and Spotify-native; mobile (iPhone PWA) first.
- Python via `uv` (`~/.local/bin/uv`), tests: `cd backend && .venv/bin/python -m pytest -q`.
  Frontend: `cd frontend && npx tsc --noEmit && npm run build`.
- Restarting the live unit is user-visible; only do it when deploying a change.
