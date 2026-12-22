// A started attempt's questions live in sessionStorage so the player survives reloads.
import type { Question } from "../api/types";

export interface PlaySession {
  attempt_id: number;
  quiz_id: number;
  kind: "episode" | "review" | "retake";
  title: string;
  episode_id: number | null;
  image_url: string | null;
  color: string | null;
  questions: Question[];
  /** Position in `questions` during the main pass. */
  index: number;
  /** "main": first pass. "intro": the "one more go" interstitial. "repeat": re-asking `missed`. */
  phase?: "main" | "intro" | "repeat";
  /** Question ids scored below 1 on the first pass, in order. Re-asked once at the end. */
  missed?: number[];
  repeat_index?: number;
  /** question_id -> score on the re-ask (practice only; the server keeps the first answer). */
  repeat_scores?: Record<number, number>;
}

const key = (id: number) => `academy:attempt:${id}`;

export function saveSession(s: PlaySession) {
  try {
    sessionStorage.setItem(key(s.attempt_id), JSON.stringify(s));
  } catch {
    /* storage full or disabled */
  }
}

export function loadSession(id: number): PlaySession | null {
  try {
    const raw = sessionStorage.getItem(key(id));
    return raw ? (JSON.parse(raw) as PlaySession) : null;
  } catch {
    return null;
  }
}

export function updateSession(id: number, patch: Partial<PlaySession>) {
  const s = loadSession(id);
  if (s) saveSession({ ...s, ...patch });
}
