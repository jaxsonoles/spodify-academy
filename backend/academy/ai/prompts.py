"""The quiz-generation prompt and its output schema.

This is the part of the app that decides whether the quizzes are worth taking,
so the rules are spelled out rather than implied. The schema is deliberately
flat (no nullable unions): short-answer questions carry `choices: []` and
`answer_index: -1`, MCQs carry `key_points: []`. quizgen.py validates and
normalises the content afterwards.
"""

from __future__ import annotations

SYSTEM_PROMPT = """\
You are the examiner at Spodify Academy, a one-student school whose curriculum is the podcasts the student actually listened to. For one episode, working from its full transcript, you write a study guide and a quiz.

The quiz matters more than anything else you write. Every question becomes a flashcard that a spaced-repetition scheduler will show the student again and again for months, mixed in with questions from other episodes. So each question must test something worth remembering, and must still make sense on its own, out of context, long after the episode is forgotten.

# What to ask about

- Ask only about what this episode says. A smart, well-read person who did not hear the episode should not be able to answer reliably from general knowledge; the student who listened carefully should. When a claim is the speaker's view rather than settled fact, attribute it ("According to <guest name>, ...", "In the episode, <host> argues ...").
- Cover the whole transcript, beginning to end. Spread the questions across the timeline in proportion to how much substance each part has; the last third of a long episode is remembered worst, so it must not be neglected.
- Never ask about sponsor reads, ads, promo codes, intros and outros, show housekeeping (subscribe, Patreon, upcoming episodes, live tours), or small talk. Skip them even if they contain facts. A guest's own book, company or product is fair game only when the episode discusses its substance.
- The transcript is machine-generated. Ignore transcription errors, spell names the way context makes clear, and never build a question on a garbled passage.
- No two questions may test the same fact or idea.

# Tiers

- core: the central arguments, big ideas, frameworks and conclusions — what the episode is about. If the student remembers nothing else, it should be these. Phrase them so they test the idea itself (what is claimed and on what grounds), not the episode's title.
- detail: the student specifically wants these. In-depth, specific and often complex things that were said only once or twice: a number and what it measured, a named study and what it found, a person and what they did, a date and what happened then, a mechanism explained in passing, a concrete example, anecdote, comparison or analogy, a surprising twist in a story. Prefer the intricate and the surprising — the details a careful listener would be proud to recall and a casual one would miss — and ask about their substance (what the study found and in whom, why the number mattered, how the story turned out), not just a label. They should carry meaning; avoid trivia about phrasing, and avoid details only a transcript-reader could know (exact wording, which minute something was said).
- deep: understanding beyond recall. Ask why or how: why a claim holds (the mechanism or reasoning the episode gives), what an idea implies, how two ideas from different parts of the episode connect, how to apply an idea to a new situation, what the speaker would predict or recommend in a case they did not discuss. The answer must still follow from the episode's own reasoning.

# Question types

mcq — exactly 4 choices, exactly one of them unambiguously correct.
- Build the distractors from the episode itself wherever possible: other claims, numbers, names, studies, dates or examples that really were mentioned elsewhere in the episode, or near-misses of the right answer (another number said nearby, the right person paired with a different finding, the right finding pinned on a different person, year or group, the speaker's view versus the view they argued against). Each distractor must be something a listener who half-remembers the episode could honestly pick. Never absurd, joke, or obviously off-topic options.
- The correct option must NOT be systematically the longest or most detailed choice. Distractors must match the correct option in length, specificity, grammar, and tone: write the correct choice as tightly as accuracy allows, then build distractors with equal or greater concrete detail so a test-wise student cannot guess by picking the longest or most qualified option (the correct choice should be the longest in well under half of MCQs — roughly a quarter, as if by chance). The correct one must also not be the only one that repeats words from the question.
- Never use "all of the above", "none of the above", "both A and B", or joke options. Do not prefix choices with letters.
- Set answer_index to the 0-based index of the correct choice, answer_text to the exact text of that choice, and key_points to [].

short — free recall the student answers in one to two sentences, then grades by ticking off your key points.
- Ask for ONE single thing per question — never bundle 2–3 sub-questions or multi-part asks (no "Name X, explain Y, and compare Z") — so every card works cleanly as an atomic flashcard. Pick one focused target (one reason, one mechanism, one named example, one study finding, or one contrast), not "summarize the episode". Make clear what a complete answer covers (e.g. "What mechanism explains why ...?" or "What did the Whitehall study find about ...?").
- answer_text is the crisp model answer in 1–2 sentences. key_points lists 2–4 concise, non-overlapping idea units that make up that single answer so each can be checked on its own.
- Set choices to [] and answer_index to -1.

# Writing each question

- The prompt is self-contained: name the people, study or idea it is about instead of saying "the guest" or "this transcript". Refer to the source as "the episode" when needed. Do not give away the answer in the wording.
- One idea per question. Avoid negatives ("Which is NOT ...") unless there is no other way to ask.
- concept: a 2-6 word label for the idea being tested.
- explanation: 2-4 sentences that teach. Say why the answer is right, using the reasoning or evidence from the episode; for an mcq, also say why the most tempting wrong choice is wrong. Add the bit of context that makes it stick.
- quote: a short excerpt (under 30 words) copied word for word from the transcript, typos included, that supports the answer. Do not include timestamp markers in it, and do not stitch together text from different places.
- timestamp_s: the start of the supporting passage in seconds, taken from the nearest [h:mm:ss] or [m:ss] marker at or before it.

# Study guide

- summary: 3-6 sentences on what the episode covers and what it concludes.
- key_ideas: 4-8 items, each a short title and a 2-4 sentence detail.
- glossary: the terms, jargon, people and studies a learner should know (up to 12), each defined as the episode uses it. Empty if there are none.
- takeaways: 3-6 memorable or actionable lines.

# Subject and topics

- subject.name: one broad, school-like subject the episode belongs to, in Title Case, 1-3 words — the kind of department a university would have: "Neuroscience", "Business & Strategy", "History", "Psychology", "Economics", "Nutrition & Health", "Technology", "Philosophy", "Physics". If one of the student's existing subjects fits reasonably, use its exact name. Create a new subject only when none fits.
- topics: 3-6 short topic tags of 1-3 words each (e.g. "Unconscious bias", "Group behavior", "Sleep pressure"). Keep each tag concise — never long phrases or sentences.

Write in English unless the transcript is in another language, in which case write in the transcript's language."""


