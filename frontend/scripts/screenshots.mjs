// Screenshot every main screen in mock mode at iPhone and desktop sizes.
// Usage: start `npm run dev:mock` (or preview a mock build), then
//   BASE=http://127.0.0.1:5173 node scripts/screenshots.mjs
import { chromium, devices } from "playwright";
import { mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const BASE = process.env.BASE ?? "http://127.0.0.1:5173";
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "docs", "screenshots", "dev");
mkdirSync(OUT, { recursive: true });
const only = process.env.ONLY?.split(",");

const sizes = [
  { name: "mobile", ctx: { ...devices["iPhone 13"], viewport: { width: 390, height: 844 }, deviceScaleFactor: 2 } },
  { name: "desktop", ctx: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 } },
];

const settle = (page, ms = 700) => page.waitForLoadState("networkidle").then(() => page.waitForTimeout(ms));

async function shot(page, size, name) {
  const file = join(OUT, `${name}-${size}.png`);
  await page.screenshot({ path: file });
  console.log("saved", file);
}

async function answerCurrent(page, { wrong = false } = {}) {
  const choices = page.locator(".choice");
  if (await choices.count()) {
    await choices.nth(wrong ? 3 : 1).click();
  } else {
    await page.locator(".pl-textarea").fill("Deep sleep moves memories to the cortex; REM links them to what you already know.");
  }
  await page.getByRole("button", { name: "Check", exact: true }).click();
  await page.locator(".fb-sheet").waitFor();
}

async function nextQuestion(page) {
  const kp = page.locator(".kp-item:not([disabled])");
  if (await kp.count()) {
    const n = await kp.count();
    for (let i = 0; i < n; i++) await kp.nth(i).click();
    await page.getByRole("button", { name: "Done", exact: true }).click();
  }
  const sg = page.locator(".sg-green:not([disabled])");
  if (await sg.count()) await sg.click();
  await page.locator(".fb-continue:not([disabled])", { hasText: /Continue|See results/ }).click();
}

