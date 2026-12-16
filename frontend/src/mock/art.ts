// Offline cover art for mock mode: SVG data URIs that look like podcast artwork.

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function coverArt(title: string, bg: string, fg = "#ffffff", accent = "rgba(255,255,255,0.18)"): string {
  const words = title.toUpperCase().split(" ");
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    if ((cur + " " + w).trim().length > 9 && cur) {
      lines.push(cur);
      cur = w;
    } else cur = (cur + " " + w).trim();
  }
  if (cur) lines.push(cur);
  const longest = Math.max(...lines.map((l) => l.length));
  const size = Math.min(lines.length > 2 ? 54 : 64, Math.floor(330 / (longest * 0.68)));
  const text = lines
    .map((l, i) => `<text x="36" y="${300 - (lines.length - 1 - i) * (size + 4)}" font-size="${size}">${esc(l)}</text>`)
    .join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400">
<rect width="400" height="400" fill="${bg}"/>
<circle cx="330" cy="70" r="120" fill="${accent}"/>
<circle cx="330" cy="70" r="60" fill="${accent}"/>
<rect x="36" y="336" width="64" height="8" rx="4" fill="${fg}"/>
<g font-family="Arial Black, Helvetica, Arial, sans-serif" font-weight="900" fill="${fg}" letter-spacing="-2">${text}</g>
</svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}
