export function fmtDuration(s: number | null | undefined): string {
  if (!s) return "";
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  if (h) return m ? `${h} hr ${m} min` : `${h} hr`;
  return `${m} min`;
}

/** 3725 -> "1:02:05", 95 -> "1:35" */
export function fmtTimestamp(s: number | null | undefined): string {
  if (s === null || s === undefined) return "";
  const t = Math.max(0, Math.floor(s));
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  const sec = String(t % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

export function fmtDate(d: string | null | undefined, opts: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" }): string {
  if (!d) return "";
  const date = d.length === 10 ? new Date(d + "T12:00:00") : new Date(d);
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleDateString(undefined, sameYear ? opts : { ...opts, year: "numeric" });
}

export function fmtRelative(d: string | null | undefined): string {
  if (!d) return "";
  const diff = new Date(d).getTime() - Date.now();
  const abs = Math.abs(diff);
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  if (abs < 60e3) return diff >= 0 ? "in a moment" : "just now";
  if (abs < 36e5) return rtf.format(Math.round(diff / 60e3), "minute");
  // Past ~a day, "tomorrow" / "yesterday" reads better than "in 24 hours".
  if (abs < 22 * 36e5) return rtf.format(Math.round(diff / 36e5), "hour");
  if (abs < 7 * 864e5) return rtf.format(Math.round(diff / 864e5), "day");
  return fmtDate(d);
}

/** "Next review in 3 days"; a time already past reads "now". */
export const fmtDue = (d: string | null | undefined) => (!d ? "" : new Date(d).getTime() <= Date.now() + 60e3 ? "now" : fmtRelative(d));

/** 7 -> "7", 7.5 -> "7.5" (half credit from partly-right short answers). */
export const fmtNum = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

/** Self-grade score from a key-points checklist; mirrors the backend rule: all → 1, at least half → 0.5, else 0. */
export const scoreFromHits = (hit: number, total: number): 0 | 0.5 | 1 => (total > 0 && hit >= total ? 1 : total > 0 && hit * 2 >= total ? 0.5 : 0);

export const pct = (n: number | null | undefined) => (n === null || n === undefined ? "–" : `${Math.round(n)}%`);

export function plural(n: number, one: string, many = one + "s") {
  return `${n} ${n === 1 ? one : many}`;
}

export const TIER_LABEL = { core: "Big idea", detail: "Detail", deep: "Deep dive" } as const;
export const CONFIDENCE_LABEL = { 1: "Guessing", 2: "Fairly sure", 3: "Certain" } as const;

/** Same scale as the backend (grades.py `_LETTERS`): A+ ≥ 97 … C- ≥ 70, D ≥ 60, else F. Used only for display of past attempts. */
export function letterGrade(p: number): string {
  const t: [number, string][] = [[97, "A+"], [93, "A"], [90, "A-"], [87, "B+"], [83, "B"], [80, "B-"], [77, "C+"], [73, "C"], [70, "C-"], [60, "D"]];
  return t.find(([m]) => p >= m)?.[1] ?? "F";
}