const flows = {
  home: async (page, size) => { await page.goto(`${BASE}/?mock=1`); await settle(page, 1000); await shot(page, size, "home"); },
  search: async (page, size) => { await page.goto(`${BASE}/search?mock=1`); await settle(page); await shot(page, size, "search"); },
  review: async (page, size) => {
    await page.goto(`${BASE}/review?mock=1`); await settle(page); await shot(page, size, "review");
    await page.locator(".action-bar .play-btn").click();
    await page.waitForURL(/\/play\//); await settle(page, 500);
    // find an MCQ (choices hidden until "Show choices")
    for (let i = 0; i < 6 && !(await page.locator(".recall-gate").count()); i++) { await answerCurrent(page); await nextQuestion(page); await page.waitForTimeout(300); }
    await shot(page, size, "review-recall");
    await page.keyboard.press("Space"); await page.waitForTimeout(500);
    await page.locator(".choice").nth(1).click();
    await shot(page, size, "review-choices");
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await page.locator(".fb-sheet").waitFor(); await page.waitForTimeout(500);
    await page.getByRole("button", { name: "More options for this question" }).click(); await page.waitForTimeout(400);
    await shot(page, size, "quiz-suspend-menu");
    await page.getByRole("button", { name: /Don't ask me this again/ }).click(); await page.waitForTimeout(500);
    await shot(page, size, "quiz-suspend-toast");
  },
  caughtup: async (page, size) => { await page.goto(`${BASE}/review?mock=1&nodue=1`); await settle(page); await shot(page, size, "review-caught-up"); },
  locked: async (page, size) => {
    await page.goto(`${BASE}/episodes/8?mock=1`); await settle(page, 900);
    await page.locator(".guide-locked").scrollIntoViewIfNeeded(); await page.waitForTimeout(400);
    await shot(page, size, "episode-guide-locked");
    await page.locator(".action-bar .play-btn").click(); await page.locator(".recall").waitFor(); await page.waitForTimeout(500);
    await shot(page, size, "recall-offered");
  },
  episode: async (page, size) => {
    await page.goto(`${BASE}/episodes/1?mock=1`); await settle(page, 1000); await shot(page, size, "episode");
    await page.mouse.wheel(0, 700); await page.evaluate(() => { document.querySelector(".main")?.scrollBy(0, 700); window.scrollBy(0, 700); });
    await page.waitForTimeout(400); await shot(page, size, "episode-guide");
  },
  generating: async (page, size) => { await page.goto(`${BASE}/episodes/7?mock=1`); await settle(page, 1500); await shot(page, size, "episode-generating"); },
  quiz: async (page, size) => {
    await page.goto(`${BASE}/episodes/1?mock=1`); await settle(page);
    await page.locator(".action-bar .play-btn").click();
    await page.waitForURL(/\/play\//); await settle(page, 500);
    await page.locator(".choice").nth(1).click();
    await page.waitForTimeout(250);
    await shot(page, size, "quiz-question");
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await page.locator(".fb-sheet").waitFor(); await page.waitForTimeout(600);
    await shot(page, size, "quiz-feedback");
    await nextQuestion(page);
    await answerCurrent(page, { wrong: true }); await page.waitForTimeout(600);
    await shot(page, size, "quiz-feedback-wrong");
    await nextQuestion(page);
    // question 3 is a short answer: key-points checklist
    await page.locator(".pl-textarea").fill("REM connects new memories to old ones and takes the emotional sting out.");
    await shot(page, size, "quiz-short");
    await page.getByRole("button", { name: "Check", exact: true }).click();
    await page.locator(".fb-sheet").waitFor();
    await page.locator(".kp-item").nth(0).click(); await page.locator(".kp-item").nth(2).click();
    await page.waitForTimeout(500);
    await shot(page, size, "quiz-short-feedback");
    await page.getByRole("button", { name: "Done", exact: true }).click();
    await page.locator(".fb-partial, .fb-right, .fb-wrong").waitFor(); await page.waitForTimeout(400);
    await page.locator(".fb-sheet").evaluate((el) => el.scrollTo(0, 0));
    await shot(page, size, "quiz-short-graded");
    await page.locator(".fb-continue:not([disabled])").click();
    let reask = false;
    for (let i = 0; i < 40; i++) {
      if (page.url().includes("/results/")) break;
      if (await page.locator(".pl-intro").count()) {
        await page.waitForTimeout(500); await shot(page, size, "quiz-reask-intro");
        await page.getByRole("button", { name: "Let's go" }).click(); await page.waitForTimeout(300);
        reask = true;
        continue;
      }
      if (!(await page.locator(".pl-body").count())) break;
      await answerCurrent(page, { wrong: !reask && i % 3 === 0 });
      if (reask && i % 2 === 0) { await page.waitForTimeout(500); await shot(page, size, "quiz-reask"); }
      await nextQuestion(page);
      await page.waitForFunction(() => location.pathname.includes("/results/") || !document.querySelector(".fb-sheet"));
    }
    await page.waitForURL(/\/results\//); await settle(page, 2600);
    await shot(page, size, "results");
  },
  library: async (page, size) => { await page.goto(`${BASE}/library?mock=1`); await settle(page); await shot(page, size, "library"); },
  subject: async (page, size) => { await page.goto(`${BASE}/subjects/1?mock=1`); await settle(page, 900); await shot(page, size, "subject"); },
  stats: async (page, size) => { await page.goto(`${BASE}/profile?mock=1`); await settle(page, 1200); await shot(page, size, "stats"); },
  recall: async (page, size) => {
    await page.goto(`${BASE}/episodes/1?mock=1`); await settle(page);
    await page.getByRole("button", { name: "More options" }).click();
    await page.getByRole("button", { name: /Recall first/ }).click();
    await page.locator(".recall textarea").fill("Deep sleep replays the day and moves memories to the cortex. REM links ideas. All-nighters hurt learning ~40%.");
    await shot(page, size, "recall-write");
    await page.getByRole("button", { name: /check it/ }).click();
    await page.locator(".recall-item").nth(0).click(); await page.locator(".recall-item").nth(2).click();
    await page.waitForTimeout(300); await shot(page, size, "recall-check");
  },
  podcasts: async (page, size) => {
    await page.goto(`${BASE}/search?mode=podcasts&mock=1`); await settle(page);
    await page.locator(".search-box input").fill("brain"); await page.waitForTimeout(900); await settle(page);
    await shot(page, size, "search-podcasts");
    await page.locator(".list-row").first().click(); await settle(page, 600);
    await shot(page, size, "search-episodes");
  },
  disconnected: async (page, size) => {
    await page.goto(`${BASE}/settings?mock=1`); await settle(page);
    await page.getByRole("button", { name: "Disconnect" }).click(); await page.waitForTimeout(600);
    await page.evaluate(() => { history.pushState({}, "", "/"); dispatchEvent(new PopStateEvent("popstate")); });
    await settle(page, 900); await shot(page, size, "home-no-spotify");
  },
  settings: async (page, size) => { await page.goto(`${BASE}/settings?mock=1`); await settle(page); await shot(page, size, "settings"); },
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
    // horizontal overflow check
    const overflow = await page.evaluate((w) => document.documentElement.scrollWidth - w, s.ctx.viewport.width).catch(() => 0);
    if (overflow > 0) errors.push(`${s.name}/${name}: horizontal overflow ${overflow}px`);
    await page.close();
  }
  await ctx.close();
}
await browser.close();
if (errors.length) {
  console.log("\nISSUES:\n" + errors.join("\n"));
  process.exitCode = 1;
}
