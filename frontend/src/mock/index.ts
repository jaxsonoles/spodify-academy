// In-memory fake of the backend API (docs/API.md) for VITE_MOCK=1 / ?mock=1.
// Self-contained: delete src/mock/ and the dynamic import in api/client.ts to remove it.
import { ApiError } from "../api/client";
import type {
  AnswerResult,
  AttemptResult,
  Confidence,
  EpisodeDetail,
  EpisodeSummary,
  Home,
  Job,
  Question,
  Settings,
  Stats,
  Subject,
  SubjectDetail,
  Tier,
} from "../api/types";
import { coverArt } from "./art";
import {
  daysAgo,
  episodes,
  genericGuide,
  nextQuestionId,
  questions,
  seededActivity,
  subjects,
  transcriptFor,
  type MEpisode,
  type MQuestion,
} from "./data";

interface MQuiz { id: number; episode_id: number | null; kind: "episode" | "review" | "retake"; status: string; created_at: string; question_ids: number[] }
interface MAnswer { question_id: number; response: string | number; score: number | null; confidence: Confidence; repeats?: (string | number)[]; repeat_score?: number | null }
interface MAttempt { id: number; quiz_id: number; started_at: string; finished_at: string | null; question_ids: number[]; answers: MAnswer[]; score_pct?: number; total?: number; correct?: number }
interface MJob extends Job { startedMs: number; durationMs: number; failAt?: number }

const state = {
  spotify_connected: true,
  settings: {
    ai_provider: "claude_cli", model: "opus", anthropic_api_key_set: false, daily_goal: 20, reminder_enabled: true,
    reminder_time: "19:30", timezone: "America/Chicago", questions_per_quiz: null, spotify_configured: true,
    spotify_connected: true, spotify_user: { display_name: "Jaxson", image_url: null },
    push_public_key: "BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U",
    whisper_available: true,
  } as Settings,
  quizzes: [] as MQuiz[],
  attempts: [] as MAttempt[],
  jobs: [] as MJob[],
  due: new Map<number, number>(), // question_id -> due ms
  suspended: new Set<number>(), // question ids: "don't ask me this again"
  ids: { quiz: 1, attempt: 1, job: 1, subject: 10, episode: 100 },
  doneToday: 6,
};

// ---------- seed ----------
for (const epId of [1, 2, 4, 6, 8]) {
  state.quizzes.push({
    id: state.ids.quiz++, episode_id: epId, kind: "episode", status: "ready", created_at: daysAgo(10 - epId),
    question_ids: questions.filter((q) => q.episode_id === epId).map((q) => q.id),
  });
}
const seedAttempt = (epId: number, pct: number, d: number) => {
  const quiz = state.quizzes.find((q) => q.episode_id === epId)!;
  const total = quiz.question_ids.length;
  state.attempts.push({
    id: state.ids.attempt++, quiz_id: quiz.id, started_at: daysAgo(d, 1), finished_at: daysAgo(d), question_ids: quiz.question_ids,
    answers: [], score_pct: pct, total, correct: Math.round((pct / 100) * total),
  });
};
seedAttempt(6, 58, 13); seedAttempt(1, 74, 8); seedAttempt(2, 72, 7); seedAttempt(4, 91, 5);
// Episode 8 has a quiz but no attempt yet: study guide locked, recall-first offered.
seedAttempt(6, 64, 2); seedAttempt(1, 87, 1);
questions.forEach((q, i) => state.due.set(q.id, Date.now() + (i % 2 === 0 ? -36e5 * (i + 1) : 864e5 * ((i % 5) + 1))));
state.jobs.push({
  id: state.ids.job++, kind: "quiz", status: "running", stage: "reading", progress: 0, message: "", episode_id: 7, quiz_id: null,
  error: null, created_at: new Date(Date.now() - 50_000).toISOString(), updated_at: new Date().toISOString(),
  startedMs: Date.now() - 50_000, durationMs: 170_000,
});

// ---------- helpers ----------
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x));
const notFound = (what: string) => new ApiError(404, `${what} not found`);

export function letter(p: number): string {
  const t: [number, string][] = [[97, "A+"], [93, "A"], [90, "A-"], [87, "B+"], [83, "B"], [80, "B-"], [77, "C+"], [73, "C"], [70, "C-"], [60, "D"]];
  return t.find(([m]) => p >= m)?.[1] ?? "F";
}

