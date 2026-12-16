-- Spodify Academy schema, version 1. Applied by db.init_db() when PRAGMA user_version = 0.
-- Every statement is idempotent so it can also run against a db that only has `settings`.
-- Timestamps are ISO-8601 UTC strings ("2026-12-16T11:32:23Z"), which sort lexicographically.

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL                        -- JSON
);

CREATE TABLE IF NOT EXISTS subjects (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    color      TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS episodes (
    id           INTEGER PRIMARY KEY,
    source       TEXT NOT NULL CHECK (source IN ('spotify', 'youtube', 'rss')),
    spotify_id   TEXT UNIQUE,
    youtube_id   TEXT,
    rss_feed_url TEXT,
    rss_guid     TEXT,
    audio_url    TEXT,
    title        TEXT NOT NULL,
    show_name    TEXT,
    publisher    TEXT,
    description  TEXT,
    image_url    TEXT,
    url          TEXT,
    duration_s   INTEGER,
    release_date TEXT,                         -- YYYY-MM-DD
    listened     TEXT NOT NULL DEFAULT 'unknown' CHECK (listened IN ('played', 'in_progress', 'unknown')),
    resume_s     INTEGER,
    listened_at  TEXT,                         -- when sync first saw it in the listening history
    subject_id   INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    topics       TEXT,                         -- JSON list of strings
    guide        TEXT,                         -- JSON {summary, key_ideas, glossary, takeaways}
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS episodes_youtube ON episodes(youtube_id) WHERE source = 'youtube';
CREATE UNIQUE INDEX IF NOT EXISTS episodes_rss ON episodes(rss_feed_url, rss_guid) WHERE source = 'rss';
CREATE INDEX IF NOT EXISTS episodes_subject ON episodes(subject_id);

CREATE TABLE IF NOT EXISTS transcripts (
    episode_id INTEGER PRIMARY KEY REFERENCES episodes(id) ON DELETE CASCADE,
    source     TEXT NOT NULL,
    language   TEXT,
    segments   TEXT NOT NULL,                  -- JSON [{start, text}]
    word_count INTEGER NOT NULL,
    meta       TEXT,                           -- JSON
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quizzes (
    id         INTEGER PRIMARY KEY,
    episode_id INTEGER REFERENCES episodes(id) ON DELETE CASCADE,   -- NULL for review sessions
    kind       TEXT NOT NULL CHECK (kind IN ('episode', 'review', 'retake')),
    status     TEXT NOT NULL DEFAULT 'ready',
    model      TEXT,
    focus      TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS quizzes_episode ON quizzes(episode_id);

CREATE TABLE IF NOT EXISTS questions (
    id             INTEGER PRIMARY KEY,
    episode_id     INTEGER NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    origin_quiz_id INTEGER REFERENCES quizzes(id) ON DELETE SET NULL,
    type           TEXT NOT NULL CHECK (type IN ('mcq', 'short')),
    tier           TEXT NOT NULL CHECK (tier IN ('core', 'detail', 'deep')),
    concept        TEXT NOT NULL DEFAULT '',
    prompt         TEXT NOT NULL,
    choices        TEXT,                       -- JSON list (mcq)
    answer_index   INTEGER,                    -- mcq
    answer_text    TEXT NOT NULL,
    key_points     TEXT,                       -- JSON list (short)
    explanation    TEXT NOT NULL DEFAULT '',
    quote          TEXT,
    timestamp_s    INTEGER,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS questions_episode ON questions(episode_id);

CREATE TABLE IF NOT EXISTS quiz_items (
    quiz_id     INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    PRIMARY KEY (quiz_id, question_id)
);

CREATE TABLE IF NOT EXISTS attempts (
    id               INTEGER PRIMARY KEY,
    quiz_id          INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
    question_ids     TEXT NOT NULL,            -- JSON list: the questions this attempt covers, in order
    only_missed_from INTEGER,                  -- set for "retake my misses" attempts (excluded from grades)
    started_at       TEXT NOT NULL,
    finished_at      TEXT,
    correct          REAL,
    total            INTEGER,
    score_pct        REAL
);
CREATE INDEX IF NOT EXISTS attempts_quiz ON attempts(quiz_id);

CREATE TABLE IF NOT EXISTS answers (
    id          INTEGER PRIMARY KEY,
    attempt_id  INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    response    TEXT,
    score       REAL,                          -- 0, 0.5, 1; NULL = short answer awaiting self-grade
    confidence  INTEGER NOT NULL DEFAULT 2,    -- 1..3
    time_ms     INTEGER,
    answered_at TEXT NOT NULL,
    UNIQUE (attempt_id, question_id)
);
CREATE INDEX IF NOT EXISTS answers_question ON answers(question_id);
CREATE INDEX IF NOT EXISTS answers_answered_at ON answers(answered_at);

CREATE TABLE IF NOT EXISTS cards (
    question_id     INTEGER PRIMARY KEY REFERENCES questions(id) ON DELETE CASCADE,
    card            TEXT NOT NULL,             -- fsrs.Card JSON
    due_at          TEXT NOT NULL,
    reps            INTEGER NOT NULL DEFAULT 0,
    lapses          INTEGER NOT NULL DEFAULT 0,
    last_review_at  TEXT,                      -- NULL = never answered ("new" card)
    last_score      REAL,
    last_confidence INTEGER
);
CREATE INDEX IF NOT EXISTS cards_due ON cards(due_at);

CREATE TABLE IF NOT EXISTS jobs (
    id         INTEGER PRIMARY KEY,
    kind       TEXT NOT NULL CHECK (kind IN ('quiz', 'import', 'sync')),
    status     TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    stage      TEXT NOT NULL DEFAULT 'queued',
    progress   INTEGER NOT NULL DEFAULT 0,
    message    TEXT NOT NULL DEFAULT '',
    episode_id INTEGER REFERENCES episodes(id) ON DELETE SET NULL,
    quiz_id    INTEGER REFERENCES quizzes(id) ON DELETE SET NULL,
    error      TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);

CREATE TABLE IF NOT EXISTS push_subscriptions (
    endpoint   TEXT PRIMARY KEY,
    keys       TEXT NOT NULL,                  -- JSON {p256dh, auth}
    created_at TEXT NOT NULL
);
