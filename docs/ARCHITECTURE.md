# Architecture

Spodify Academy turns podcasts you actually listened to into quizzes, then keeps
the material alive with spaced review. Single user, runs on `birdserv`, reached
over `tailscale serve`.

```
 Spotify Web API ──┐                         ┌── claude -p --model opus  (default, subscription)
 YouTube link ─────┼─► ingest ─► transcript ─┤
 Podcast search ───┘   (RSS tag / YouTube     └── Anthropic API key        (optional)
                        captions / whisper)             │
                                                         ▼
                                     quiz + study guide + subject (JSON)
                                                         │
               SQLite ◄──── FastAPI (/api) ◄─────────────┘
                 │              │
                 │              └── serves frontend/dist (React PWA) at /
                 └── scheduler: daily web-push reminders, periodic Spotify sync
```

One process (`uvicorn academy.main:app`) serves both the API and the built
frontend on **127.0.0.1:8980**. Tailscale serves it on
`https://birdserv.tail746162.ts.net:8446` (HTTPS is required for the service
worker, web push, and the Spotify redirect URI).

## Layout

```
backend/
  pyproject.toml            uv project, package `academy`
  academy/
    main.py                 FastAPI app factory, router mounting, static SPA, lifespan (scheduler)
    config.py               Settings from env / .env (see docs/SETUP.md)
    db.py                   sqlite3 connection helper, schema + migrations, row helpers
    schema.sql              DDL
    api/                    routers: home, episodes, quizzes, review, subjects, stats, settings, push, spotify, jobs, search
    jobs.py                 background job runner (thread pool) + job table progress updates
    pipeline.py             "make a quiz for episode X": transcript → AI → persist
    ai/
      provider.py           AIProvider protocol; ClaudeCLIProvider (default), AnthropicAPIProvider
      prompts.py            system prompt + output JSON schema for quiz generation
      quizgen.py            builds transcript prompt, calls provider, validates output
    srs.py                  FSRS scheduling (py-fsrs), answer → rating mapping
    grades.py               episode/subject scores, letter grades, streaks
    push.py                 VAPID keys + pywebpush send
    scheduler.py            asyncio loop: daily reminder, spotify resync
    spotify.py              OAuth (auth-code flow), token refresh, listening history     [ingest]
    youtube.py              URL parsing, metadata (yt-dlp), search                       [ingest]
    podcasts.py             iTunes search, RSS feed parsing, episode matching            [ingest]
    transcripts/            find_transcript(): rss tag → youtube captions → whisper      [ingest]
  tests/
frontend/                   React 18 + Vite + TypeScript PWA (see docs/DESIGN.md)
docs/                       this folder
data/                       (gitignored) academy.db, transcripts cache, vapid keys, cli-cwd/
deploy/                     systemd user unit, tailscale serve notes
```

## Ingest interfaces (the contract between ingest and core)

```python
# academy/transcripts/__init__.py
@dataclass
class Segment:
    start: float            # seconds
    text: str

@dataclass
class Transcript:
    source: str             # "rss" | "youtube" | "whisper"
    language: str | None
    segments: list[Segment]
    meta: dict              # e.g. {"youtube_id": ..., "url": ..., "match_score": ...}
    @property
    def text(self) -> str: ...
    def timestamped(self, every_s: int = 30) -> str: ...   # "[12:30] ..." lines, for prompts
    def word_count(self) -> int: ...

@dataclass
class EpisodeQuery:
    title: str
    show_name: str | None = None
    duration_s: int | None = None
    release_date: str | None = None     # YYYY-MM-DD
    description: str | None = None
    youtube_id: str | None = None       # known YouTube video → use it directly
    rss_feed_url: str | None = None
    rss_guid: str | None = None
    audio_url: str | None = None

class TranscriptNotFound(Exception): ...

def find_transcript(q: EpisodeQuery, progress: Callable[[str], None] | None = None) -> Transcript

# academy/youtube.py
def parse_video_id(url_or_id: str) -> str | None
def video_metadata(video_id: str) -> dict     # title, channel, duration_s, upload_date(YYYY-MM-DD), thumbnail, description, url
def search_videos(query: str, limit: int = 5) -> list[dict]   # same keys

# academy/podcasts.py
def search_podcasts(term: str, limit: int = 10) -> list[dict]  # itunes_id, title, publisher, image_url, feed_url
def feed_episodes(feed_url: str, limit: int = 50) -> list[dict]  # guid, title, description, release_date, duration_s, audio_url, image_url, transcript_urls
def find_feed_for_show(show_name: str, publisher: str | None = None) -> str | None

# academy/spotify.py
class SpotifyAuthError(Exception): ...
def authorize_url(state: str) -> str
def exchange_code(code: str) -> dict          # token dict, persisted via db settings
def get_valid_token() -> str                  # refreshes when needed
def current_user() -> dict                    # display_name, id, image_url
def listening_history(limit: int = 50) -> list[dict]
    # Spotify episodes the user listened to (fully played or in progress), newest first:
    # spotify_id, title, show_name, show_id, publisher, description, image_url, duration_ms,
    # release_date, resume_ms, fully_played, url
```