const finished = () => state.attempts.filter((a) => a.finished_at);
const quizOfEpisode = (epId: number) => state.quizzes.filter((q) => q.episode_id === epId && q.kind === "episode");
const attemptsOfEpisode = (epId: number) => {
  const qids = new Set(quizOfEpisode(epId).map((q) => q.id));
  return finished().filter((a) => qids.has(a.quiz_id)).sort((a, b) => a.finished_at!.localeCompare(b.finished_at!));
};

function tickJob(j: MJob): MJob {
  if (j.status === "done" || j.status === "failed") return j;
  const p = Math.min(1, (Date.now() - j.startedMs) / j.durationMs);
  const ep = episodes.find((e) => e.id === j.episode_id);
  if (j.kind === "sync") {
    Object.assign(j, { status: p < 1 ? "running" : "done", stage: p < 0.5 ? "fetching" : "saving", progress: Math.round(p * 100), message: p < 0.5 ? "Asking Spotify for your recent episodes…" : "Matching 3 new episodes" });
  } else if (p < 0.03) {
    Object.assign(j, { status: "queued", stage: "queued", progress: 1, message: "Waiting for a free worker" });
  } else if (p < 0.22) {
    Object.assign(j, { status: "running", stage: "transcript", progress: Math.round(p * 100), message: p < 0.12 ? "Looking for a transcript (RSS tag, YouTube captions)…" : `Found YouTube captions (${(Math.round((ep?.duration_s ?? 3600) * 2.6)).toLocaleString()} words)` });
  } else if (p < 0.55) {
    Object.assign(j, { status: "running", stage: "reading", progress: Math.round(p * 100), message: "Claude is reading the whole transcript" });
  } else if (p < 0.93) {
    Object.assign(j, { status: "running", stage: "writing", progress: Math.round(p * 100), message: "Writing questions, explanations and the study guide" });
  } else if (p < 1) {
    Object.assign(j, { status: "running", stage: "saving", progress: Math.round(p * 100), message: "Saving your quiz" });
  } else {
    Object.assign(j, { status: "done", stage: "done", progress: 100, message: "Quiz ready" });
  }
  if (j.failAt && p >= j.failAt) Object.assign(j, { status: "failed", error: "No transcript found and Whisper is disabled." });
  j.updated_at = new Date().toISOString();
  if ((j.status as Job["status"]) === "done") completeJob(j);
  return j;
}

function completeJob(j: MJob) {
  if (j.kind === "sync") {
    state.spotify_connected = true;
    return;
  }
  if (j.quiz_id || !j.episode_id) return;
  const ep = episodes.find((e) => e.id === j.episode_id)!;
  ep.quiz_failed = false;
  if (!ep.subject_id) {
    const guess: Record<string, string> = { "Mind Matters Radio": "Neuroscience", "Founders' Table": "Business & Strategy", "Long Game Health": "Health & Fitness", "Deep Past": "History" };
    let s = subjects.find((x) => x.name === guess[ep.show_name]);
    if (!s) {
      s = { id: state.ids.subject++, name: "Technology", color: "#477d95", created_at: new Date().toISOString() };
      subjects.push(s);
    }
    ep.subject_id = s.id;
  }
  if (!ep.guide) ep.guide = genericGuide(ep.title.toLowerCase());
  if (!ep.topics.length) ep.topics = ep.title.toLowerCase().split(" ").filter((w) => w.length > 5).slice(0, 3);
  const fresh = makeQuestions(ep, 8);
  const quiz: MQuiz = { id: state.ids.quiz++, episode_id: ep.id, kind: "episode", status: "ready", created_at: new Date().toISOString(), question_ids: fresh.map((q) => q.id) };
  state.quizzes.push(quiz);
  j.quiz_id = quiz.id;
}

