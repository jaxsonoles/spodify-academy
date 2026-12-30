# API contract

All endpoints are JSON under `/api`. Single user, no auth beyond the tailnet.
Errors: non-2xx with `{"detail": "human readable message"}`.
Cross-site writes are refused: a `POST`/`PUT`/`PATCH`/`DELETE` under `/api` gets `403` when
`Sec-Fetch-Site` is present and not `same-origin` or `none`, or, without that header, when `Origin` is
present and is neither `ACADEMY_PUBLIC_URL`'s origin nor the request's own `scheme://host`. Requests
with neither header (curl, scripts) pass.
Any request under `/api` gets `403` when its `Host` is not an IP address, `localhost` or another name
without a dot, a `.local` or `.ts.net` name, or `ACADEMY_PUBLIC_URL`'s host (this stops DNS rebinding).
Timestamps are ISO-8601 UTC strings. Durations are seconds unless named `_ms`.

## Shared types (TypeScript notation)

```ts
type Tier = "core" | "detail" | "deep";
type QType = "mcq" | "short";

interface Subject {
  id: number; name: string; color: string;          // hex, e.g. "#e8115b"
  episode_count: number;
  quiz_count: number;
  avg_score: number | null;                         // 0–100, latest attempt per episode, averaged
  grade: string | null;                             // "A+".."F"
  retention: number | null;                         // 0–100, FSRS retrievability over cards >=1 day since last review or reviewed >=2x (null if none)
  due_count: number;
  last_studied_at: string | null;
}

interface EpisodeSummary {
  id: number;
  source: "spotify" | "youtube" | "rss";
  title: string; show_name: string | null;
  image_url: string | null;
  duration_s: number | null;
  release_date: string | null;                      // YYYY-MM-DD
  listened: "played" | "in_progress" | "unknown";
  subject: { id: number; name: string; color: string } | null;
  best_score: number | null; last_score: number | null; grade: string | null;
  quiz_status: "none" | "generating" | "ready" | "failed";
  active_job_id: number | null;
  url: string | null;                               // open in Spotify / YouTube
}

interface Guide {
  summary: string;                                  // 3–6 sentences
  key_ideas: { title: string; detail: string }[];   // 4–8
  glossary: { term: string; definition: string }[];
  takeaways: string[];                              // actionable / memorable lines
}

interface EpisodeDetail extends EpisodeSummary {
  description: string | null;
  topics: string[];                                 // 3–6 short topic tags (1–3 words, max 40 chars)
  guide: Guide | null;
  transcript: { source: string; word_count: number } | null;
  quizzes: { id: number; kind: string; status: string; question_count: number; created_at: string }[];
  attempts: { id: number; quiz_id: number; score_pct: number; correct: number; total: number; finished_at: string }[];
  card_stats: { total: number; due: number; retention: number | null };
}

interface Question {                                // as sent to the player (no answers)
  id: number; type: QType; tier: Tier; concept: string;
  prompt: string;
  choices: string[] | null;                         // mcq only, 4 options
  episode: { id: number; title: string; image_url: string | null; show_name: string | null };
}

interface Job {
  id: number; kind: "quiz" | "import" | "sync";
  status: "queued" | "running" | "done" | "failed";
  stage: string;                                    // "fetching" | "transcript" | "reading" | "writing" | "saving" | ...
  progress: number;                                 // 0–100
  message: string;                                  // human readable, e.g. "Found YouTube captions (41,203 words)"
  episode_id: number | null; quiz_id: number | null;
  error: string | null;
  created_at: string; updated_at: string;
}
```

## Home & profile

`GET /api/home` →
```ts
{
  greeting: string;                                 // "Good evening"
  streak_days: number; studied_today: boolean;
  daily_goal: number; done_today: number;           // questions answered today vs goal
  due_count: number;                                // review cards due now
  spotify_configured: boolean;                      // client id/secret present in env
  spotify_connected: boolean;
  recent: EpisodeSummary[];                         // recently listened (Spotify) or added, max 12
  continue_learning: EpisodeSummary[];              // quizzed episodes with low score or due cards
  subjects: Subject[];
  active_jobs: Job[];
}
```

