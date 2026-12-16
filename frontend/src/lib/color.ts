// Color helpers: grade colors, hex math, and a tiny dominant-color sampler for gradient headers.

export function gradeColor(grade: string | null | undefined): string {
  if (!grade) return "var(--text-muted)";
  const g = grade[0];
  if (g === "A") return "var(--green)";
  if (g === "B") return "var(--blue)";
  if (g === "C") return "var(--amber)";
  return "var(--red)";
}

export function scoreColor(score: number | null | undefined): string {
  if (score === null || score === undefined) return "var(--text-muted)";
  if (score >= 90) return "var(--green)";
  if (score >= 80) return "var(--blue)";
  if (score >= 70) return "var(--amber)";
  return "var(--red)";
}

function parseHex(hex: string): [number, number, number] | null {
  const m = hex.trim().match(/^#?([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (!m) return null;
  let h = m[1];
  if (h.length === 3) h = h.split("").map((c) => c + c).join("");
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

const toHex = (r: number, g: number, b: number) =>
  "#" + [r, g, b].map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");

/** Pull a color toward a readable mid-dark tone so white text on top stays legible. */
export function headerTone(hex: string): string {
  const rgb = parseHex(hex);
  if (!rgb) return "#535353";
  let [r, g, b] = rgb;
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  const k = lum > 0.55 ? 0.55 / lum : lum < 0.12 ? 1.6 : 1;
  [r, g, b] = [r * k, g * k, b * k];
  return toHex(r, g, b);
}

export function withAlpha(hex: string, a: number): string {
  const rgb = parseHex(hex);
  if (!rgb) return hex;
  return `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`;
}

const cache = new Map<string, Promise<string | null>>();
// Hosts that never send CORS headers: sampling them only logs a console error, so skip straight to the fallback.
const NO_CORS = /(^|\.)(ytimg\.com|ggpht\.com)$/i;

/** Average the saturated pixels of an image (downscaled). Null when CORS or decoding fails. */
export function dominantColor(url: string): Promise<string | null> {
  try {
    if (NO_CORS.test(new URL(url, location.href).hostname)) return Promise.resolve(null);
  } catch {
    return Promise.resolve(null);
  }
  if (!cache.has(url)) {
    cache.set(
      url,
      new Promise((resolve) => {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.decoding = "async";
        img.onload = () => {
          try {
            const c = document.createElement("canvas");
            c.width = c.height = 24;
            const ctx = c.getContext("2d", { willReadFrequently: true });
            if (!ctx) return resolve(null);
            ctx.drawImage(img, 0, 0, 24, 24);
            const d = ctx.getImageData(0, 0, 24, 24).data;
            let r = 0, g = 0, b = 0, w = 0;
            for (let i = 0; i < d.length; i += 4) {
              const max = Math.max(d[i], d[i + 1], d[i + 2]);
              const min = Math.min(d[i], d[i + 1], d[i + 2]);
              const weight = 1 + (max - min) / 32 + (max > 30 ? 1 : 0);
              r += d[i] * weight; g += d[i + 1] * weight; b += d[i + 2] * weight; w += weight;
            }
            resolve(w ? headerTone(toHex(r / w, g / w, b / w)) : null);
          } catch {
            resolve(null);
          }
        };
        img.onerror = () => resolve(null);
        img.src = url;
      }),
    );
  }
  return cache.get(url)!;
}