function makeQuestions(ep: MEpisode, n: number): MQuestion[] {
  const existing = questions.filter((q) => q.episode_id === ep.id && !state.quizzes.some((z) => z.question_ids.includes(q.id)));
  const out = existing.slice(0, n);
  const tiers: Tier[] = ["core", "detail", "detail", "deep", "core", "detail", "deep", "core"];
  for (let i = out.length; i < n; i++) {
    const tier = tiers[i % tiers.length];
    const q: MQuestion =
      i % 4 === 3
        ? { id: nextQuestionId(), episode_id: ep.id, type: "short", tier, concept: `Idea ${i + 1}`, prompt: `Explain, in your own words, point ${i + 1} the host made in "${ep.title}".`, choices: null, answer_index: null, answer_text: "The host argues that the mechanism matters more than the headline, and gives a concrete example to show it.", key_points: i % 8 === 7 ? [] /* exercises the three-button self-grade fallback */ : ["Names the mechanism", "Gives the example"], explanation: "This was the central thread of the segment.", quote: "Here's the part most people get wrong.", timestamp_s: 300 * (i + 1) }
        : { id: nextQuestionId(), episode_id: ep.id, type: "mcq", tier, concept: `Claim ${i + 1}`, prompt: `Which statement best matches claim #${i + 1} in "${ep.title}"?`, choices: ["The effect is mostly hype", "It depends on a specific mechanism", "Nobody has studied it", "It only applies to athletes"], answer_index: 1, answer_text: "It depends on a specific mechanism", key_points: [], explanation: "The guest repeatedly ties the effect back to its mechanism.", quote: "The research here is more interesting than the headlines suggest.", timestamp_s: 240 * (i + 1) };
    questions.push(q);
    out.push(q);
    state.due.set(q.id, Date.now() + 864e5);
  }
  return out;
}

function activeJobFor(epId: number) {
  return state.jobs.map(tickJob).find((j) => j.episode_id === epId && (j.status === "queued" || j.status === "running"));
}

function subjectRef(id: number | null) {
  const s = subjects.find((x) => x.id === id);
  return s ? { id: s.id, name: s.name, color: s.color } : null;
}

function summary(ep: MEpisode): EpisodeSummary {
  const atts = attemptsOfEpisode(ep.id);
  const job = activeJobFor(ep.id);
  const last = atts.length ? atts[atts.length - 1].score_pct! : null;
  const best = atts.length ? Math.max(...atts.map((a) => a.score_pct!)) : null;
  const failedJob = state.jobs.some((j) => j.episode_id === ep.id && j.status === "failed");
  return {
    id: ep.id, source: ep.source, title: ep.title, show_name: ep.show_name, image_url: ep.image_url, duration_s: ep.duration_s,
    release_date: ep.release_date, listened: ep.listened, subject: subjectRef(ep.subject_id), best_score: best, last_score: last,
    grade: last === null ? null : letter(last),
    quiz_status: job ? "generating" : quizOfEpisode(ep.id).length ? "ready" : ep.quiz_failed || failedJob ? "failed" : "none",
    active_job_id: job?.id ?? null, url: ep.url,
  };
}

function subjectOut(s: (typeof subjects)[number]): Subject {
  const eps = episodes.filter((e) => e.subject_id === s.id);
  const lasts = eps.map((e) => summary(e).last_score).filter((x): x is number => x !== null);
  const avg = lasts.length ? Math.round(lasts.reduce((a, b) => a + b, 0) / lasts.length) : null;
  const qs = questions.filter((q) => eps.some((e) => e.id === q.episode_id));
  const due = qs.filter(isDue).length;
  const last = eps.flatMap((e) => attemptsOfEpisode(e.id)).map((a) => a.finished_at!).sort().pop() ?? null;
  return {
    id: s.id, name: s.name, color: s.color, episode_count: eps.length, quiz_count: eps.filter((e) => quizOfEpisode(e.id).length).length,
    avg_score: avg, grade: avg === null ? null : letter(avg), retention: avg === null ? null : Math.min(97, avg + 6), due_count: due, last_studied_at: last,
  };
}

// `?nodue=1` (sticky for the tab, `?nodue=0` clears) pretends nothing is due, to see the "All caught up" states.
const noDue = () => {
  try {
    const q = new URLSearchParams(window.location.search).get("nodue");
    if (q === "1") sessionStorage.setItem("academy:mock:nodue", "1");
    if (q === "0") sessionStorage.removeItem("academy:mock:nodue");
    return sessionStorage.getItem("academy:mock:nodue") === "1";
  } catch {
    return false;
  }
};
const isDue = (q: MQuestion) => !noDue() && !state.suspended.has(q.id) && (state.due.get(q.id) ?? Infinity) <= Date.now();
const dueQuestions = () => questions.filter(isDue);

function toQuestion(q: MQuestion): Question {
  const ep = episodes.find((e) => e.id === q.episode_id)!;
  return {
    id: q.id, type: q.type, tier: q.tier, concept: q.concept, prompt: q.prompt, choices: q.choices,
    episode: { id: ep.id, title: ep.title, image_url: ep.image_url, show_name: ep.show_name },
  };
}