`GET /api/stats` →
```ts
{
  streak_days: number; longest_streak: number;
  total_answers: number; accuracy: number | null;   // 0–100
  by_tier: Record<Tier, { correct: number; total: number }>;
  calibration: { confidence: 1 | 2 | 3; accuracy: number | null; n: number }[];
  activity: { date: string; answers: number }[];    // last 84 days, for a heatmap
  score_history: { date: string; score_pct: number; episode_title: string; subject: string | null }[];
}
```

## Settings

`GET /api/settings` / `PUT /api/settings` (partial update) →
```ts
{
  ai_provider: "claude_cli" | "anthropic_api";
  model: string;                                    // "opus" default
  anthropic_api_key_set: boolean;                   // PUT accepts anthropic_api_key: string
  daily_goal: number;                               // questions/day, default 20
  reminder_enabled: boolean; reminder_time: string; // "19:30"
  timezone: string;                                 // IANA, default "America/Chicago"
  questions_per_quiz: number | null;                // null = scale with episode length
  spotify_configured: boolean;                      // client id/secret present in env
  spotify_connected: boolean; spotify_user: { display_name: string; image_url: string | null } | null;
  push_public_key: string;
  whisper_available: boolean;
}
```

## Spotify

- `GET /api/spotify/login` → 302 to Spotify authorize.
- `GET /api/spotify/callback?code&state` → 302 to `/?spotify=connected` (or `?spotify=error`).
- `POST /api/spotify/sync` → `Job` (kind `sync`): pulls listening history into `episodes`.
- `POST /api/spotify/disconnect` → `{ ok: true }`.

## Episodes & adding content

- `GET /api/episodes?filter=all|quizzed|unquizzed&subject_id=&q=` → `EpisodeSummary[]`
- `GET /api/episodes/{id}` → `EpisodeDetail`
- `PATCH /api/episodes/{id}` `{ subject_id?: number, subject_name?: string }` → `EpisodeDetail` (`subject_name` creates the subject if new; blank names return 400)
- `DELETE /api/episodes/{id}` → `{ ok: true }`
- `GET /api/episodes/{id}/transcript` → `{ source: string; segments: { start: number; text: string }[] }`
- `POST /api/episodes/{id}/quiz` `{ question_count?: number, focus?: string }` → `Job`. Fetches the transcript if missing, then generates a quiz (also sets subject/topics/guide on the first run). If a quiz already exists, generates a fresh set avoiding earlier questions. If a quiz job for the episode is already queued or running, returns that job instead of starting another. For a Spotify episode still `in_progress`, only the part before the resume point is quizzed.
- `POST /api/import/youtube` `{ url: string, make_quiz?: boolean (default true) }` → `{ episode: EpisodeSummary, job: Job | null }`
- `GET /api/search/podcasts?q=` → `{ itunes_id: number, title: string, publisher: string, image_url: string, feed_url: string }[]`
- `GET /api/search/episodes?feed_url=` → `{ guid: string, title: string, release_date: string, duration_s: number | null, image_url: string | null, has_transcript: boolean, episode_id: number | null }[]` (`episode_id` is the matching episode already in the library, matched by RSS guid or exact title within the same show)
- `POST /api/import/rss` `{ feed_url: string, guid: string, make_quiz?: boolean }` → `{ episode: EpisodeSummary, job: Job | null }`

## Jobs

- `GET /api/jobs/{id}` → `Job`
- `GET /api/jobs?active=true` → `Job[]`

## Quizzes & attempts

- `GET /api/quizzes/{id}` → `{ id, kind, status, episode: EpisodeSummary | null, questions: Question[] }`
- `POST /api/quizzes/{id}/attempts` → `{ attempt_id: number, questions: Question[] }`
  (body optional `{ only_missed_from?: attempt_id }` to retake just the misses)
- `POST /api/attempts/{id}/answer` `{ question_id, response: string | number, confidence: 1|2|3, time_ms: number }` →
  ```ts
  {
    question_id: number;
    correct: boolean | null;          // null = short answer awaiting self-grade
    score: number | null;             // 1, 0 (mcq) | null until self-graded
    answer_index: number | null;      // mcq correct choice
    answer_text: string;              // model answer / correct choice text
    key_points: string[];             // short answer rubric
    explanation: string;
    quote: string | null; timestamp_s: number | null;
    repeat: boolean;                  // true for a re-ask (see below): practice only
  }
  ```
