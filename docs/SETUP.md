# Setup and operations

One process serves the API and the built frontend on `http://127.0.0.1:8980`.
I run it on my home server as a systemd user unit and reach it from my phone
over Tailscale. The steps below assume Linux with systemd, but the app itself
is a plain FastAPI process and runs anywhere Python does.

| what | value |
|---|---|
| process | systemd **user** unit `spodify-academy` (`deploy/spodify-academy.service`) |
| local address | `http://127.0.0.1:8980` (API and built frontend, one process) |
| tailnet URL | `https://your-machine.your-tailnet.ts.net:8446` (tailnet only, via `tailscale serve`) |
| data | `data/` at the repo root (gitignored): `academy.db`, `transcripts/`, `models/` (whisper), `vapid/`, `cli-cwd/` |
| AI | `claude -p --model opus` on the subscription login (no API key needed) |

## Prerequisites

- **Python 3.12 or newer** (`backend/pyproject.toml` says `>=3.12`; it's developed
  on 3.14) and [uv](https://docs.astral.sh/uv/). The commands below call uv as
  `~/.local/bin/uv`, where its installer puts it.
- **Node 22** and npm, to build the frontend. yt-dlp also uses `node` (or `deno`)
  as its JavaScript runtime when it downloads YouTube audio for whisper.
- **The `claude` CLI, logged in** with your Claude subscription. Run `claude` once
  interactively to log in. The app looks for it at `~/.local/bin/claude`; set
  `CLAUDE_BIN` in `.env` if yours is elsewhere.
- **ffmpeg** (optional) on `PATH`. Local whisper transcription, the last-resort
  transcript source, needs it. Without it, whisper is reported as unavailable and
  episodes with no RSS or YouTube transcript fail with a readable message.
- **Tailscale** (optional), for HTTPS. Web push, the service worker and the
  Spotify redirect all need HTTPS unless you stay on `127.0.0.1`.

## Install

```bash
git clone <repo-url> spodify-academy
cd spodify-academy
cp .env.example .env                       # every key is optional; see below
(cd backend && ~/.local/bin/uv sync)       # creates backend/.venv
(cd frontend && npm install && npm run build)   # writes frontend/dist
```

`npm run build` runs `tsc --noEmit` and then `vite build`. The backend serves
`frontend/dist` at `/`. Until it exists, every non-API path returns a 404 that
says "Frontend not built".

## Run it

```bash
cd backend && ~/.local/bin/uv run python -m academy
```

Open <http://127.0.0.1:8980>. Interactive API docs are at `/api/docs`.
`ACADEMY_HOST` and `ACADEMY_PORT` in `.env` change the address.

## Run as a systemd user unit

The unit file assumes the repo lives at `~/.t3/projects/spodify-academy`. Edit
`WorkingDirectory` in `deploy/spodify-academy.service` to point at the `backend/`
folder of your clone first.

```bash
mkdir -p ~/.config/systemd/user
cp deploy/spodify-academy.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now spodify-academy
sudo loginctl enable-linger $USER    # keep it running after you log out
```

It's a user unit because `claude` needs the OAuth credentials stored under your
home directory.

Day to day:

```bash
systemctl --user status spodify-academy
journalctl --user -u spodify-academy -f          # logs
systemctl --user restart spodify-academy         # after pulling changes
(cd frontend && npm install && npm run build)    # after UI changes; no restart needed
```

## Expose it with `tailscale serve`

```bash
tailscale serve --bg --https=8446 http://127.0.0.1:8980
```

The app is then at `https://<machine>.<tailnet>.ts.net:8446`, reachable only from
devices on your tailnet. Put that URL in `.env` and restart:

```
ACADEMY_PUBLIC_URL=https://your-machine.your-tailnet.ts.net:8446
```

The Spotify redirect URI and the links in push notifications are built from
`ACADEMY_PUBLIC_URL`. Turn the exposure off with `tailscale serve --https=8446 off`.

## Add your keys

YouTube links and podcast search need no keys. Spotify is the only manual step.

1. **Spotify.** Create an app at <https://developer.spotify.com/dashboard> (the
   account that owns it needs Premium). Register this redirect URI, exactly:
   `${ACADEMY_PUBLIC_URL}/api/spotify/callback`, for example
   `https://your-machine.your-tailnet.ts.net:8446/api/spotify/callback`.
   Without Tailscale, set `ACADEMY_PUBLIC_URL=http://127.0.0.1:8980` and register
   `http://127.0.0.1:8980/api/spotify/callback`; Spotify rejects the name `localhost`.
   `docs/DATA_SOURCES.md` has the full walkthrough and the API caveats, under
   "Spotify".
2. Add the credentials to `.env` at the repo root:
   ```
   SPOTIFY_CLIENT_ID=...
   SPOTIFY_CLIENT_SECRET=...
   ```
3. Run `systemctl --user restart spodify-academy`, open the app, go to Profile,
   then Settings, tap **Connect Spotify**, then **Sync**.
4. *(Optional)* An **Anthropic API key**, only if you want to switch Settings →
   AI provider from "Claude subscription" to "Anthropic API". Put it in `.env` as
   `ANTHROPIC_API_KEY=`, or paste it in Settings, which stores it in the local
   database under `data/`.

## Notifications (daily study reminder)

Web push needs HTTPS, which `tailscale serve` provides.

* **iPhone:** iOS only allows web push for installed web apps, so add the app to
  your Home Screen first. Open the tailnet URL in Safari, tap Share, then
  **Add to Home Screen**. Open the app from the Home Screen and go to Settings,
  then **Enable notifications**.
* **Desktop:** Settings, then **Enable notifications**, in any modern browser.
* Pick the reminder time and timezone in Settings. You get at most one reminder
  a day, and none when you've already studied and nothing is due.

## Development

```bash
cd backend && .venv/bin/python -m pytest -q                       # tests
cd backend && ACADEMY_PORT=8981 ACADEMY_SCHEDULER=0 .venv/bin/python -m academy   # second API next to the live one
cd frontend && npm run dev          # http://127.0.0.1:5173, proxies /api to :8980
cd frontend && npm run dev:mock     # UI with fake data, no backend needed
```

The Vite dev server always proxies `/api` to `127.0.0.1:8980`. To point it at a
backend you're changing, run that backend on the default port (stop the unit
first). The `:8981` instance is for trying the API on its own through
`http://127.0.0.1:8981/api/docs`.