function newJob(kind: Job["kind"], episode_id: number | null, durationMs: number, failAt?: number): MJob {
  const now = new Date().toISOString();
  const j: MJob = { id: state.ids.job++, kind, status: "queued", stage: "queued", progress: 0, message: "Queued", episode_id, quiz_id: null, error: null, created_at: now, updated_at: now, startedMs: Date.now(), durationMs, failAt };
  state.jobs.push(j);
  return j;
}
const jobOut = (j: MJob): Job => {
  const { startedMs: _s, durationMs: _d, failAt: _f, ...rest } = tickJob(j);
  return clone(rest);
};

function result(a: MAttempt): AttemptResult {
  const qs = a.question_ids.map((id) => questions.find((q) => q.id === id)!);
  const by_tier: AttemptResult["by_tier"] = { core: { correct: 0, total: 0 }, detail: { correct: 0, total: 0 }, deep: { correct: 0, total: 0 } };
  let sum = 0;
  const missed: AttemptResult["missed"] = [];
  let over = 0;
  for (const q of qs) {
    const ans = a.answers.find((x) => x.question_id === q.id);
    const sc = ans?.score ?? 0;
    sum += sc;
    by_tier[q.tier].total++;
    by_tier[q.tier].correct += sc;
    if (sc < 1) missed.push({ question_id: q.id, prompt: q.prompt, answer_text: q.answer_text, explanation: q.explanation, timestamp_s: q.timestamp_s, repeat_score: ans?.repeat_score ?? null });
    if (ans && ans.confidence === 3 && sc === 0) over++;
  }
  const total = qs.length;
  const pct = a.score_pct ?? (total ? Math.round((sum / total) * 100) : 0);
  const quiz = state.quizzes.find((z) => z.id === a.quiz_id)!;
  const quizEp = quiz.episode_id ? episodes.find((e) => e.id === quiz.episode_id) ?? null : null;
  const ep = quizEp ?? episodes.find((e) => e.id === qs[0]?.episode_id);
  const s = subjects.find((x) => x.id === ep?.subject_id);
  const repeat_fixed = missed.filter((m) => m.repeat_score !== null && m.repeat_score >= 1).length;
  return {
    attempt_id: a.id, quiz_id: a.quiz_id, score_pct: pct, correct: a.correct ?? Math.round(sum * 10) / 10, total: a.total ?? total, grade: letter(pct),
    by_tier, missed, repeat_fixed, overconfident: over, next_review_at: new Date(Date.now() + 864e5 * (pct > 85 ? 4 : 1)).toISOString(),
    subject: s ? subjectOut(s) : null,
    episode: quizEp ? { id: quizEp.id, title: quizEp.title, image_url: quizEp.image_url, show_name: quizEp.show_name } : null,
    streak_days: 12,
  };
}

// ---------- router ----------
type H = (m: RegExpMatchArray, body: any, url: URL) => unknown;
const routes: [string, RegExp, H][] = [];
const on = (method: string, re: RegExp, h: H) => routes.push([method, re, h]);

on("GET", /^\/api\/home$/, () => {
  const h = new Date().getHours();
  const home: Home = {
    greeting: h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening",
    streak_days: 12, studied_today: state.doneToday > 0, daily_goal: state.settings.daily_goal, done_today: state.doneToday,
    due_count: dueQuestions().length, spotify_configured: state.settings.spotify_configured, spotify_connected: state.spotify_connected,
    recent: state.spotify_connected ? [...episodes].sort((a, b) => b.added_at.localeCompare(a.added_at)).slice(0, 12).map(summary) : episodes.filter((e) => e.source !== "spotify").map(summary),
    continue_learning: episodes.map(summary).filter((e) => e.quiz_status === "ready" && (e.last_score ?? 100) < 85),
    subjects: subjects.map(subjectOut),
    active_jobs: state.jobs.map(tickJob).filter((j) => j.status === "queued" || j.status === "running").map(jobOut),
  };
  return home;
});

on("GET", /^\/api\/stats$/, () => {
  const s: Stats = {
    streak_days: 12, longest_streak: 23, total_answers: 1184, accuracy: 78,
    by_tier: { core: { correct: 402, total: 448 }, detail: { correct: 318, total: 452 }, deep: { correct: 203, total: 284 } },
    calibration: [{ confidence: 1, accuracy: 41, n: 162 }, { confidence: 2, accuracy: 74, n: 610 }, { confidence: 3, accuracy: 92, n: 412 }],
    activity: seededActivity(),
    score_history: finished().map((a) => {
      const q = state.quizzes.find((z) => z.id === a.quiz_id)!;
      const ep = episodes.find((e) => e.id === q.episode_id);
      return { date: a.finished_at!, score_pct: a.score_pct ?? result(a).score_pct, episode_title: ep?.title ?? "Daily review", subject: subjectRef(ep?.subject_id ?? null)?.name ?? null };
    }),
  };
  return s;
});

