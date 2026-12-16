// Renders the PWA icons (PNG) from the SVG glyph with Playwright's Chromium.
// Usage: npm run icons   (writes public/icons/*)
import { chromium } from "playwright";
import { writeFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const out = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "icons");
mkdirSync(out, { recursive: true });

// Graduation cap over a soundwave, drawn in a 512 box.
const glyph = `
  <g fill="#000">
    <path d="M256 118 L452 198 L256 278 L60 198 Z"/>
    <rect x="410" y="206" width="16" height="96" rx="8"/>
    <circle cx="418" cy="312" r="18"/>
    <rect x="154" y="322" width="28" height="56" rx="14"/>
    <rect x="200" y="302" width="28" height="96" rx="14"/>
    <rect x="246" y="286" width="28" height="128" rx="14"/>
    <rect x="292" y="302" width="28" height="96" rx="14"/>
    <rect x="338" y="322" width="28" height="56" rx="14"/>
  </g>`;

const svg = ({ rounded = true, scale = 1 } = {}) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" rx="${rounded ? 112 : 0}" fill="#1ed760"/>
  <g transform="translate(256 260) scale(${scale}) translate(-256 -266)">${glyph}</g>
</svg>`;

writeFileSync(join(out, "icon.svg"), svg());
writeFileSync(join(out, "icon-maskable.svg"), svg({ rounded: false, scale: 0.74 }));

const targets = [
  { file: "icon-192.png", size: 192, opts: { rounded: true } },
  { file: "icon-512.png", size: 512, opts: { rounded: true } },
  { file: "icon-maskable-512.png", size: 512, opts: { rounded: false, scale: 0.74 } },
  { file: "icon-maskable-192.png", size: 192, opts: { rounded: false, scale: 0.74 } },
  // iOS rounds the corners itself, so the touch icon is full-bleed.
  { file: "apple-touch-icon.png", size: 180, opts: { rounded: false, scale: 0.86 } },
  { file: "badge-96.png", size: 96, opts: { rounded: true } },
];

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
for (const t of targets) {
  await page.setViewportSize({ width: t.size, height: t.size });
  await page.setContent(
    `<html><body style="margin:0;background:transparent">${svg(t.opts).replace("<svg ", `<svg width="${t.size}" height="${t.size}" `)}</body></html>`,
  );
  writeFileSync(join(out, t.file), await page.screenshot({ omitBackground: true }));
  console.log("wrote", t.file);
}
await browser.close();
