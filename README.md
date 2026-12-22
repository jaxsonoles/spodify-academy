<img src="assets/icon.svg" width="64" height="64" alt="">

# Spodify Academy

I listen to a lot of long podcasts and forget most of them within a week. This
app turns the episodes I actually listened to into quizzes, then keeps bringing
the questions back on a spaced-repetition schedule so the material sticks.

You pick an episode (from your Spotify history, a YouTube link, or a podcast
search). The app finds a transcript, has Claude write a quiz from it, grades
you, files the episode under a subject like History or Neuroscience, and tracks
how well you're holding on to each subject over time. It looks and feels like
Spotify because that's where the listening happens.

![Home, an episode, a question, answer feedback and results on an iPhone](docs/screenshots/overview.png)

## How it works

1. **Pick an episode.** Nothing gets quizzed automatically. Spotify doesn't
   expose podcast history directly, so the app rebuilds it from your saved
   episodes and their resume points. You can also paste a YouTube link or search
   any podcast by name.
2. **Find the transcript.** It tries the publisher's own transcript from the RSS
   feed first, then YouTube captions, then transcribes the audio locally with
   faster-whisper if neither exists. A wrong transcript is worse than none, so
   YouTube matches are checked against title, duration, date and episode number,
   and weak matches are rejected. If you only got halfway through an episode,
   the quiz only covers the part you heard.
3. **Write the quiz.** Claude reads the whole transcript and writes 10 to 25
   questions depending on episode length. About a third cover the big ideas, a
   third cover details mentioned once or twice (a number, a study, a story), and
   the rest ask you to apply or connect ideas. Every question comes with an
   explanation and the exact quote and timestamp it came from. Sponsor reads are
   skipped.
4. **Take it, then review it.** Answers are a mix of multiple choice and short
   typed answers that you check against a list of key points. Every question
   goes into a spaced-repetition queue (FSRS), and the home screen tells you how
   many are due today.

By default, quizzes are generated with the `claude` CLI on a Claude
subscription, using Opus. An Anthropic API key also works if you'd rather pay
per use. A 4-hour episode takes about four minutes to turn into a quiz.

## The learning science bit

Before building anything I read up on what actually helps people remember
things, and the features follow from that. The short version:

- Testing yourself beats rereading, so the quiz comes before the study guide.
  The guide stays locked until you've attempted the quiz once.
- Typing an answer from memory works better than recognizing it in a list, so
  40% of questions are short answer. In review, multiple choice options stay
  hidden until you ask for them.
- You rate how sure you were on every answer. Confident mistakes get flagged,
  and lucky guesses don't count as knowing something.
- Questions you miss come back at the end of the same session, but only your
  first answer is graded.
- Reviews are spaced out with FSRS, targeting 90% retention, and mix subjects
  together instead of grouping them.
- There's an optional "write down everything you remember" step before a quiz.

Sources, and how each one maps to a feature, are in
[docs/LEARNING_SCIENCE.md](docs/LEARNING_SCIENCE.md).

## Screenshots

| | |
|---|---|
| ![Answer feedback](docs/screenshots/quiz-feedback-mobile.png) | ![Results](docs/screenshots/results-mobile.png) |
| ![Short answer with key points](docs/screenshots/quiz-short-checklist-mobile.png) | ![Stats](docs/screenshots/stats-mobile.png) |

![Library on desktop](docs/screenshots/library-desktop.png)

Every screen at phone and desktop size is in [docs/screenshots](docs/screenshots).

## Running it

It's a single-user app meant to run on a machine you own, behind
[Tailscale](https://tailscale.com). One Python process serves both the API and
the built frontend.

You'll need Python 3.12 or newer with [uv](https://docs.astral.sh/uv/), Node 22, and the
[Claude Code](https://claude.com/claude-code) CLI logged in with your
subscription.

```bash
git clone https://github.com/jaxsonoles/spodify-academy.git
cd spodify-academy
cp .env.example .env            # everything in it is optional to start
(cd backend && uv sync)
(cd frontend && npm install && npm run build)
cd backend && uv run python -m academy    # serves http://127.0.0.1:8980
```

YouTube links and podcast search work with no keys at all. To connect Spotify,
create an app in the Spotify developer dashboard and add its client ID and
secret to `.env`. Web push reminders need HTTPS, which `tailscale serve` gives
you. On an iPhone you also have to add the app to your Home Screen first.
[docs/SETUP.md](docs/SETUP.md) walks through all of it, including running it as
a systemd user service.

To work on the UI without a backend, `npm run dev:mock` in `frontend/` runs it
against fake data.

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q
cd frontend && npx tsc --noEmit && npm run build
```

The quiz pipeline was also run end to end against real episodes of
Freakonomics, The Rest Is History, Huberman Lab, Lex Fridman and Acquired (a
241-minute episode). [docs/QUALITY_REPORT.md](docs/QUALITY_REPORT.md) has the
results, including the problems it found.

## Known limitations

- Spotify's API has no podcast listening history endpoint, so "history" means
  saved episodes plus anything with a resume point. Spotify also limits new
  personal apps to five users, and the account that owns the app needs Premium.
- On a couple of the test quizzes, the correct multiple-choice answer was the
  longest option more often than chance. The prompt pushes against this and the
  server logs a warning when it happens, but it isn't fully solved.
- Quiz generation uses your Claude subscription's usage, so a busy day of quizzes
  can run into its limits.
- There are no user accounts. Anyone who can reach the server can use it, which
  is why it's meant to sit on a private tailnet.

## Project layout

```
backend/    FastAPI app (package `academy`), SQLite, quiz generation, transcripts, FSRS
frontend/   React 18 + Vite + TypeScript PWA
deploy/     systemd user unit
docs/       setup, architecture, API contract, design, research notes
```

| Doc | What's in it |
|---|---|
| [SETUP](docs/SETUP.md) | Installing, running, keys, notifications |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Modules, data model, how quizzes are generated |
| [API](docs/API.md) | The contract between backend and frontend |
| [LEARNING_SCIENCE](docs/LEARNING_SCIENCE.md) | The research and how each feature uses it |
| [DATA_SOURCES](docs/DATA_SOURCES.md) | Spotify API limits, how transcripts are found |
| [DESIGN](docs/DESIGN.md) | Colors, type and components |
| [QUALITY_REPORT](docs/QUALITY_REPORT.md) | Results from real podcasts |

Spodify Academy isn't affiliated with or endorsed by Spotify. It only uses
Spotify's public Web API.
