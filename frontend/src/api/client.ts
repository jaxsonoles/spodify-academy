import type {
  AnswerResult,
  AttemptResult,
  AttemptStart,
  Confidence,
  EpisodeDetail,
  EpisodeSummary,
  FeedEpisode,
  Home,
  ImportResult,
  Job,
  PodcastHit,
  QuizDetail,
  ReviewSession,
  ReviewSummary,
  SelfGradeResult,
  Settings,
  SettingsUpdate,
  Stats,
  Subject,
  SubjectDetail,
  Transcript,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const MOCK_KEY = "academy:mock";

/** Mock mode: build with VITE_MOCK=1, or open any page with ?mock=1 (sticky for the tab; ?mock=0 clears). */
export function isMock(): boolean {
  if (import.meta.env.VITE_MOCK === "1") return true;
  try {
    const q = new URLSearchParams(window.location.search).get("mock");
    if (q === "1") sessionStorage.setItem(MOCK_KEY, "1");
    if (q === "0") sessionStorage.removeItem(MOCK_KEY);
    return sessionStorage.getItem(MOCK_KEY) === "1";
  } catch {
    return false;
  }
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  if (isMock()) {
    const mock = await import("../mock");
    return mock.handle(method, path, body) as Promise<T>;
  }
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection.");
  }
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") message = data.detail;
      else if (Array.isArray(data?.detail)) message = data.detail.map((d: { msg?: string }) => d.msg).join("; ");
    } catch {
      /* not json */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const get = <T,>(p: string) => request<T>("GET", p);
const post = <T,>(p: string, b?: unknown) => request<T>("POST", p, b ?? {});
const qs = (o: Record<string, string | number | undefined | null>) => {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
};

export const api = {
  home: () => get<Home>("/api/home"),
  stats: () => get<Stats>("/api/stats"),
  settings: () => get<Settings>("/api/settings"),
  updateSettings: (b: SettingsUpdate) => request<Settings>("PUT", "/api/settings", b),

  spotifyLogin: async () => {
    if (isMock()) {
      await request("GET", "/api/spotify/login");
      window.location.href = "/?spotify=connected";
      return;
    }
    window.location.href = "/api/spotify/login";
  },
  spotifySync: () => post<Job>("/api/spotify/sync"),
  spotifyDisconnect: () => post<{ ok: true }>("/api/spotify/disconnect"),

  episodes: (o: { filter?: "all" | "quizzed" | "unquizzed"; subject_id?: number; q?: string } = {}) =>
    get<EpisodeSummary[]>(`/api/episodes${qs(o)}`),
  episode: (id: number) => get<EpisodeDetail>(`/api/episodes/${id}`),
  patchEpisode: (id: number, b: { subject_id?: number; subject_name?: string }) =>
    request<EpisodeDetail>("PATCH", `/api/episodes/${id}`, b),
  deleteEpisode: (id: number) => request<{ ok: true }>("DELETE", `/api/episodes/${id}`),
  transcript: (id: number) => get<Transcript>(`/api/episodes/${id}/transcript`),
  makeQuiz: (id: number, b: { question_count?: number; focus?: string } = {}) => post<Job>(`/api/episodes/${id}/quiz`, b),

  importYoutube: (url: string, make_quiz = true) => post<ImportResult>("/api/import/youtube", { url, make_quiz }),
  searchPodcasts: (q: string) => get<PodcastHit[]>(`/api/search/podcasts${qs({ q })}`),
  searchEpisodes: (feed_url: string) => get<FeedEpisode[]>(`/api/search/episodes${qs({ feed_url })}`),
  importRss: (feed_url: string, guid: string, make_quiz = true) =>
    post<ImportResult>("/api/import/rss", { feed_url, guid, make_quiz }),

  job: (id: number) => get<Job>(`/api/jobs/${id}`),
  activeJobs: () => get<Job[]>("/api/jobs?active=true"),

  quiz: (id: number) => get<QuizDetail>(`/api/quizzes/${id}`),
  startAttempt: (quizId: number, only_missed_from?: number) =>
    post<AttemptStart>(`/api/quizzes/${quizId}/attempts`, only_missed_from ? { only_missed_from } : {}),
  answer: (attemptId: number, b: { question_id: number; response: string | number; confidence: Confidence; time_ms: number }) =>
    post<AnswerResult>(`/api/attempts/${attemptId}/answer`, b),
  selfGrade: (attemptId: number, b: { question_id: number; score?: 0 | 0.5 | 1; key_points_hit?: number[] }) =>
    post<SelfGradeResult>(`/api/attempts/${attemptId}/self-grade`, b),
  suspendCard: (questionId: number, suspended: boolean) => post<{ ok: true }>(`/api/cards/${questionId}/suspend`, { suspended }),
  finish: (attemptId: number) => post<AttemptResult>(`/api/attempts/${attemptId}/finish`),
  attempt: (attemptId: number) => get<AttemptResult>(`/api/attempts/${attemptId}`),

  reviewSummary: () => get<ReviewSummary>("/api/review/summary"),
  reviewSession: (b: { limit?: number; subject_id?: number } = {}) => post<ReviewSession>("/api/review/session", b),

  subjects: () => get<Subject[]>("/api/subjects"),
  subject: (id: number) => get<SubjectDetail>(`/api/subjects/${id}`),
  createSubject: (b: { name: string; color?: string }) => post<Subject>("/api/subjects", b),
  patchSubject: (id: number, b: { name?: string; color?: string }) => request<Subject>("PATCH", `/api/subjects/${id}`, b),
  mergeSubject: (id: number, into_id: number) => post<{ ok: true }>(`/api/subjects/${id}/merge`, { into_id }),

  pushSubscribe: (b: { endpoint: string; keys: { p256dh: string; auth: string } }) =>
    post<{ ok: true }>("/api/push/subscribe", b),
  pushUnsubscribe: (endpoint: string) => post<{ ok: true }>("/api/push/unsubscribe", { endpoint }),
  pushTest: () => post<{ sent: number }>("/api/push/test"),
};
