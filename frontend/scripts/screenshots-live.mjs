// Screenshot every main screen against the LIVE app with real data.
// Read-only apart from the quiz flow, which starts one attempt on EPISODE and
// answers one MCQ and one short answer. The attempt is saved to ATTEMPT_FILE and
// reused on later runs (repeat answers are re-asks: practice only, no card change).
// Never clicks Generate / Sync / Delete.
// Also writes docs/screenshots/overview.png (five phone screens) on a full run.
// Usage: npm run screenshots:live   (BASE defaults to the live unit on :8980)
//   ONLY=home,search  SIZE=mobile  OUT=/some/dir  EPISODE=6  RESULT=3  SUBJECT=1
import { chromium, devices } from "playwright";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const BASE = process.env.BASE ?? "http://127.0.0.1:8980";
const OUT = process.env.OUT ?? join(dirname(fileURLToPath(import.meta.url)), "..", "..", "docs", "screenshots");
const EPISODE = Number(process.env.EPISODE ?? 6);
const ATTEMPT_FILE = process.env.ATTEMPT_FILE ?? join(tmpdir(), "academy-live-attempt.json");
mkdirSync(OUT, { recursive: true });
const only = process.env.ONLY?.split(",");
const TZ = process.env.TZ_ID ?? "America/Chicago";

const sizes = [
  { name: "mobile", ctx: { ...devices["iPhone 13"], viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, timezoneId: TZ } },
  { name: "desktop", ctx: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1, timezoneId: TZ } },
];

const settle = (page, ms = 900) => page.waitForLoadState("networkidle").then(() => page.waitForTimeout(ms));
const scrollBy = (page, y) => page.evaluate((y) => { document.querySelector(".main")?.scrollBy(0, y); window.scrollBy(0, y); }, y);

async function shot(page, size, name) {
  const file = join(OUT, `${name}-${size}.png`);
  await page.screenshot({ path: file });
  console.log("saved", file);
}

