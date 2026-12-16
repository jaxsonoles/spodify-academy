<img src="assets/icon.svg" width="64" height="64" alt="">

# Spodify Academy

Quizzes and spaced review built from the podcasts you actually listen to.
Pick an episode from your Spotify history, paste a YouTube podcast link, or
search any podcast. The app finds the transcript, has Claude (Opus, on your
subscription) write a quiz covering the big ideas *and* the details mentioned
once or twice, grades you, files the episode under a subject, and brings the
questions back on a spaced-repetition schedule so they stick.

![Home, episode, question, feedback and results on iPhone](docs/screenshots/overview.png)

## What it does

- **Your listening, not a catalogue.** Spotify listening history (episodes you
  finished or are partway through), YouTube links, or podcast search. Nothing is
  quizzed until you pick it.
- **Transcripts, found automatically.** The publisher's RSS transcript →
  YouTube captions → local Whisper transcription as a last resort.
- **Questions in three tiers.** *Big ideas*, *details* (the number, the study,
  the anecdote mentioned once) and *deep dives* (apply it, connect it). Each comes
  with an explanation and the exact quote and timestamp from the episode.
- **Built on learning science.** Retrieval practice, free-recall short answers,
  confidence ratings, misses re-asked at the end of a session, FSRS spaced review,
  and a study guide that stays locked until you've tested yourself first.
  See [docs/LEARNING_SCIENCE.md](docs/LEARNING_SCIENCE.md).
- **Grades per subject.** Every episode lives in a subject (Neuroscience,
  History, …) with a letter grade, retention, score history and an activity heatmap.
- **Daily reminder.** One web push a day at your chosen time, only when there's
  something to review.
- **Looks like Spotify.** Dark, dense, artwork-first, and built mobile-first as an
  installable PWA.

## Status

Running on `birdserv` at **https://birdserv.tail746162.ts.net:8446** (tailnet only).
YouTube and podcast search work now. Spotify needs your app keys: see
[docs/SETUP.md](docs/SETUP.md#adding-your-keys-the-only-manual-step).

## Docs

| doc | what |
|---|---|
| [SETUP](docs/SETUP.md) | running, deploying, adding keys, notifications on iPhone |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | modules, data model, quiz generation |
| [API](docs/API.md) | backend ↔ frontend contract |
| [LEARNING_SCIENCE](docs/LEARNING_SCIENCE.md) | the evidence and how each feature uses it |
| [DATA_SOURCES](docs/DATA_SOURCES.md) | Spotify API limits, transcript lookup |
| [DESIGN](docs/DESIGN.md) | design tokens and components |
| [QUALITY_REPORT](docs/QUALITY_REPORT.md) | real-podcast quiz generation results |

Stack: FastAPI + SQLite (Python 3.14, `uv`) · React 18 + Vite + TypeScript PWA ·
`claude` CLI (Opus) · FSRS · faster-whisper.
