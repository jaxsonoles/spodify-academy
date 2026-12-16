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
  index: number;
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

export function updateIndex(id: number, index: number) {
  const s = loadSession(id);
  if (s) saveSession({ ...s, index });
}