/** Open the player for the saved attempt, starting one on EPISODE if there is none. */
async function openAttempt(page, index) {
  let s = existsSync(ATTEMPT_FILE) ? JSON.parse(readFileSync(ATTEMPT_FILE, "utf8")) : null;
  if (!s) {
    await page.goto(`${BASE}/episodes/${EPISODE}`); await settle(page);
    await page.locator(".action-bar .play-btn").click();
    await page.waitForURL(/\/play\//); await settle(page, 300);
    const id = Number(page.url().split("/play/")[1]);
    s = await page.evaluate((id) => JSON.parse(sessionStorage.getItem(`academy:attempt:${id}`)), id);
    writeFileSync(ATTEMPT_FILE, JSON.stringify(s));
  }
  const seeded = { ...s, index: index(s.questions), phase: "main", missed: [] };
  await page.goto(`${BASE}/`);
  await page.evaluate((x) => sessionStorage.setItem(`academy:attempt:${x.attempt_id}`, JSON.stringify(x)), seeded);
  await page.goto(`${BASE}/play/${s.attempt_id}`); await settle(page, 500);
  return seeded.questions[seeded.index];
}

const flows = {
  home: async (page, size) => { await page.goto(`${BASE}/`); await settle(page, 1500); await shot(page, size, "home"); },
  search: async (page, size) => {
    await page.goto(`${BASE}/search`); await settle(page);
    await shot(page, size, "search");
    await page.goto(`${BASE}/search?mode=podcasts`); await settle(page);
    await page.locator(".search-box input").fill("freakonomics"); await page.waitForTimeout(1200); await settle(page, 1200);
    await shot(page, size, "search-podcasts");
    await page.locator(".list-row").first().click(); await settle(page, 1500);
    await shot(page, size, "search-episodes");
  },
  episode: async (page, size) => {
    await page.goto(`${BASE}/episodes/${EPISODE}`); await settle(page, 1500); await shot(page, size, "episode");
    await page.getByRole("tab", { name: /Key ideas/ }).click();
    // Put "Study guide" just under the sticky top bar (desktop) or the top of the screen (mobile).
    await page.getByRole("heading", { name: "Study guide" }).evaluate((el) => {
      const main = document.querySelector(".main");
      const scroller = main && main.scrollHeight > main.clientHeight ? main : document.scrollingElement;
      const top = el.getBoundingClientRect().top - (scroller === main ? main.getBoundingClientRect().top : 0);
      scroller.scrollTop += top - (scroller === main ? 80 : 24);
    });
    await page.waitForTimeout(500); await shot(page, size, "episode-guide");
  },
  quiz: async (page, size) => {
    const q = await openAttempt(page, (qs) => qs.findIndex((x) => x.type === "mcq"));
    await page.locator(".choice").nth(Number(process.env.MCQ_CHOICE ?? 2)).click(); await page.waitForTimeout(300);
    await shot(page, size, "quiz-question");
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await page.locator(".fb-sheet").waitFor(); await page.waitForTimeout(700);
    await shot(page, size, "quiz-feedback");
    console.log("mcq:", q.prompt);
  },
  short: async (page, size) => {
    const q = await openAttempt(page, (qs) => qs.findIndex((x) => x.type === "short"));
    console.log("short:", q.prompt);
    await page.locator(".pl-textarea").fill(process.env.SHORT_ANSWER ?? "Something about stress hormones and the amygdala, I think.");
    await page.waitForTimeout(300);
    await shot(page, size, "quiz-short");
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await page.locator(".fb-sheet").waitFor();
    await page.locator(".kp-item").nth(0).click();
    // On a phone, scroll the sheet so the model answer and the checklist share the screen.
    if (size === "mobile") await page.locator(".fb-model").evaluate((el) => {
      const sheet = el.closest(".fb-sheet");
      sheet.scrollTop += el.getBoundingClientRect().top - sheet.getBoundingClientRect().top - 8;
    });
    await page.waitForTimeout(600);
    await shot(page, size, "quiz-short-checklist");
  },
  results: async (page, size) => { await page.goto(`${BASE}/results/${process.env.RESULT ?? 3}`); await settle(page, 3000); await shot(page, size, "results"); },
  review: async (page, size) => { await page.goto(`${BASE}/review`); await settle(page); await shot(page, size, "review"); },
  library: async (page, size) => { await page.goto(`${BASE}/library`); await settle(page, 1200); await shot(page, size, "library"); },
  subject: async (page, size) => { await page.goto(`${BASE}/subjects/${process.env.SUBJECT ?? 1}`); await settle(page, 1200); await shot(page, size, "subject"); },
  stats: async (page, size) => { await page.goto(`${BASE}/profile`); await settle(page, 1500); await shot(page, size, "stats"); },
  settings: async (page, size) => { await page.goto(`${BASE}/settings`); await settle(page); await shot(page, size, "settings"); },
};

const browser = await chromium.launch();
const errors = [];
for (const s of sizes) {
  if (process.env.SIZE && process.env.SIZE !== s.name) continue;
  const ctx = await browser.newContext(s.ctx);
  for (const [name, fn] of Object.entries(flows)) {
    if (only && !only.includes(name)) continue;
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(`${s.name}/${name}: ${e.message}`));
    page.on("console", (m) => m.type() === "error" && errors.push(`${s.name}/${name} console: ${m.text()}`));
    try {
      await fn(page, s.name);
    } catch (e) {
      errors.push(`${s.name}/${name} FAILED: ${e.message.split("\n")[0]}`);
      await page.screenshot({ path: join(OUT, `_fail-${name}-${s.name}.png`) }).catch(() => {});
    }
    const overflow = await page.evaluate((w) => document.documentElement.scrollWidth - w, s.ctx.viewport.width).catch(() => 0);
    if (overflow > 0) errors.push(`${s.name}/${name}: horizontal overflow ${overflow}px`);
    await page.close();
  }
  await ctx.close();
}

// README hero: five phone screens side by side on Spotify's #121212.
const OVERVIEW = ["home", "episode", "quiz-question", "quiz-feedback", "results"].map((n) => join(OUT, `${n}-mobile.png`));
if (!only && !process.env.SIZE && OVERVIEW.every((f) => existsSync(f))) {
  const imgs = OVERVIEW.map((f) => `<img src="data:image/png;base64,${readFileSync(f).toString("base64")}">`).join("");
  const page = await browser.newPage({ viewport: { width: 1920, height: 800 }, deviceScaleFactor: 1 });
  await page.setContent(`<!doctype html><style>
    html, body { margin: 0; background: #121212; }
    .row { display: flex; gap: 28px; padding: 56px; width: max-content; }
    img { width: 340px; border-radius: 28px; box-shadow: 0 0 0 1px rgba(255,255,255,.08), 0 24px 48px rgba(0,0,0,.6); }
  </style><div class="row">${imgs}</div>`);
  await page.waitForLoadState("load");
  await page.locator(".row").screenshot({ path: join(OUT, "overview.png") });
  console.log("saved", join(OUT, "overview.png"));
  await page.close();
}
await browser.close();
if (errors.length) {
  console.log("\nISSUES:\n" + errors.join("\n"));
  process.exitCode = 1;
}
