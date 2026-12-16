# Design

Spodify Academy should feel like a Spotify screen that happens to be about
quizzes and grades: dark, dense, artwork-led, with one green action per screen.
We borrow Spotify's visual grammar, never its logo or wordmark. The app name is
**Spodify Academy** (short name **Academy**).

Primary target: iPhone Safari as an installed PWA (390×844). Secondary: desktop
web at 1440×900. Screenshots of every screen with real data live in
`docs/screenshots/` (`npm run screenshots:live`, plus `overview.png` for the
README); mock-mode shots of every state live in `docs/screenshots/dev/`
(`npm run screenshots`, see below).

## Stack

| Concern | Choice |
|---|---|
| Framework | React 18, TypeScript 5.9, Vite 6 |
| Routing | react-router-dom 6 (`createBrowserRouter`, lazy page chunks) |
| Server state | @tanstack/react-query 5 (job polling, cache invalidation) |
| Icons | lucide-react |
| Font | Figtree via @fontsource, weights 400/500/700/800 (self-hosted) |
| Styling | Plain CSS with custom properties, no UI kit (`src/styles/*.css`) |
| PWA | Hand-written `public/manifest.webmanifest` + `public/sw.js` |

## Tokens (`src/styles/tokens.css`)

| Token | Value | Use |
|---|---|---|
| `--bg-base` | `#000000` | Desktop app frame, tab bar fade |
| `--bg` | `#121212` | Page background, panels |
| `--bg-elevated` | `#1f1f1f` | Sheets, card hover |
| `--bg-elevated-2` | `#181818` | Panels, settings cards |
| `--bg-hover` / `--bg-hover-2` | `#282828` / `#2a2a2a` | Hover, inputs |
| `--bg-highlight` | `#333333` | Art placeholder, focused input |
| `--bg-tinted` | `rgba(255,255,255,.07)` | Chips, stat tiles |
| `--text` | `#ffffff` | Primary text |
| `--text-subdued` | `#b3b3b3` | Secondary text |
| `--text-muted` | `#a7a7a7` | Tertiary |
| `--green` | `#1ed760` | Primary actions, correct, A grades; text on it is `#000` |
| `--green-dark` | `#1db954` | Pressed green |
| `--red` | `#f15e6c` | Wrong answers, D/F grades, destructive |
| `--amber` | `#ffa42b` | C grades, streak flame, overconfidence |
| `--blue` | `#3d91f4` | B grades, short-answer feedback |
| `--radius-card` | `8px` | Cards, panels, tiles |
| `--radius-img` / `-sm` | `6px` / `4px` | Artwork |
| `--radius-pill` | `9999px` | Buttons, chips, badges |

Type: Figtree. Headings 800 weight, `letter-spacing: -0.02em`, tight line
height. Body 14px on mobile, 15px on desktop. Inputs are 16px so iOS never zooms.

Grade colors: A → green, B → blue, C → amber, D/F → red (`lib/color.ts`).
Subject colors are Spotify genre-card hues (`#8d67ab`, `#e8115b`, `#ba5d07`,
`#27856a`, `#1e3264`, `#509bf5`, …).

Motion: buttons and cards scale to 0.96–0.98 on press; correct choice pops,
wrong choice shakes; feedback sheet slides up (`--ease-out`); progress bars
animate width; results ring fills while the score counts up, the grade badge
springs in, confetti at 80%+. Everything respects `prefers-reduced-motion`.
Hover-only effects are wrapped in `@media (hover: hover)` so they don't stick
on iOS.

## Layout

- **Mobile (< 960px)**: document scroll. Fixed bottom tab bar (Home, Search,
  Review, Library) on a black gradient, safe-area aware. Profile is the avatar
  in the Home header. Detail pages get a floating back button.
- **Desktop (≥ 960px)**: Spotify's black frame with 8px gutters. Left sidebar
  (300px): a nav panel (Home, Search & add, Review with due count) and a
  "Your Library" panel listing subjects (or quizzed episodes) with grade
  badges. Main panel scrolls independently and has a sticky top bar (back /
  forward, avatar) that fills with the page color once you scroll past the hero.
- **Now generating bar**: while a quiz job runs, a mini player sits above the
  tab bar (mobile) or across the bottom of the frame (desktop): artwork, title,
  stage + message, an equalizer animation and a progress line. Tapping it opens
  the episode. It hides itself on that episode's own page, which shows the full
  progress card instead.
