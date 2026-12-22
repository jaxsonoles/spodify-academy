# Quiz quality report: real podcasts, real Opus

End-to-end run on 2026-12-16 against the real data dir (`data/`), through the
HTTP API only. The `claude` CLI ran `--model opus` on the subscription, with two
quiz jobs at a time. The five episodes in `data/fixtures/INDEX.md` were imported
three ways: YouTube URL (Huberman, Lex, Rest Is History), podcast search + RSS
with a publisher transcript (Acquired), and podcast search + RSS where the
transcript came from a YouTube caption search (Freakonomics).

## Summary

| Episode | Length | Transcript | Words | Qs | Tiers core/detail/deep | Types mcq/short | Gen time (final) | Quotes verbatim |
|---|---|---|---|---|---|---|---|---|
| Freakonomics 698: Is Happiness the Wrong Goal? | 60 min | YouTube captions (found via RSS import → search) | 8,866 | 14 | 5 / 5 / 4 | 8 / 6 | 1:51 | 14/14 |
| The Rest Is History 729: Watergate (Part 1) | 99 min (YouTube cut) | YouTube captions | 18,291 | 18 | 6 / 7 / 5 | 11 / 7 | 2:07 | 18/18 |
| Huberman Lab: Dr. Larry Cahill, memory | 127 min | YouTube captions | 23,574 | 22 | 8 / 7 / 7 | 13 / 9 | 2:20 | 22/22 |
| Lex Fridman #504: Russia–Ukraine war | 174 min (YouTube cut) | YouTube manual captions | 30,880 | 25 | 9 / 8 / 8 | 15 / 10 | ~3:19 | 25/25 |
| Acquired: LEGO | 241 min | RSS `<podcast:transcript>` VTT | 39,835 | 25 | 9 / 8 / 8 | 15 / 10 | 4:22 | 25/25 |

Every question count matches `clamp(round(min/8)+6, 10, 25)`, and every mix
matches the 35/35/30 and 60/40 targets exactly. Generation took 2–4.5 minutes
per episode. None of the 104 questions is about a sponsor read or an ad. Every
quote was found word for word in the transcript, and the timestamp was then
pinned to the segment that contains it. Five answers were checked by hand
against the transcript at their timestamps: the Kennedy margins in Texas and
Illinois (RIH), price per brick (Acquired), left/right amygdala (Huberman), the
colostomy study (Freakonomics) and Bremer's first target (RIH). All five were
correct, and each timestamp landed on the passage.

Subjects came out as Neuroscience, Business & Strategy, Military Strategy,
History and Psychology: five distinct departments with no near-duplicates. They
were reused when three episodes were regenerated. Lex got "Military Strategy"
because it was generated before "History" existed. That's a defensible choice
for a current-war episode, so it was left alone.

**Verdict:** The quizzes are good, close to what a careful teacher would write.
Core questions test the episode's actual thesis: the inverted U, sociometer
theory, LEGO's "harmony, not flywheel", Bakhmut syndrome. Detail questions are
specific and meaningful, things said once: the 46,000/9,000 vote margins, the
Lazaroid trial, Sofie's 1,000 kroner, 79 drones for one "barn" tank. Deep
questions apply ideas to new cases (the lonely popular woman, the funeral and
meta-emotions) or explain mechanisms (mold amortization, why post-training
hormone timing isolates consolidation). Distractors mostly come from the
episode itself: a number said nearby, Flextronics or Blackstone, Krueger's
minimum-wage finding, the right finding pinned on the wrong person.

## Problems found and what changed

