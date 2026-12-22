// Mirrors docs/API.md. Keep in sync with the backend contract.

export type Tier = "core" | "detail" | "deep";
export type QType = "mcq" | "short";
export type Confidence = 1 | 2 | 3;

export interface SubjectRef {
  id: number;
  name: string;
  color: string;
}

export interface Subject extends SubjectRef {
  episode_count: number;
  quiz_count: number;
  avg_score: number | null;
  grade: string | null;
  retention: number | null;
  due_count: number;
  last_studied_at: string | null;
}

export interface EpisodeSummary {
  id: number;
  source: "spotify" | "youtube" | "rss";
  title: string;
  show_name: string | null;
  image_url: string | null;
  duration_s: number | null;
  release_date: string | null;
  listened: "played" | "in_progress" | "unknown";
  subject: SubjectRef | null;
  best_score: number | null;
  last_score: number | null;
  grade: string | null;
  quiz_status: "none" | "generating" | "ready" | "failed";
  active_job_id: number | null;
  url: string | null;
}

export interface Guide {
  summary: string;
  key_ideas: { title: string; detail: string }[];
  glossary: { term: string; definition: string }[];
  takeaways: string[];
}

export interface QuizRef {
  id: number;
  kind: string;
  status: string;
  question_count: number;
  created_at: string;
}

export interface AttemptRef {
  id: number;
  quiz_id: number;
  score_pct: number;
  correct: number;
  total: number;
  finished_at: string;
}

export interface EpisodeDetail extends EpisodeSummary {
  description: string | null;
  topics: string[];
  guide: Guide | null;
  transcript: { source: string; word_count: number } | null;
  quizzes: QuizRef[];
  attempts: AttemptRef[];
  card_stats: { total: number; due: number; retention: number | null };
}

export interface Question {
  id: number;
  type: QType;
  tier: Tier;
  concept: string;
  prompt: string;
  choices: string[] | null;
  episode: { id: number; title: string; image_url: string | null; show_name: string | null };
}

export interface Job {
  id: number;
  kind: "quiz" | "import" | "sync";
  status: "queued" | "running" | "done" | "failed";
  stage: string;
  progress: number;
  message: string;
  episode_id: number | null;
  quiz_id: number | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export interface Home {
  greeting: string;
  streak_days: number;
  studied_today: boolean;
  daily_goal: number;
  done_today: number;
  due_count: number;
  spotify_configured: boolean;
  spotify_connected: boolean;
  recent: EpisodeSummary[];
  continue_learning: EpisodeSummary[];
  subjects: Subject[];
  active_jobs: Job[];
}

export type TierStats = Record<Tier, { correct: number; total: number }>;

export interface Stats {
  streak_days: number;
  longest_streak: number;
  total_answers: number;
  accuracy: number | null;
  by_tier: TierStats;
  calibration: { confidence: Confidence; accuracy: number | null; n: number }[];
  activity: { date: string; answers: number }[];
  score_history: { date: string; score_pct: number; episode_title: string; subject: string | null }[];
}

export interface Settings {
  ai_provider: "claude_cli" | "anthropic_api";
  model: string;
  anthropic_api_key_set: boolean;
  daily_goal: number;
  reminder_enabled: boolean;
  reminder_time: string;
  timezone: string;
  questions_per_quiz: number | null;
  spotify_configured: boolean;
  spotify_connected: boolean;
  spotify_user: { display_name: string; image_url: string | null } | null;
  push_public_key: string;
  whisper_available: boolean;
}

export type SettingsUpdate = Partial<
  Pick<
    Settings,
    "ai_provider" | "model" | "daily_goal" | "reminder_enabled" | "reminder_time" | "timezone" | "questions_per_quiz"
  >
> & { anthropic_api_key?: string };

export interface ImportResult {
  episode: EpisodeSummary;
  job: Job | null;
}

export interface PodcastHit {
  itunes_id: number;
  title: string;
  publisher: string;
  image_url: string;
  feed_url: string;
}

export interface FeedEpisode {
  guid: string;
  title: string;
  release_date: string;
  duration_s: number | null;
  image_url: string | null;
  has_transcript: boolean;
  episode_id: number | null;
}

export interface Transcript {
  source: string;
  segments: { start: number; text: string }[];
}

export interface QuizDetail {
  id: number;
  kind: string;
  status: string;
  episode: EpisodeSummary | null;
  questions: Question[];
}

export interface AttemptStart {
  attempt_id: number;
  questions: Question[];
}

export interface ReviewSession extends AttemptStart {
  quiz_id: number;
}

export interface AnswerResult {
  question_id: number;
  correct: boolean | null;
  score: number | null;
  answer_index: number | null;
  answer_text: string;
  key_points: string[];
  explanation: string;
  quote: string | null;
  timestamp_s: number | null;
  /** True when this question was already answered in the attempt (an end-of-session re-ask): practice only, the score is unchanged. */
  repeat?: boolean;
}

export interface SelfGradeResult {
  ok: true;
  /** The score the server stored (derived from key_points_hit when sent). */
  score: number;
  /** Graded a re-ask: kept for the record, the first answer's score stands. */
  repeat?: boolean;
}

export interface AttemptResult {
  attempt_id: number;
  quiz_id: number;
  score_pct: number;
  correct: number;
  total: number;
  grade: string;
  by_tier: TierStats;
  missed: {
    question_id: number;
    prompt: string;
    answer_text: string;
    explanation: string;
    timestamp_s: number | null;
    repeat_score: number | null;
  }[];
  repeat_fixed: number;
  overconfident: number;
  next_review_at: string | null;
  subject: Subject | null;
  episode: { id: number; title: string; image_url: string | null; show_name: string | null } | null;
  streak_days: number;
}

export interface ReviewSummary {
  due_count: number;
  due_by_subject: { subject: Subject; due: number }[];
  next_due_at: string | null;
  new_cards: number;
}

export interface SubjectDetail extends Subject {
  episodes: EpisodeSummary[];
  score_history: { date: string; score_pct: number }[];
}