on("GET", /^\/api\/settings$/, () => ({ ...state.settings, spotify_connected: state.spotify_connected, spotify_user: state.spotify_connected ? state.settings.spotify_user : null }));
on("PUT", /^\/api\/settings$/, (_m, b) => {
  const { anthropic_api_key, ...rest } = b ?? {};
  Object.assign(state.settings, rest);
  if (typeof anthropic_api_key === "string") state.settings.anthropic_api_key_set = anthropic_api_key.length > 0;
  return { ...state.settings, spotify_connected: state.spotify_connected };
});

on("GET", /^\/api\/spotify\/login$/, () => { state.spotify_connected = true; return {}; });
on("POST", /^\/api\/spotify\/sync$/, () => jobOut(newJob("sync", null, 4000)));
on("POST", /^\/api\/spotify\/disconnect$/, () => { state.spotify_connected = false; return { ok: true }; });

on("GET", /^\/api\/episodes$/, (_m, _b, url) => {
  const f = url.searchParams.get("filter") ?? "all";
  const sid = url.searchParams.get("subject_id");
  const q = url.searchParams.get("q")?.toLowerCase();
  return [...episodes]
    .sort((a, b) => b.added_at.localeCompare(a.added_at))
    .map(summary)
    .filter((e) => f === "all" || (f === "quizzed" ? e.quiz_status === "ready" : e.quiz_status !== "ready"))
    .filter((e) => !sid || e.subject?.id === Number(sid))
    .filter((e) => !q || e.title.toLowerCase().includes(q) || e.show_name?.toLowerCase().includes(q));
});

on("GET", /^\/api\/episodes\/(\d+)$/, (m) => {
  const ep = episodes.find((e) => e.id === Number(m[1]));
  if (!ep) throw notFound("Episode");
  const qz = quizOfEpisode(ep.id);
  const qs = questions.filter((q) => q.episode_id === ep.id && qz.some((z) => z.question_ids.includes(q.id)));
  const d: EpisodeDetail = {
    ...summary(ep), description: ep.description, topics: ep.topics, guide: ep.guide,
    transcript: qz.length ? { source: ep.source === "youtube" ? "youtube" : "rss", word_count: Math.round(ep.duration_s * 2.6) } : null,
    quizzes: qz.map((z) => ({ id: z.id, kind: z.kind, status: z.status, question_count: z.question_ids.length, created_at: z.created_at })),
    attempts: attemptsOfEpisode(ep.id).reverse().map((a) => { const r = result(a); return { id: a.id, quiz_id: a.quiz_id, score_pct: r.score_pct, correct: r.correct, total: r.total, finished_at: a.finished_at! }; }),
    card_stats: { total: qs.length, due: qs.filter(isDue).length, retention: qs.length ? 84 : null },
  };
  return d;
});

on("PATCH", /^\/api\/episodes\/(\d+)$/, (m, b) => {
  const ep = episodes.find((e) => e.id === Number(m[1]));
  if (!ep) throw notFound("Episode");
  if (b.subject_id) ep.subject_id = b.subject_id;
  else if (b.subject_name) {
    let s = subjects.find((x) => x.name.toLowerCase() === String(b.subject_name).toLowerCase());
    if (!s) { s = { id: state.ids.subject++, name: b.subject_name, color: ["#477d95", "#dc148c", "#509bf5", "#148a08"][s ? 0 : subjects.length % 4], created_at: new Date().toISOString() }; subjects.push(s); }
    ep.subject_id = s.id;
  }
  return handleSync("GET", `/api/episodes/${ep.id}`);
});

on("DELETE", /^\/api\/episodes\/(\d+)$/, (m) => {
  const i = episodes.findIndex((e) => e.id === Number(m[1]));
  if (i >= 0) episodes.splice(i, 1);
  return { ok: true };
});

on("GET", /^\/api\/episodes\/(\d+)\/transcript$/, (m) => {
  const ep = episodes.find((e) => e.id === Number(m[1]));
  if (!ep) throw notFound("Episode");
  return { source: ep.source === "youtube" ? "youtube" : "rss", segments: transcriptFor(ep) };
});