1. **The correct MCQ choice was usually the longest.** This was the biggest
   problem. In the first run (prompt v1) the correct choice was the longest in
   85% (Huberman), 67% (Acquired) and 73% (Lex) of MCQs, against 25% by chance;
   it averaged 5–11% longer than the mean choice. A test-wise learner could have
   scored well by picking the longest option. *Change:* the prompt now says
   test-wise students pick the longest or most qualified option. It asks for the
   correct choice to be written tightly, distractors to be just as long and
   specific, and at least one distractor to be longer in most questions. Those
   three episodes were regenerated once each. Results with prompt v2: Huberman
   31%, RIH 27%, Freakonomics 38%, Acquired 53%, Lex 67%. Mean length ratios
   are now 1.01–1.05. Where the correct choice is still the longest, it beats the
   longest distractor by only 1–12%, which isn't a usable cue. This is improved
   but not solved for Lex and Acquired. It wasn't regenerated again to save
   usage.
2. **Timestamps were coarse.** The model only sees `[m:ss]` markers about every
   30 s. *Change:* `quizgen` finds each quote in the transcript (6-word windows;
   for repeated phrases it takes the occurrence nearest the model's guess) and
   sets `timestamp_s` to that segment's start.
3. **Coverage gap.** Lex v1 asked nothing between minutes 40 and 65; v2 covers
   that span. The prompt now asks for spread across the whole timeline and
   names the last third.
4. **Markdown in the text.** One Lex prompt contained `*which phase*`.
   *Change:* `quizgen` unwraps `*x*`, `**x**` and `__x__`. The stored row was
   fixed too.
5. **Not changed: multi-part short answers.** Many short answers ask two or
   three linked things and have 3–4 key points, e.g. "who was studied, what was
   compared, what was found". They match the "in-depth" brief, and key-point
   grading gives partial credit, but they make heavy flashcards. Worth watching
   in real use.
6. **Not changed: show name for YouTube imports** is the channel ("Andrew
   Huberman", "Lex Fridman"), not the show ("Huberman Lab").

Prompt changes overall (`backend/academy/ai/prompts.py`):
- Tier mix is 35/35/30 and type mix 60/40.
- A stronger detail tier: in-depth, specific things said once or twice, asked
  about their substance.
- Why/how deep questions.
- Distractors drawn from the episode, including near-miss numbers, people and
  years.
- The length-bias rule.
- Key points as separate, checkable idea units.
- The quote must be copied word for word, never stitched together.
- A guest's own product is allowed only when its substance is discussed.
- For an `in_progress` Spotify episode, the transcript is cut at `resume_s`
  and the prompt says so.

## Sample questions (final versions, one per tier)

**Freakonomics 698**
- *core (mcq, 16:34):* According to the sociometer theory Loewenstein endorses, what is self-esteem really? → "A constantly shifting gauge of how other people value and treat us". Distractors: a stable trait averaging past performance; worth independent of others' opinions; a habit of self-praise instilled in childhood.
- *detail (mcq, 54:05):* In Loewenstein and Ubel's colostomy study, what did they find six months after surgery? → "Irreversible patients matched healthy people; reversible patients were more miserable". The distractors are the other three combinations.
- *deep (mcq, 56:58):* A popular woman with adoring friends privately believes she is unlovable. What would Loewenstein's theory of loneliness predict? → "She will stay lonely, because reassurance can't fix feeling unlovable".

**The Rest Is History 729**
- *core (mcq, 3:53):* What is "the key to Nixon", according to Sandbrook? → "A profound insecurity and a sense of himself as an outsider".
- *detail (mcq, 20:01):* By roughly what margins did Kennedy win the two states Nixon thought were stolen? → "Texas by about 46,000 votes and Illinois by about 9,000". The distractors swap the states or the numbers.
- *deep (mcq, 42:27):* Someone says Nixon's taping system shows a paranoia unique among presidents. How would the hosts correct this? → "Taping was routine since FDR; Nixon reinstalled it for posterity and self-defence".

**Huberman Lab: Larry Cahill**
- *core (mcq, 18:59):* What does Cahill call one of the strongest rules in the pharmacology of memory? → the inverted U (a drug can help, do nothing or impair).
- *detail (mcq, 1:39:56):* In Shawn Nielsen's 2010 study, what did women on the pill remember? → "Mostly the gist, like men and like women in the early low-hormone phase".
- *deep (short, 11:02):* Why give stress hormones right *after* learning? Explain what this design rules out. → It rules out effects on attention and encoding, so any boost must be consolidation.

**Acquired: LEGO**
- *core (mcq, 1:35:13):* The root cause of LEGO's 1993–2003 decline? → "It expanded into products outside the brick system". Distractors include Mega Bloks after the patents expired and ABS cost shocks.
- *detail (mcq, 3:22:07):* What did Ben's Claude-assisted analysis find about the price per brick? → "About $0.10 today, versus over $0.30 in 1990 adjusted for inflation". Distractors: the reversed trend, a flat price, $0.09 vs $0.11.
- *deep (short, 2:28:08):* Using the episode's mold-cost math, why does outsourcing make sense for Mattel but not LEGO? → A mold is spread over about 60M bricks versus about 50k figures; precision molding is a core skill.

**Lex Fridman #504**
- *core (mcq, 18:13):* What does Kofman say about autonomy and AI in the drone war? → "It's overhyped; nearly all drones are remotely piloted by teams of two or three people".
- *detail (mcq, 23:54):* About how many FPV drones does it typically take to destroy a tank? → "About 30 to 40". Distractors: 5, 15–20, and 79, the extreme case mentioned nearby.
- *deep (short, 48:42):* What mistake do analysts make about *which phase* of a war they learn from? → They study the late, attritional phase, while wars open fast and dynamic.

## Taking the quizzes (simulated learner, via the API)

Each quiz was taken once with a mix of right and wrong answers and confidence
from 1 to 3. Short answers were self-graded with `key_points_hit`. Every miss was
re-asked at the end and every attempt finished. The script checked that each
finish score equals the first answers only.

| Quiz | Score | Re-asked | High-confidence misses |
|---|---|---|---|
| Freakonomics | 12/14, 85.7% (B) | 3 | 0 |
| Rest Is History | 10/18, 55.6% (F) | 8 | 2 |
| Huberman | 16/22, 72.7% (C-) | 7 | 1 |
| Acquired | 16/25, 64.0% (D) | 11 | 3 |
| Lex | 12.5/25, 50.0% (F) | 13 | 2 |
| Review session | 8/12, 66.7% | 5 | 0 |

Nothing is due on the day of a quiz, because there are no same-day steps. To
exercise review, the 12 earliest-due cards were moved to "now" in the DB. The
session interleaved Freakonomics, Watergate and Huberman cards. Its tail was
Watergate-only only because 8 of the 12 cards were Watergate. Stats now show
116 first answers, 1 streak day, calibration by confidence, and per-tier
accuracy. Most other cards come due tomorrow (2026-12-17).

## Edge cases checked

- Duplicate import of the same video (`youtu.be/…?si=…`) or the same RSS guid returns the same episode and the existing job, with no duplicate.
- `POST /episodes/{id}/quiz` while a quiz job is running returns that job.
- Bad links get a 400 with a readable message: "That doesn't look like a YouTube video link."; "Couldn't read that YouTube video: YouTube: This video is unavailable"; "Couldn't read that podcast feed: HTTP 404 fetching …".
- A video with captions disabled (5 min of rain) fails the job with a readable message. It starts "No transcript found:", says captions are disabled for this YouTube video, and says local transcription found no speech in the audio (silent or music only).
  - Before the fix, the whisper fallback for YouTube audio could not work at all. yt-dlp got HTTP 403 because it had no JavaScript runtime. Fixed by adding `yt-dlp-ejs` and enabling node (or deno) as the runtime.
  - A speech-density guard now stops whisper early on music or ambient audio instead of transcribing hours of it.
- Running out of Claude usage mid-run failed two jobs readably: "Claude CLI error: You've hit your 5-hour limit · resets 3:10pm (UTC)". Re-requesting the quiz after the reset worked.