- `POST /api/attempts/{id}/self-grade` `{ question_id, score?: 0 | 0.5 | 1, key_points_hit?: number[] }` → `{ ok: true, score: number }`.
  When `key_points_hit` (indexes into `key_points`) is sent the server derives the score: all hit → 1, at least half → 0.5, else 0. (Learners over-rate their own free recall; a checklist is more honest than a gut call.) `key_points_hit` wins when both are sent; `score` is for questions without key points. A short answer never self-graded counts as 0 at finish. A non-repeat self-grade on a finished attempt returns `409`. Grading a re-ask returns `{ ok: true, score, repeat: true }` (accepted even after `finish`) and doesn't change the attempt score or FSRS card.
- **Re-asks:** the player re-asks each missed question once more at the end of the session (successive relearning).
  `answer` may therefore be called twice for the same question in one attempt; only the **first** answer counts toward
  the score and the FSRS card. Once a question has a recorded score, a subsequent `answer` call carries `repeat: true` (a repeat call while a short answer still has `score: null` updates the pending first-pass row in place with `repeat: false`). A third call overwrites the stored re-ask; a re-ask is accepted even after `finish`, but a first answer (or updating a pending ungraded short answer) is not: `409`.
- **Deleted questions:** deleting an episode deletes its questions, even ones in an open attempt. `answer` and
  `self-grade` then return `404` for them (the player skips the question), and an unfinished attempt's `correct`/`total`
  count only questions that still exist. A finished attempt keeps the totals stored at `finish`.
- `POST /api/cards/{question_id}/suspend` `{ suspended: boolean }` → `{ ok: true }`. "Don't ask me this again" (bad or trivial question). Suspended cards never appear in review and are left out of every due count and retention figure. `{ suspended: false }` undoes it.
- `POST /api/attempts/{id}/finish` →
  ```ts
  {
    attempt_id: number; quiz_id: number; score_pct: number; correct: number; total: number;
    grade: string;
    by_tier: Record<Tier, { correct: number; total: number }>;
    missed: { question_id: number; prompt: string; answer_text: string; explanation: string; timestamp_s: number | null; repeat_score: number | null }[];
    repeat_fixed: number;             // count of misses answered correctly on the end-of-session re-ask
    overconfident: number;            // high-confidence misses (confidence 3, score 0)
    next_review_at: string | null;    // earliest future due time among this attempt's questions
    subject: Subject | null;          // updated grade
    episode: { id: number; title: string; image_url: string | null; show_name: string | null } | null;
    streak_days: number;
  }
  ```
- `GET /api/attempts/{id}` → same shape as finish.

The first answer to a question in an episode quiz or review session updates that question's FSRS card, unless the card was already reviewed that day (user's timezone). Answers in a "Retake missed" attempt (`only_missed_from`) are practice only and never touch FSRS.

## Review (spaced repetition)

- `GET /api/review/summary` → `{ due_count: number; due_by_subject: { subject: Subject; due: number }[]; next_due_at: string | null; new_cards: number }`
- `POST /api/review/session` `{ limit?: number (default: the daily goal), subject_id?: number }` → `{ quiz_id, attempt_id, questions: Question[] }`. Interleaved across episodes/subjects, ordered by lowest current retrievability (most likely forgotten first). In review the player hides MCQ choices until the learner taps "Show choices" (recall before recognition).

## Subjects

- `GET /api/subjects` → `Subject[]`
- `GET /api/subjects/{id}` → `Subject & { episodes: EpisodeSummary[]; score_history: { date: string; score_pct: number }[] }`
- `POST /api/subjects` `{ name, color? }` → `Subject` (blank names after whitespace normalization return 400)
- `PATCH /api/subjects/{id}` `{ name?, color? }` → `Subject` (blank names return 400)
- `POST /api/subjects/{id}/merge` `{ into_id }` → `{ ok: true }`

## Push notifications

- `POST /api/push/subscribe` `{ endpoint, keys: { p256dh, auth } }` → `{ ok: true }`
- `POST /api/push/unsubscribe` `{ endpoint }` → `{ ok: true }`
- `POST /api/push/test` → `{ sent: number }`