on("POST", /^\/api\/episodes\/(\d+)\/quiz$/, (m) => {
  const ep = episodes.find((e) => e.id === Number(m[1]));
  if (!ep) throw notFound("Episode");
  const existing = activeJobFor(ep.id);
  if (existing) return jobOut(existing as MJob);
  return jobOut(newJob("quiz", ep.id, 22_000));
});

on("POST", /^\/api\/import\/youtube$/, (_m, b) => {
  const url = String(b?.url ?? "");
  if (!/youtu\.?be/.test(url)) throw new ApiError(422, "That doesn't look like a YouTube link.");
  const ep: MEpisode = {
    id: state.ids.episode++, source: "youtube", title: "The Psychology of Money, with the Author", show_name: "Signal & Noise",
    image_url: coverArt("Signal & Noise", "#1b1b1b"), duration_s: 4380, release_date: new Date().toISOString().slice(0, 10), listened: "unknown",
    subject_id: null, description: "Imported from YouTube.", topics: [], guide: null, url, added_at: new Date().toISOString(),
  };
  episodes.push(ep);
  const job = b?.make_quiz === false ? null : jobOut(newJob("quiz", ep.id, 22_000));
  return { episode: summary(ep), job };
});

on("GET", /^\/api\/search\/podcasts$/, (_m, _b, url) => {
  const q = url.searchParams.get("q") ?? "";
  const shows = [["The Brain Hour", "Brain Hour Media"], ["Deep Past", "Deep Past Productions"], ["Founders' Table", "Table Studios"], ["Long Game Health", "Long Game Inc."], ["Mind Matters Radio", "MMR Network"]];
  return shows
    .filter(([t]) => !q || t.toLowerCase().includes(q.toLowerCase()) || q.length > 3)
    .map(([title, publisher], i) => ({ itunes_id: 1000 + i, title, publisher, image_url: coverArt(title, ["#4b2a7b", "#7a2e12", "#0f3b5f", "#0d6b4f", "#f4c542"][i], i === 4 ? "#1a1a1a" : undefined), feed_url: `https://feeds.example.com/${i}` }));
});

on("GET", /^\/api\/search\/episodes$/, () =>
  ["The Hidden Cost of Multitasking", "Why We Forget (And How Not To)", "Interview: The Memory Champion", "Stress, Cortisol and Learning", "The Default Mode Network", "Neuroplasticity After 40"].map((title, i) => ({
    guid: `guid-${i}`, title, release_date: new Date(Date.now() - i * 7 * 864e5).toISOString().slice(0, 10), duration_s: 2400 + i * 611, image_url: null, has_transcript: i % 2 === 0,
    episode_id: episodes.find((e) => e.title.trim().toLowerCase() === title.toLowerCase())?.id ?? null,
  })));

on("POST", /^\/api\/import\/rss$/, (_m, b) => {
  const ep: MEpisode = {
    id: state.ids.episode++, source: "rss", title: "Why We Forget (And How Not To)", show_name: "The Brain Hour", image_url: coverArt("The Brain Hour", "#4b2a7b"),
    duration_s: 3011, release_date: new Date().toISOString().slice(0, 10), listened: "unknown", subject_id: null, description: "Imported from RSS.",
    topics: [], guide: null, url: null, added_at: new Date().toISOString(),
  };
  episodes.push(ep);
  return { episode: summary(ep), job: b?.make_quiz === false ? null : jobOut(newJob("quiz", ep.id, 22_000)) };
});

on("GET", /^\/api\/jobs\/(\d+)$/, (m) => {
  const j = state.jobs.find((x) => x.id === Number(m[1]));
  if (!j) throw notFound("Job");
  return jobOut(j);
});
on("GET", /^\/api\/jobs$/, () => state.jobs.map(tickJob).filter((j) => j.status === "queued" || j.status === "running").map(jobOut));

on("GET", /^\/api\/quizzes\/(\d+)$/, (m) => {
  const z = state.quizzes.find((x) => x.id === Number(m[1]));
  if (!z) throw notFound("Quiz");
  const ep = episodes.find((e) => e.id === z.episode_id);
  return { id: z.id, kind: z.kind, status: z.status, episode: ep ? summary(ep) : null, questions: z.question_ids.map((id) => toQuestion(questions.find((q) => q.id === id)!)) };
});

