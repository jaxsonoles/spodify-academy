# Learning science

The research behind Spodify Academy's learning loop: what helps people keep what
they heard in a 45–250 minute podcast, and what that means for the product.
Each claim has a citation and a link to where it was checked. Effect sizes
appear only where a primary abstract or a meta-analysis confirmed them.
Section 4 lists the concrete changes to `ARCHITECTURE.md` and `API.md`.

---

## 1. TL;DR: principles ranked for this app

Ranked by strength of evidence × impact on Spodify Academy.

| # | Principle | Evidence | What it means here |
|---|---|---|---|
| 1 | **Retrieval practice** (testing effect) | Very strong; several meta-analyses | The quiz is how people learn here, not only how they are graded. Every episode gets one. |
| 2 | **Spacing + successive relearning** | Very strong | Every question becomes an FSRS card. Misses are re-asked in the same session, then come back over days and weeks. |
| 3 | **Feedback that shows the correct answer** | Strong | Every answer reveals the right answer, the explanation and the quote. "Wrong" with no answer is useless. |
| 4 | **Effortful recall beats recognition** | Strong | More short-answer questions; "recall first, then show choices" for MCQs in review. |
| 5 | **Fluency illusions / learning vs. performance** | Strong | Hide the study guide until after the first quiz. Measure learning with delayed review accuracy. |
| 6 | **Confidence + hypercorrection** | Strong (lab) | Collect confidence before feedback. Use it in the FSRS rating and the calibration chart. |
| 7 | **Mixed question levels / elaboration** | Moderate–strong | Keep the `deep` tier (why/how/apply). Fact questions alone don't build understanding. |
| 8 | **Listening is a weak encoder; attention fades over long audio** | Moderate | Free-recall "brain dump" after listening. Short quiz sittings. Quiz only what was actually heard. |
| 9 | **Habit cues, one reminder, repairable streaks** | Moderate (habit), emerging (streaks/notifications) | One push a day at a time the user picks, skipped if they already studied. Streaks with a freeze. |
| 10 | **Interleaving** | Moderate overall, **weak for text/verbal material** | Mixing subjects in review is fine but isn't worth building anything for. |

Optional, lower priority: **pretesting** (prequestions before the unheard rest
of an episode).

---

## 2. Principles: evidence → design

### 2.1 Retrieval practice (testing effect)