- **iOS standalone**: the status bar is `black-translucent`, so everything pads by
  `env(safe-area-inset-top)` and a fixed scrim of that height keeps scrolled
  content out from under the clock (Shell, and a sticky one on Results). Page
  bottoms pad for the tab bar plus, while a job runs, the now-generating bar.
- No horizontal scroll at 375px. Tap targets are at least 44px (chips are 32px
  visually with an enlarged hit area).

## Components (`src/components`)

| Component | Notes |
|---|---|
| `Shell` | Sidebar, tab bar, top bar, now-generating bar, `useChrome()` for the top bar's title/color, `MobileBack` |
| `Toasts` | Global toast stack (`lib/toast.ts`), white Spotify-style; errors tinted red. Query/mutation errors toast automatically |
| `PlayButton` | Green circle (44/56/64px), spinner when busy, custom icon |
| `Grade` | Small colored square badge (`sm`, `lg`, `xl`) |
| `EpisodeCard` | Shelf card: artwork, 2-line title, show, quiz status (grade, "Generating", or one-tap "Make quiz") |
| `QuickItem` | Compact 2-column item (Spotify home top grid), used for Continue learning |
| `SubjectTile` | Genre-card tile in the subject color with a rotated grade block |
| `EpisodeRow` / `SubjectRow` | Library list rows |
| `Ring`, `CountUp`, `Sparkline`, `Heatmap` | Inline SVG data viz, no chart library |
| `Modal` | Bottom sheet on mobile, centered dialog on desktop; `Confirm` builds on it |
| `Segmented`, `Switch`, chips | Form controls |
| Skeletons | Shimmering gray blocks shaped like the content (`Skel`, `ShelfSkeleton`, `ListSkeleton`, `HeaderSkeleton`) |

Gradient headers: detail pages paint `--hero` from the artwork's dominant color
(`useDominantColor`: a 24×24 canvas sample, needs CORS, falls back to the
subject color), toned so white text stays readable, fading to `#121212`.

## Screens (`src/pages`)

| Route | Screen | API |
|---|---|---|
| `/` | Home: greeting, filter chips (All / To quiz / Quizzed / Subjects), Spotify connect banner, Daily review card (due count, green play, streak, daily-goal ring), Continue learning grid, Recently played shelf with one-tap Make quiz, Your subjects tiles. Handles `?spotify=connected|error` | `GET /home`, `GET /spotify/login`, `POST /spotify/sync`, `POST /episodes/{id}/quiz` |
| `/search` | Add a podcast, three modes: YouTube link (validate, paste, import), Search podcasts (show → episode → import), From Spotify (unquizzed list + Sync). Subject tiles below | `POST /import/youtube`, `GET /search/podcasts`, `GET /search/episodes`, `POST /import/rss`, `GET /episodes?filter=unquizzed`, `POST /spotify/sync` |
| `/episodes/:id` | Episode: gradient hero, subject chip (change or create subject), green button (Generate / Start / Retake), more menu (fresh question set, recall first, open in Spotify/YouTube, remove). Generation card with stages, live message, progress, rotating learning tips. Attempts, study guide tabs (Summary, Key ideas, Glossary, Takeaways), description, searchable transcript. The study guide is **locked until the first finished attempt** ("Quiz yourself first — testing before re-reading makes it stick", with a "Show anyway" link remembered per episode) | `GET/PATCH/DELETE /episodes/{id}`, `POST /episodes/{id}/quiz`, `GET /jobs/{id}` (every 2s), `GET /episodes/{id}/transcript`, `POST /quizzes/{id}/attempts` |
| (overlay) | Recall first: 2-minute timer and free-recall box, then a key-ideas checklist, then start quiz. Offered once, automatically, when you start the **first** attempt on an episode ("Skip, start the quiz"); afterwards it's in the more menu. Client-side only | — |
| `/play/:attemptId` | Quiz player, full screen like Now Playing: progress bar, n / N, tier label, origin episode (reviews), MCQ choices or short answer, confidence segmented control (default Fairly sure), Check. In **review** sessions MCQ choices stay hidden behind "Try to recall the answer first" until "Show choices" (Space). Feedback sheet: verdict, answer, explanation, quote with timestamp, ⋯ menu with "Don't ask me this again" (toast with Undo). Short answers: your answer vs model answer, then a **key-points checklist** ("Which of these did you get?") and Done; the server derives Got it / Partly / Missed from the ticks (three buttons only when a question has no key points). After the last question, misses (score < 1) are **re-asked once** behind a "One more go at the ones you missed" interstitial (amber progress, "Second go" pill); re-asks are practice and don't change the score. Keys: 1–4 choose, Enter check/continue, 1–n tick key points, Enter done, Space show choices, Esc exit (with confirm) | `POST /attempts/{id}/answer`, `/self-grade`, `/finish`, `POST /cards/{id}/suspend` |
| `/results/:attemptId` | Results: ring + count-up, letter grade, streak, next review, subject grade, by-tier bars, overconfident note, "Second go: n of m misses fixed", missed questions (each tagged with how the re-ask went), Retake missed, Done | `GET /attempts/{id}`, `POST /quizzes/{id}/attempts {only_missed_from}` |
| `/review` | Daily review: due count, start (most-forgotten first, interleaved), due by subject with per-subject review, how review works. Nothing due → "All caught up" with the next due time (the session endpoint answers 404 then; starting anyway shows a friendly toast, never an error) | `GET /review/summary`, `POST /review/session` |
| `/library` | Your Library: Subjects / Episodes chips, filter, search, sort | `GET /subjects`, `GET /episodes` |
| `/subjects/:id` | Subject: gradient hero, grade / average / retention / due, score-history sparkline, numbered episode list, review this subject, rename/recolor, merge | `GET/PATCH /subjects/{id}`, `POST /subjects/{id}/merge`, `POST /review/session {subject_id}` |
| `/profile` | Stats: streaks, accuracy, 12-week heatmap, calibration ("When you're Certain you're right 92% of the time"), by level, score history | `GET /stats` |
| `/settings` | Spotify connect/disconnect/sync, AI provider + API key, model, questions per quiz, daily goal, reminder toggle/time/timezone, enable notifications (iOS Home Screen guidance), send test | `GET/PUT /settings`, `POST /push/subscribe`, `/push/unsubscribe`, `/push/test` |