on("POST", /^\/api\/quizzes\/(\d+)\/attempts$/, (m, b) => {
  const z = state.quizzes.find((x) => x.id === Number(m[1]));
  if (!z) throw notFound("Quiz");
  let ids = z.question_ids;
  if (b?.only_missed_from) {
    const prev = state.attempts.find((a) => a.id === b.only_missed_from);
    if (prev) ids = result(prev).missed.map((x) => x.question_id);
  }
  const a: MAttempt = { id: state.ids.attempt++, quiz_id: z.id, started_at: new Date().toISOString(), finished_at: null, question_ids: ids, answers: [] };
  state.attempts.push(a);
  return { attempt_id: a.id, questions: ids.map((id) => toQuestion(questions.find((q) => q.id === id)!)) };
});

on("POST", /^\/api\/attempts\/(\d+)\/answer$/, (m, b) => {
  const a = state.attempts.find((x) => x.id === Number(m[1]));
  const q = questions.find((x) => x.id === b.question_id);
  if (!a || !q) throw notFound("Attempt");
  if (!a.question_ids.includes(q.id)) throw new ApiError(400, "That question isn't part of this attempt.");
  const score = q.type === "mcq" ? (Number(b.response) === q.answer_index ? 1 : 0) : null;
  const feedback = (sc: number | null): AnswerResult => ({ question_id: q.id, correct: sc === null ? null : sc === 1, score: sc, answer_index: q.answer_index, answer_text: q.answer_text, key_points: q.key_points, explanation: q.explanation, quote: q.quote, timestamp_s: q.timestamp_s });
  const first = a.answers.find((x) => x.question_id === q.id);
  if (first && first.score !== null) {
    // End-of-session re-ask: practice only. The first answer keeps the score and the card.
    first.repeats = [...(first.repeats ?? []), b.response];
    first.repeat_score = score;
    return { ...feedback(score), repeat: true };
  }
  if (a.finished_at) throw new ApiError(409, "This attempt is already finished.");
  if (first) {
    first.response = b.response;
    first.score = score;
    first.confidence = b.confidence;
    return feedback(score);
  }
  a.answers.push({ question_id: q.id, response: b.response, score, confidence: b.confidence });
  state.doneToday++;
  if (score !== null) state.due.set(q.id, Date.now() + 864e5 * (score === 1 ? 3 : 0.5));
  return feedback(score);
});

on("POST", /^\/api\/attempts\/(\d+)\/self-grade$/, (m, b) => {
  const a = state.attempts.find((x) => x.id === Number(m[1]));
  const ans = a?.answers.find((x) => x.question_id === b.question_id);
  if (!ans) throw new ApiError(400, "Answer the question first");
  const q = questions.find((x) => x.id === b.question_id)!;
  let score: number;
  if (Array.isArray(b.key_points_hit)) {
    // Same rule as the backend: all key points → 1, at least half → 0.5, else 0.
    const n = q.key_points.length;
    const hit = new Set((b.key_points_hit as number[]).filter((i) => i >= 0 && i < n)).size;
    score = n && hit >= n ? 1 : n && hit * 2 >= n ? 0.5 : 0;
  } else if ([0, 0.5, 1].includes(b.score)) score = b.score;
  else throw new ApiError(422, "Send score or key_points_hit.");
  if (ans.repeats?.length) {
    ans.repeat_score = score;
    return { ok: true, score, repeat: true }; // re-ask: for the record only
  }
  if (a?.finished_at) throw new ApiError(409, "This attempt is already finished.");
  if (ans.score === null) state.due.set(q.id, Date.now() + 864e5 * (score === 1 ? 3 : 0.5));
  ans.score = score;
  return { ok: true, score };
});

on("POST", /^\/api\/cards\/(\d+)\/suspend$/, (m, b) => {
  const id = Number(m[1]);
  if (!questions.some((q) => q.id === id)) throw notFound("Card");
  if (b?.suspended === false) state.suspended.delete(id);
  else state.suspended.add(id);
  return { ok: true };
});

on("POST", /^\/api\/attempts\/(\d+)\/finish$/, (m) => {
  const a = state.attempts.find((x) => x.id === Number(m[1]));
  if (!a) throw notFound("Attempt");
  a.finished_at = new Date().toISOString();
  const first = result(a);
  a.score_pct = first.score_pct;
  a.correct = first.correct;
  a.total = first.total;
  return result(a); // again, so the subject grade includes this attempt
});
on("GET", /^\/api\/attempts\/(\d+)$/, (m) => {
  const a = state.attempts.find((x) => x.id === Number(m[1]));
  if (!a) throw notFound("Attempt");
  return result(a);
});