**Evidence.** Students who were tested on a passage remembered much more of it
2 days and 1 week later than students who restudied it. Restudying won only on a
5-minute test, and it made students *more* confident
([Roediger & Karpicke 2006](https://pubmed.ncbi.nlm.nih.gov/16507066/)).
Dunlosky et al. rated ten study techniques. Practice testing was one of only two
"high utility" ones; rereading, highlighting and summarizing were rated "low"
([Dunlosky et al. 2013](https://doi.org/10.1177/1529100612453266)). Meta-analyses
find medium-to-large effects of testing over restudy
([Rowland 2014](https://pubmed.ncbi.nlm.nih.gov/25150680/);
[Adesope et al. 2017](https://doi.org/10.3102/0034654316689306)). Retrieval also
beat concept mapping on inference questions
([Karpicke & Blunt 2011](https://pubmed.ncbi.nlm.nih.gov/21252317/)).

**Design.** The quiz is the product; the guide is a reference. Retakes should
ask **new** questions on the same concepts. They already generate new questions,
but they don't yet aim at the same concepts on purpose (§3). Tested knowledge
transfers moderately to new questions and formats
([Pan & Rickard 2018](https://sc-pan.github.io/pdf/PR_2018.pdf)), so varied
wording builds knowledge that doesn't depend on one phrasing.

### 2.2 Spacing and successive relearning

**Evidence.** In a review of 317 experiments, spaced practice beat massed
practice. The best gap between sessions grows with how long you need to remember
([Cepeda et al. 2006](https://pubmed.ncbi.nlm.nih.gov/16719566/)). In a study of
more than 1,350 people, the best gap was about 20–40% of a 1-week retention
interval and about 5–10% of a 1-year one
([Cepeda et al. 2008](https://pubmed.ncbi.nlm.nih.gov/19076480/)). Delaying the
*first* retrieval a little matters more for long-term retention than the shape
of the later schedule ([Karpicke & Roediger 2007](https://doi.org/10.1037/0278-7393.33.4.704)).
A meta-analysis found spaced retrieval far better than massed (g = 0.74). It found
no reliable advantage for expanding intervals over equal ones (g = 0.03)
([Latimier, Peyre & Ramus 2021](https://link.springer.com/10.1007/s10648-020-09572-8)).
Rawson & Dunlosky collected more than 100,000 recall responses. Their advice:
recall each item correctly **3 times** in the first session, then **relearn it 3
times** at widely spaced intervals. Relearning had "pronounced effects on
long-term retention with a relatively minimal cost"
([Rawson & Dunlosky 2011](https://pubmed.ncbi.nlm.nih.gov/21707204/)).

**Design.**
- FSRS handles the spacing; no hand-built expanding schedule is needed.
- **First quiz timing:** best a few hours to about 1 day after finishing the
  episode, not required straight away. Always allow quizzing immediately, since
  a quiz taken beats a better-timed one that never happens. Episodes found by the
  Spotify sync appear in the *next* daily reminder rather than a push right away.
- **In-session relearning:** re-ask every missed question once at the end of the
  session, with a maximum of 2 re-asks. This is the cheap part of the Rawson &
  Dunlosky criterion; FSRS supplies the spaced relearning. It replaces py-fsrs's
  default minute-scale learning steps (1 min, 10 min)
  ([py-fsrs docs](https://open-spaced-repetition.github.io/py-fsrs/fsrs.html)).
  Those steps assume the user comes back within minutes; this app runs daily
  sessions. See §4.1.

### 2.3 Feedback: show the answer, explain it, point to the source

**Evidence.** Telling learners only right or wrong gave no benefit over no
feedback. Giving the correct answer after an error improved retention a week
later ([Pashler et al. 2005](https://www.yorku.ca/ncepeda/publications/PCWR2005.pdf)).
After MCQ tests, feedback raises later correct recall and reduces how often
learners repeat the wrong options they saw
([Butler & Roediger 2008](https://pubmed.ncbi.nlm.nih.gov/18491500/)). Delayed
feedback beat immediate feedback in some lab work
([Butler, Karpicke & Roediger 2007](https://doi.org/10.1037/1076-898X.13.4.273)),
but the timing effect is mixed across studies. Making errors and then getting
corrective feedback helps learning in general
([Metcalfe 2017](https://pubmed.ncbi.nlm.nih.gov/27648988/)).

**Design.** Keep **immediate** per-question feedback: answer, explanation, quote,
timestamp. The light "delayed" pass comes for free from the finish-screen list of
misses and the end-of-session re-ask. On a miss, show a **"Replay this moment"**
link to `timestamp_s` (`&t=` for YouTube; for Spotify, open the episode).

### 2.4 Effortful recall beats recognition

**Evidence.** The testing effect is larger after recall tests than after
recognition tests ([Rowland 2014](https://pubmed.ncbi.nlm.nih.gov/25150680/)).
With feedback, short-answer practice beat MCQ on a final test 3 days later
([Kang, McDermott & Roediger 2007](https://www.gwern.net/docs/spaced-repetition/2007-kang.pdf)).
MCQs can plant false knowledge: the wrong options get remembered as answers
([Roediger & Marsh 2005](https://profiles.wustl.edu/en/publications/the-positive-and-negative-consequences-of-multiple-choice-testing/)).
MCQs still work well as practice when the wrong options are *plausible
competitors* ([Little & Bjork 2015](https://doi.org/10.3758/s13421-014-0452-8)).
Learners grading their own short answers tend to be overconfident. Checking a
response against the separate ideas in the model answer ("idea units") reduces
that overconfidence ([Dunlosky, Hartwig, Rawson & Lipko 2011](https://doi.org/10.1080/17470218.2010.502239)).

**Design.** Shift the type mix toward short answer. Make review MCQs
**recall-first**: choices stay hidden until the user taps, which is a UI-only
change. Require competitive distractors. Self-grade with a `key_points` checklist
instead of a gut call. Details in §4.2–4.4.

### 2.5 Fluency illusions: learning vs. performance

**Evidence.** Learners mistake fluency and current performance for learning, so
they prefer rereading and cramming over the techniques that work
([Bjork, Dunlosky & Kornell 2013](https://pubmed.ncbi.nlm.nih.gov/23020639/)).
Performance during practice is "often an unreliable index" of lasting learning
([Soderstrom & Bjork 2015](https://doi.org/10.1177/1745691615569000)).
Difficulties that trigger retrieval, such as spacing, testing and varied
practice, slow apparent progress but improve retention
([Bjork & Bjork 2011](https://bjorklab.psych.ucla.edu/wp-content/uploads/sites/13/2016/04/EBjork_RBjork_2011.pdf)).

**Design.** **Lock the study guide** until the first attempt or brain dump is
done, with a "Show anyway" link. Reading it first turns the quiz into a fluency
exercise. The first-quiz score is *performance*; delayed review accuracy and
FSRS retention are *learning*, so base subject grades on those (§4.7). In-app
copy should say plainly that missing questions is part of how this works.

### 2.6 Confidence, calibration and hypercorrection

**Evidence.** Errors made with **high confidence** are more likely to be
corrected after feedback than errors made with low confidence
([Butterfield & Metcalfe 2001](https://doi.org/10.1037/0278-7393.27.6.1491)).
The effect lasts a week, but high-confidence errors also tend to **come back**
once the correct answer is forgotten
([Butler, Fazio & Marsh 2011](https://pubmed.ncbi.nlm.nih.gov/21989771/)).

**Design.**
- Collect confidence (1–3) **before** feedback. The API already does this.
- Make the feedback for a high-confidence miss more prominent ("You were sure,
  and it's actually…"). That surprise is what hypercorrection depends on.
- **Don't put high-confidence misses first** in review ordering. Low-confidence
  errors are corrected *less* often, so if anything they need more help. Both
  rate `Again`, so FSRS brings them back soon either way. Keep `overconfident` as
  a calibration stat.
- Confidence feeds the FSRS rating (§4.1). A correct guess is a weak memory.

### 2.7 Mixed question levels and elaboration (the `deep` tier)

**Evidence.** Elaborative interrogation (asking "why is this true?") and
self-explanation were rated moderate utility
([Dunlosky et al. 2013](https://doi.org/10.1177/1529100612453266)). Practicing
facts did not improve performance on higher-order questions. Higher-order and
mixed quizzes did, and mixed quizzes helped both kinds
([Agarwal 2019](https://retrievalpractice.org/blooms), *J. Educ. Psych.* 111(2)).
Producing an answer beats reading it, the generation effect
([Slamecka & Graf 1978](https://andymatuschak.org/prompts/Slamecka1978.pdf)).
A meta-analysis of 86 studies confirmed it
([Bertsch et al. 2007](https://pubmed.ncbi.nlm.nih.gov/17645161/)).

**Design.** Keep all three tiers, but give `deep` more weight and `detail` less
(§4.3). Detail questions (said once or twice) are fun and test attention, but
they are the most likely to be forgotten and the least likely to transfer. They
also add the most review load. Let the user **suspend** a card they don't care
about.

### 2.8 Learning from audio specifically

**Evidence.** Students who heard a podcast of a primary source scored worse on a
quiz than students who read it
([Daniel & Woody 2010](https://doi.org/10.1080/00986283.2010.488542)). Listening
produced **more mind wandering and poorer memory** than reading
([Varao Sousa, Carriere & Smilek 2013](https://pmc.ncbi.nlm.nih.gov/articles/PMC3842750)).
Another study found no comprehension difference between audiobook and e-text,
tested immediately and 2 weeks later
([Rogowsky, Calhoun & Tallal 2016](https://journals.sagepub.com/doi/abs/10.1177/2158244016669550)).
The evidence is mixed, but none of it says listening alone is enough. In a
lecture, mind wandering rose and memory fell as time went on
([Risko et al. 2012](https://moodle2.units.it/pluginfile.php/213135/mod_folder/content/0/mindwondering.pdf)).
**Short tests spread through an online lecture** reduced mind wandering and
improved learning ([Szpunar, Khan & Schacter 2013](https://doi.org/10.1073/pnas.1221764110)).

**Design.**
- **A 2-minute brain dump** comes before the first quiz on an episode. It is
  optional but on by default: "What do you remember? Big ideas, names, numbers."
  This is free recall, the most effortful kind of retrieval. Then show
  `key_ideas` as a checklist for the user to tick what they got. Don't grade it.
- **Short sittings:** at most about 15 questions per sitting (5–8 minutes). Split
  episodes over 90 minutes into parts of about 60 minutes each.
- **Quiz what was heard:** for Spotify `in_progress` episodes, only `[0, resume_ms]`.
- Spread questions **evenly across the timeline**. Late-episode material is
  remembered worst, so it benefits most from being tested.

### 2.9 Habit, reminders and streaks

**Evidence.** In a daily-behavior study, automaticity took **18–254 days** to
plateau (about 66 on average). **Missing one day "did not materially affect"**
habit formation ([Lally et al. 2010](https://doi.org/10.1002/ejsp.674)). If-then
plans ("after X, I will Y") improved goal attainment, d = .65 across 94 tests
([Gollwitzer & Sheeran 2006](https://doi.org/10.1016/S0065-2601(06)38002-1)).
Showing an intact streak increases continued engagement. Highlighting a
**broken** streak makes people drop off, and that effect is weaker when the streak
can be **repaired** ([Silverman & Barasch 2023](https://doi.org/10.1093/jcr/ucac029)).
Duolingo found that a new reminder template boosts response for a while, then
the novelty wears off. They rotate templates with a bandit algorithm
([Yancey & Settles 2020](https://research.duolingo.com/papers/yancey.kdd20.pdf)).
Users already get many notifications: 63.5 a day on average in one in-situ study
([Pielot, Church & de Oliveira 2014](https://ic.unicamp.br/~oliveira/doc/MHCI2014_An-in-situ-study-of-mobile-phone-notifications.pdf)).
Relearning with sleep between sessions sped up relearning and improved retention
([Mazza et al. 2016](https://doi.org/10.1177/0956797616659930)). That is one
study, so it only supports evening as a default.

**Design.** At most one push a day, skipped if the user has already studied.
Tie the reminder to a cue the user names. Make the message specific and rotate
its wording. Back off when reminders are ignored. Set a low bar for a streak day,
give automatic freezes, and never show "streak lost". Details in §4.8–4.9.

### 2.10 Interleaving

**Evidence.** Interleaving painters' works beat blocking for learning each
artist's style ([Kornell & Bjork 2008](https://pubmed.ncbi.nlm.nih.gov/18578849/)).
A meta-analysis found the benefit depends on **telling similar categories
apart**. It advised caution for **expository texts and words**
([Brunmair & Richter 2019](https://pubmed.ncbi.nlm.nih.gov/31556629/)).

**Design.** Mixing subjects in the daily review is harmless and comes free with
due-ordering. Most of its benefit is really spacing. Build nothing extra for it,
and keep the `subject_id` filter.

### 2.11 Pretesting (optional)

Prequestions answered *wrongly* before reading still improved later learning,
compared with extra study time
([Richland, Kornell & Kao 2009](https://pubmed.ncbi.nlm.nih.gov/19751074/)).
**Later:** offer 3 ungraded prequestions on the unheard part of an episode.

---

## 3. Feature map

| Principle | Feature | Status |
|---|---|---|
| Retrieval practice | Episode quiz generated from the transcript | Implemented |
| Retrieval practice / transfer | Retakes generate new questions | Implemented (new facts and angles; not deliberately re-testing the same concepts) |
| Spacing | Every question becomes an FSRS card; daily review session | Implemented |
| Spacing | FSRS `desired_retention = 0.9`, no same-day learning/relearning steps, max interval 365 days | Implemented |
| Successive relearning | End-of-session re-ask of misses; only the first answer counts | Implemented (backend accepts re-asks; the frontend re-asks each miss once) |
| Feedback | Correct answer, explanation, quote and timestamp after each answer | Implemented |
| Feedback | Timestamp pinned to the transcript segment that contains the quote | Implemented |
| Feedback / audio | Finish screen lists misses | Implemented |
| Feedback / audio | "Replay this moment" link to `timestamp_s` | Planned (the timestamp is shown, not linked) |
| Recall > recognition | Type mix 60/40 MCQ/short | Implemented (60/40 rather than 55/45) |
| Recall > recognition | Recall-first MCQ in review (choices hidden until tap) | Implemented (frontend) |
| Recall > recognition | Competitive distractors from the episode; correct choice not the longest | Implemented (prompt; measured in `docs/QUALITY_REPORT.md`) |
| Self-grading accuracy | Idea-unit checklist from `key_points` (`key_points_hit`) | Implemented (backend + frontend) |
| Fluency illusions | Study guide locked until the first attempt, with "Show anyway" | Implemented (frontend; unlocks on the first finished attempt) |
| Learning vs. performance | Subject grade from delayed review accuracy; retention shown | Partly: retention is shown; the grade is still the quiz average (Planned) |
| Hypercorrection / calibration | Confidence before feedback; emphasized high-confidence misses; calibration stats; no "overconfident first" ordering | Implemented |
| Confidence → memory strength | Answer → FSRS rating mapping (§4.1) | Implemented |
| Elaboration / mixed levels | Tiers 35/35/30 core/detail/deep; why/how deep prompts | Implemented (35/35/30, not 35/30/35: the user wants a strong detail tier) |
| Load control | Suspend a card | Implemented (backend + frontend) |
| Audio / free recall | 2-minute brain dump + key-ideas checklist | Implemented (frontend, client-side only: the result isn't stored; `POST /api/episodes/{id}/recall` is Planned) |
| Audio / attention | At most 15 questions per sitting; part quizzes for episodes over 90 min | Planned (quizzes run up to 25 questions in one sitting) |
| Audio / attention | Questions spread across the whole timeline | Implemented (prompt) |
| Audio | Quiz only `[0, resume_s]` for in-progress Spotify episodes | Implemented |
| Habit | Daily push at the chosen time, max 1/day, skipped if studied and nothing due | Implemented; the user-named cue (`reminder_cue`) is Planned |
| Notification fatigue | 6 rotating, specific templates; every other day after 3 ignored pushes | Implemented; "stop after 7 + in-app banner" is Planned |
| Notification fatigue | Spotify discoveries folded into the daily push | Implemented |
| Streaks | Low daily bar, weekly freeze, no "streak lost" | Planned (a streak day is any answer; no freezes yet) |
| Interleaving | Mixed-subject review, consecutive questions from different episodes where possible | Implemented |
| Pretesting | Prequestions for the unheard remainder | Planned (later) |

---

## 4. Recommended changes to the current design

**[HV-LC]** = high value, low complexity (do in MVP). **[MC]** = medium complexity.

### 4.1 FSRS settings and rating mapping (`srs.py`) [HV-LC]

- `desired_retention = 0.9`, adjustable from 0.80 to 0.95 in settings. This is the
  FSRS and Anki default. Anki's manual says that above 90% "the workload
  increases very quickly" and recommends staying below 97%
  ([Anki manual](https://docs.ankiweb.net/deck-options.html)). The optimum varies
  by user, and too low a target also raises workload through relearning
  ([FSRS wiki](https://github.com/open-spaced-repetition/fsrs4anki/wiki/The-optimal-retention)).
- Use FSRS rather than SM-2. In the open benchmark (about 10k Anki users, about
  727M reviews), FSRS predicts recall much better. SM-2 doesn't natively output
  recall probabilities and needed extra formulas to be benchmarked at all
  ([srs-benchmark](https://github.com/open-spaced-repetition/srs-benchmark);
  [explainer](https://expertium.github.io/Benchmark.html)).
- `learning_steps=()`, `relearning_steps=()`, `maximum_interval=365`.
- **Answer → rating.** `Hard` is a *passing* grade. Using it for a wrong answer
  makes intervals "unreasonably high" (Anki manual).

  | Response | FSRS rating |
  |---|---|
  | Wrong (MCQ incorrect, or short self-graded 0) | `Again` |
  | Short self-graded 0.5 | `Hard` |
  | Correct, confidence 1 (guess) | `Hard` |
  | Correct, confidence 2 | `Good` |
  | MCQ correct, confidence 3 | `Good` (recognition is easier than recall; no `Easy` from MCQ) |
  | Short correct (1), confidence 3 | `Easy` |

- Only the **first** answer to a card in a session updates FSRS. End-of-session
  re-asks are practice only, so they don't inflate stability.
- "Retake missed" attempts, and any answer to a card already reviewed earlier
  the same local day, are also practice only. Getting a question right a minute
  after seeing its answer says nothing about long-term memory.

### 4.2 Review session (`POST /api/review/session`) [HV-LC]

- **Change the ordering** from "high-confidence misses first, then most overdue"
  to **lowest current retrievability first**, with a light shuffle so one episode's
  cards don't cluster. Update the matching line in `ARCHITECTURE.md`'s
  "Learning loop" too.
- Default `limit` = `min(daily_goal, due)`; keep `daily_goal = 20` (about 5–8
  minutes). For a backlog, show "N more due" without guilt copy.
- Re-ask misses at the end of the session (§2.2). The player needs to append
  them; the server ignores them for FSRS.
- Suspended cards are excluded. This needs a new `cards.suspended` flag and
  `POST /api/questions/{id}/suspend`.
- Recall-first MCQ needs no API change: the frontend hides `choices` until the
  user taps.

### 4.3 Quiz generation (`prompts.py`) [HV-LC]

- Tier mix **35/30/35** core/detail/deep, from 35/40/25. Type mix about **55/45**
  MCQ/short, from 70/30.
- Distractors must be plausible and drawn from the same episode or domain. No
  "all of the above" and no joke options.
- `deep` questions use why/how/apply phrasing, and explanations answer *why*.
- Spread questions across the whole timeline.
- `key_points`: 2–4 separate, checkable idea units per short answer.
- Keep `clamp(round(minutes / 8) + 6, 10, 30)` as the episode total, but
  **deliver at most 15 per sitting** (§4.5).

### 4.4 Self-grading (`POST /api/attempts/{id}/self-grade`) [HV-LC]

Add an optional `key_points_hit: number[]`. The server derives `score` (all = 1,
at least half = 0.5, otherwise 0) unless an explicit `score` is sent. The UI shows
checkboxes, not three buttons.

### 4.5 Long and partial episodes [MC]

- `POST /api/episodes/{id}/quiz` gains `range_s?: [number, number]`. For
  `in_progress` Spotify episodes, the default is `[0, resume_ms / 1000]`.
- Episodes over 90 minutes get per-part quizzes of about 60 minutes each, one per
  sitting. `EpisodeDetail.quizzes` already allows several.

### 4.6 Brain dump [HV-LC for the UI; MC if model-scored]

New step before the first episode attempt:
`POST /api/episodes/{id}/recall { text: string, ideas_hit: number[] }` →
`{ ok: true }`. Show "You recalled 4/7 key ideas" on the episode. Don't grade it.
Model scoring of the free text comes later.

### 4.7 Guide gating and grades [HV-LC]

- The UI hides `EpisodeDetail.guide` until the first attempt or brain dump is
  done, with a "Show anyway" link.
- Subject `grade` = accuracy on reviews at least 1 day after first exposure. Fall
  back to the quiz average until there are 10 or more such reviews. `retention`
  stays FSRS retrievability.

### 4.8 Reminders (`scheduler.py`, settings) [HV-LC]

- At most 1 per day, at `reminder_time` in `timezone`. Skip it if `studied_today`,
  or if `due_count == 0` and no quiz is ready.
- Content: "After dinner: 14 cards, ~5 min · Huberman Lab". Rotate about 6
  templates, never repeating the last one sent.
- New settings: `reminder_cue: string | null` (onboarding asks "when will you
  review? e.g. after dinner"). Also an internal count of ignored days. After 3
  ignored days, remind every other day. After 7, stop pushing and show an in-app
  banner until the next study day.
- Spotify-sync discoveries fold into the daily push. A push for a quiz the user
  started generating ("your quiz is ready") doesn't count toward the cap.

### 4.9 Streaks (`grades.py`, `/api/home`) [HV-LC]

- A study day = at least 10 answers, or all due cleared. The 20-question daily
  goal stays a target, not the streak bar.
- Earn 1 freeze per 7 study days, hold at most 2, and apply them automatically.
  Add `streak_freezes: number` to `/api/home`.
- Never show "streak broken". When it resets, show "Day 1 · Longest: N".

### 4.10 Leave alone

No custom expanding schedule, no interleaving-specific logic, no artificially
delayed feedback. Pretesting comes later.

---

**Source notes.** Links were checked during research in Dec 2026. Where only an
abstract was available, the claims stay within it. Specific numbers come from the
cited abstracts or records: Cepeda 2008 (20–40% / 5–10%), Latimier 2021 (g =
0.74 / 0.03), Rawson & Dunlosky 2011 (3 + 3), Gollwitzer & Sheeran 2006
(d = .65), Lally 2010 (18–254 days), Pielot 2014 (63.5/day). The "about 66 days"
figure is from UCL's summary of Lally et al.