Starting any quiz stores its questions in `sessionStorage` (`lib/session.ts`), so
the player survives a reload. Jobs are watched app-wide by `JobsProvider`
(`hooks/jobs.tsx`): it polls `GET /jobs?active=true` (2s while anything runs,
30s otherwise), and when a job leaves the list it fetches it, refreshes data,
and shows a "Quiz ready" toast with an Open action.

## PWA

- `manifest.webmanifest`: standalone, portrait, `#121212`, icons 192/512 plus
  maskable 192/512, SVG; shortcuts to Review and Add.
- `apple-touch-icon.png` (180, full-bleed; iOS rounds it). Icons are drawn in
  `scripts/icons.mjs` (green rounded square, black mortarboard over a soundwave)
  and rasterized with Playwright: `npm run icons`.
- `sw.js`: precaches the shell, network-first for navigations with offline
  fallback, cache-first for `/assets/*` and `/icons/*`, never touches `/api/*`.
  Handles `push` (JSON `{title, body, url, tag}`) and `notificationclick`
  (focus an open window and navigate, else open one). Registered in production
  builds only.

## Mock mode

`VITE_MOCK=1` (or `?mock=1` on any URL, sticky for the tab; `?mock=0` clears)
swaps `fetch` for an in-memory fake of the whole API in `src/mock/`: four
subjects, ten episodes from made-up shows with generated cover art, a 10-question
quiz with mixed MCQ/short answers, review sessions, simulated job progress, and
stats. It also mirrors re-asks (`repeat: true`), key-point self-grading, card
suspend, and the 404 when nothing is due. Episode 8 has a quiz but no attempt
(locked guide, recall offered). Add `?nodue=1` (sticky for the tab, `?nodue=0`
clears) to see the "All caught up" states. The mock is loaded by dynamic import, so it is a separate chunk. To remove
it, delete `src/mock/` and the `isMock()` branch in `src/api/client.ts`.

## Commands

```bash
cd frontend
npm install
npm run dev          # http://127.0.0.1:5173, proxies /api → 127.0.0.1:8980
npm run dev:mock     # same, with the fake API
npm run build        # tsc --noEmit + vite build → frontend/dist (served by the backend)
npm run icons        # re-render PWA PNG icons
BASE=http://127.0.0.1:5173 npm run screenshots   # needs a running dev:mock server
npm run screenshots:live   # real data from the live app on :8980 → docs/screenshots/
                           # (starts one attempt and answers one MCQ + one short answer)
```