on("GET", /^\/api\/review\/summary$/, () => {
  const due = dueQuestions();
  return {
    due_count: due.length,
    due_by_subject: subjects.map((s) => ({ subject: subjectOut(s), due: due.filter((q) => episodes.find((e) => e.id === q.episode_id)?.subject_id === s.id).length })).filter((x) => x.due > 0),
    next_due_at: new Date(Date.now() + (due.length ? -2 : 3) * 36e5).toISOString(),
    new_cards: 6,
  };
});

on("POST", /^\/api\/review\/session$/, (_m, b) => {
  let pool = dueQuestions();
  if (b?.subject_id) pool = pool.filter((q) => episodes.find((e) => e.id === q.episode_id)?.subject_id === b.subject_id);
  if (!pool.length) throw new ApiError(404, "Nothing is due for review right now.");
  // interleave by episode
  const byEp = new Map<number, MQuestion[]>();
  pool.forEach((q) => byEp.set(q.episode_id, [...(byEp.get(q.episode_id) ?? []), q]));
  const lists = [...byEp.values()];
  const mixed: MQuestion[] = [];
  while (lists.some((l) => l.length)) lists.forEach((l) => l.length && mixed.push(l.shift()!));
  const ids = mixed.slice(0, b?.limit ?? 20).map((q) => q.id);
  const z: MQuiz = { id: state.ids.quiz++, episode_id: null, kind: "review", status: "ready", created_at: new Date().toISOString(), question_ids: ids };
  state.quizzes.push(z);
  const a: MAttempt = { id: state.ids.attempt++, quiz_id: z.id, started_at: new Date().toISOString(), finished_at: null, question_ids: ids, answers: [] };
  state.attempts.push(a);
  return { quiz_id: z.id, attempt_id: a.id, questions: ids.map((id) => toQuestion(questions.find((q) => q.id === id)!)) };
});

on("GET", /^\/api\/subjects$/, () => subjects.map(subjectOut));
on("GET", /^\/api\/subjects\/(\d+)$/, (m) => {
  const s = subjects.find((x) => x.id === Number(m[1]));
  if (!s) throw notFound("Subject");
  const eps = episodes.filter((e) => e.subject_id === s.id);
  const hist = eps.flatMap((e) => attemptsOfEpisode(e.id)).sort((a, b) => a.finished_at!.localeCompare(b.finished_at!));
  const d: SubjectDetail = { ...subjectOut(s), episodes: eps.map(summary), score_history: hist.map((a) => ({ date: a.finished_at!, score_pct: a.score_pct ?? 0 })) };
  return d;
});
on("POST", /^\/api\/subjects$/, (_m, b) => {
  const s = { id: state.ids.subject++, name: b.name, color: b.color ?? "#509bf5", created_at: new Date().toISOString() };
  subjects.push(s);
  return subjectOut(s);
});
on("PATCH", /^\/api\/subjects\/(\d+)$/, (m, b) => {
  const s = subjects.find((x) => x.id === Number(m[1]));
  if (!s) throw notFound("Subject");
  if (b.name) s.name = b.name;
  if (b.color) s.color = b.color;
  return subjectOut(s);
});
on("POST", /^\/api\/subjects\/(\d+)\/merge$/, (m, b) => {
  const from = Number(m[1]);
  episodes.forEach((e) => { if (e.subject_id === from) e.subject_id = b.into_id; });
  const i = subjects.findIndex((x) => x.id === from);
  if (i >= 0) subjects.splice(i, 1);
  return { ok: true };
});

on("POST", /^\/api\/push\/subscribe$/, () => ({ ok: true }));
on("POST", /^\/api\/push\/unsubscribe$/, () => ({ ok: true }));
on("POST", /^\/api\/push\/test$/, () => ({ sent: 1 }));

function handleSync(method: string, path: string, body?: unknown): unknown {
  const url = new URL(path, "http://mock.local");
  for (const [m, re, h] of routes) {
    if (m !== method) continue;
    const match = url.pathname.match(re);
    if (match) return h(match, body, url);
  }
  throw new ApiError(404, `Mock: no route for ${method} ${url.pathname}`);
}

export async function handle(method: string, path: string, body?: unknown): Promise<unknown> {
  await sleep(120 + Math.random() * 220);
  const out = handleSync(method, path, body);
  if (import.meta.env.DEV) console.debug("[mock]", method, path, out);
  return clone(out);
}