All ingest functions are synchronous (called from job threads).

## Data model (SQLite)

See `backend/academy/schema.sql` for the DDL. Key tables:

| table | purpose |
|---|---|
| `settings(key, value)` | JSON values: spotify tokens, ai provider/model, reminder time, timezone, vapid keys |
| `subjects` | id, name, color, created_at — every episode lives in exactly one subject |
| `episodes` | id, source (`spotify`/`youtube`/`rss`), external ids, title, show_name, image_url, duration_s, release_date, listened (`played`/`in_progress`/`unknown`), subject_id, topics (JSON), guide (JSON: summary, key_ideas, glossary, takeaways) |
| `transcripts` | episode_id, source, language, segments (JSON), word_count |
| `quizzes` | id, episode_id (null for review), kind (`episode`/`review`/`retake`), status, model, created_at |
| `questions` | id, episode_id, origin_quiz_id, type (`mcq`/`short`), tier (`core`/`detail`/`deep`), concept, prompt, choices (JSON), answer_index, answer_text, key_points (JSON), explanation, quote, timestamp_s |
| `quiz_items` | quiz_id, question_id, position — review quizzes reuse existing questions |
| `attempts` | id, quiz_id, started_at, finished_at, correct, total, score_pct |
| `answers` | attempt_id, question_id, response, score (0, 0.5, 1), confidence (1–3), time_ms |
| `cards` | question_id PK, FSRS card JSON, due_at, reps, lapses, last_review_at |
| `jobs` | id, kind, episode_id, quiz_id, status, stage, progress, message, error |
| `push_subscriptions` | endpoint, keys (JSON) |

## Quiz generation

One structured-output call per quiz. The prompt carries the whole timestamped
transcript (250 min ≈ 55k tokens — fits Opus's context comfortably), episode
metadata, the existing subject names (so the model reuses one when it fits), and
the questions already asked for this episode (so retakes produce new ones).

Question count scales with length: `clamp(round(minutes / 8) + 6, 10, 25)`.
Tier mix ≈ 35% `core` (big ideas), 35% `detail` (in-depth, specific things said
once or twice: numbers, names, studies and their findings, mechanisms, examples),
30% `deep` (why/how, applying and connecting ideas). Type mix ≈ 60% `mcq`, 40%
`short` (free recall, self-graded by ticking off its 2–4 key points). MCQ
distractors come from the episode itself (other claims, a number said nearby, the
right finding pinned on the wrong person) and must be as long and specific as
the right answer. Sponsor reads and ad segments are never quizzed. Each question
carries an explanation, a verbatim supporting quote and a timestamp; after
generation the quote is looked up in the transcript and `timestamp_s` is pinned
to the segment that contains it (the model only sees ~30 s markers).

For a Spotify episode that is `in_progress`, only the part heard is quizzed: the
transcript is cut at `resume_s` and the prompt says so (the question count then
scales with the minutes heard). Under 5 minutes heard, the job fails with a
"listen a bit further" message.

The `claude` CLI runs from `data/cli-cwd/` (empty dir, no CLAUDE.md) with
`--model opus --output-format json --json-schema ... --allowed-tools "" --strict-mcp-config`.
The structured result is in the envelope's `structured_output` field.

## Learning loop

See `docs/LEARNING_SCIENCE.md` for the evidence. In short: quiz → immediate
elaborated feedback → every question becomes an FSRS card → the daily review
mixes due cards across subjects, lowest retrievability first → misses are
re-asked at the end of each session → grades per subject.

FSRS (`srs.py`): `desired_retention 0.9`, no same-day learning or relearning
steps, `maximum_interval 365` days. Rating: wrong → Again; half-right short
answer or a correct guess (confidence 1) → Hard; correct with confidence 2, or an
MCQ at confidence 3 → Good; Easy only for a fully correct short answer at
confidence 3. Only the first answer to a question in an attempt is a review;
re-asks are stored beside it (`answers.repeat_*`) and never change the score or
the card. Suspended cards (`cards.suspended`) are never due.

Reminders (`scheduler.py`): at most one push a day at `reminder_time`. Skipped
when the user already studied today and nothing is due. The message names the
due count, about `0.3 min × due` and a show (the one with the most due cards, or
an episode the Spotify sync saw finished, which is folded into this push rather
than sent on its own). Six wordings rotate. After 3 ignored pushes in a row (no
study that day after the push) it only sends every other day, until the user
studies again.