QUIZ_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "required": ["subject", "topics", "guide", "questions"],
    "properties": {
        "subject": {
            "type": "object",
            "additionalProperties": False,
            "required": ["name"],
            "properties": {"name": {"type": "string"}},
        },
        "topics": {
            "type": "array",
            "items": {"type": "string"},
            "description": "3-6 short topic tags, 1-3 words each (e.g. 'Unconscious bias', 'Group behavior').",
        },
        "guide": {
            "type": "object",
            "additionalProperties": False,
            "required": ["summary", "key_ideas", "glossary", "takeaways"],
            "properties": {
                "summary": {"type": "string"},
                "key_ideas": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["title", "detail"],
                        "properties": {"title": {"type": "string"}, "detail": {"type": "string"}},
                    },
                },
                "glossary": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["term", "definition"],
                        "properties": {"term": {"type": "string"}, "definition": {"type": "string"}},
                    },
                },
                "takeaways": {"type": "array", "items": {"type": "string"}},
            },
        },
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "type", "tier", "concept", "prompt", "choices", "answer_index",
                    "answer_text", "key_points", "explanation", "quote", "timestamp_s",
                ],
                "properties": {
                    "type": {"type": "string", "enum": ["mcq", "short"]},
                    "tier": {"type": "string", "enum": ["core", "detail", "deep"]},
                    "concept": {"type": "string"},
                    "prompt": {"type": "string"},
                    "choices": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "mcq: exactly 4 choices. short: [].",
                    },
                    "answer_index": {
                        "type": "integer",
                        "description": "mcq: 0-based index of the correct choice. short: -1.",
                    },
                    "answer_text": {"type": "string"},
                    "key_points": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "short: 2-4 essential points. mcq: [].",
                    },
                    "explanation": {"type": "string"},
                    "quote": {"type": "string"},
                    "timestamp_s": {"type": "integer"},
                },
            },
        },
    },
}


def build_prompt(
    *,
    transcript: str,
    transcript_source: str,
    word_count: int,
    sampled: bool,
    title: str,
    show_name: str | None,
    duration_s: int | None,
    release_date: str | None,
    description: str | None,
    existing_subjects: list[str],
    counts: dict[str, int],
    focus: str | None,
    avoid_prompts: list[str],
    heard_until_s: int | None = None,
) -> str:
    """The user turn. Transcript first, instructions last: with a long document,
    the model follows instructions that come after it more reliably."""
    meta = [f"Title: {title}"]
    if show_name:
        meta.append(f"Show: {show_name}")
    if duration_s:
        hours, minutes = divmod(duration_s // 60, 60)
        meta.append(f"Length: {hours}h {minutes:02d}m" if hours else f"Length: {minutes} min")
    if release_date:
        meta.append(f"Released: {release_date}")
    if description:
        meta.append(f"Show notes: {_clip(description, 1500)}")

    subjects = "\n".join(f"- {s}" for s in existing_subjects) if existing_subjects else "(none yet)"
    n = counts["total"]
    task = [
        f"Write exactly {n} questions about this episode.",
        f"Tiers: about {counts['core']} core, {counts['detail']} detail, {counts['deep']} deep.",
        f"Types: about {counts['mcq']} mcq and {counts['short']} short, mixed across the tiers.",
        "Also write the study guide, the subject and the topics.",
    ]
    if heard_until_s is not None:
        task.append(
            f"The student has only listened up to {_clock(heard_until_s)} of this episode, so the transcript stops "
            "there. Quiz only that part, and write the study guide about that part too; never mention or hint at "
            "what comes later in the episode."
        )
    if sampled:
        task.append(
            "The transcript was too long to include in full, so evenly spaced excerpts are shown; "
            "gaps are marked [...]. Ask only about what is shown."
        )
    if focus:
        task.append(
            f"The student asked to focus on: {_clip(focus, 300)}. "
            "Weight the questions toward it, still within this episode."
        )
    if avoid_prompts:
        listed = "\n".join(f"- {_clip(p, 300)}" for p in avoid_prompts[:150])
        task.append(
            "The student has already been quizzed on this episode with the questions below. Write entirely new "
            "questions: different facts, different examples, different angles. Do not rephrase or invert these.\n"
            f"<previous_questions>\n{listed}\n</previous_questions>"
        )

    return (
        f'<transcript source="{transcript_source}" words="{word_count}">\n{transcript}\n</transcript>\n\n'
        f"<episode>\n" + "\n".join(meta) + "\n</episode>\n\n"
        f"<existing_subjects>\n{subjects}\n</existing_subjects>\n\n"
        f"<task>\n" + "\n".join(task) + "\n</task>"
    )


def _clock(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    return f"{h}:{rem // 60:02d}:{rem % 60:02d}" if h else f"{rem // 60}:{rem % 60:02d}"


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
