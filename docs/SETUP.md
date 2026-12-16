# Setup & operations

## Where it runs

| what | value |
|---|---|
| process | systemd **user** unit `spodify-academy` (`deploy/spodify-academy.service`) |
| local address | `http://127.0.0.1:8980` (API + built frontend, one process) |
| tailnet URL | `https://birdserv.tail746162.ts.net:8446` (tailnet only, via `tailscale serve`) |
| data | `data/` at the repo root (gitignored): `academy.db`, `transcripts/`, `models/` (whisper), `vapid/`, `cli-cwd/` |
| AI | `claude -p --model opus` on the subscription login (no API key needed) |

## Day-to-day

```bash
systemctl --user status spodify-academy
journalctl --user -u spodify-academy -f          # logs
systemctl --user restart spodify-academy         # after pulling changes

# rebuild the frontend after UI changes (the backend serves frontend/dist)
cd frontend && npm install && npm run build
```

## Adding your keys (the only manual step)

1. **Spotify** — create an app at <https://developer.spotify.com/dashboard>
   (the owning account needs Premium). Redirect URI, exactly:
   `https://birdserv.tail746162.ts.net:8446/api/spotify/callback`.
   Full walkthrough and API caveats: `docs/DATA_SOURCES.md` → "Spotify".
2. Copy `.env.example` to `.env` at the repo root and fill in:
   ```
   SPOTIFY_CLIENT_ID=...
   SPOTIFY_CLIENT_SECRET=...
   ```
3. `systemctl --user restart spodify-academy`, open the app → Profile → Settings →
   **Connect Spotify**, then **Sync**.
4. *(Optional)* **Anthropic API key** — only if you want to switch Settings →
   AI provider from "Claude subscription" to "Anthropic API". Put it in `.env` as
   `ANTHROPIC_API_KEY=` or paste it in Settings.

YouTube links and podcast search need no keys at all.

## Notifications (daily study reminder)

Web push needs HTTPS, which `tailscale serve` provides.

* **iPhone:** open the tailnet URL in Safari → Share → **Add to Home Screen**,
  open the app from the Home Screen, then Settings → **Enable notifications**.
  (iOS only allows web push for installed web apps.)
* **Desktop:** Settings → Enable notifications in any modern browser.
* Pick the reminder time and timezone in Settings. One reminder per day at most,
  skipped when you've already studied and nothing is due.

## Install from scratch

```bash
cd ~/.t3/projects/spodify-academy
(cd backend && ~/.local/bin/uv sync)
(cd frontend && npm install && npm run build)
cp deploy/spodify-academy.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now spodify-academy
tailscale serve --bg --https=8446 http://127.0.0.1:8980
```

Remove the tailnet exposure with `tailscale serve --https=8446 off`.

## Development

```bash
cd backend && .venv/bin/python -m pytest -q                       # tests
cd backend && ACADEMY_PORT=8981 ACADEMY_SCHEDULER=0 .venv/bin/python -m academy   # dev API
cd frontend && npm run dev          # http://127.0.0.1:5173, proxies /api → :8980
cd frontend && npm run dev:mock     # UI with fake data, no backend needed
```

Interactive API docs: `/api/docs`.
