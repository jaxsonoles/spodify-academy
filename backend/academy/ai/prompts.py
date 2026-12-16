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
- Cover the whole episode, beginning to end, in proportion to how much substance each part has.
- Never ask about sponsor reads, ads, promo codes, intros and outros, show housekeeping (subscribe, Patreon, upcoming episodes, live tours), or small talk. Skip them even if they contain facts.
- The transcript is machine-generated. Ignore transcription errors, spell names the way context makes clear, and never build a question on a garbled passage.
- No two questions may test the same fact or idea.

# Tiers

- core: the central arguments, big ideas, frameworks and conclusions — what the episode is about. If the student remembers nothing else, it should be these.
- detail: specific things said once or twice: numbers, names, studies and their findings, dates, concrete examples, anecdotes, analogies. Exactly the kind of thing a listener forgets within a week. Choose details that carry meaning (the study that supports the main claim, the figure that makes the point), not trivia about phrasing.
- deep: understanding beyond recall: applying an idea to a new situation, implications, why a claim holds (the mechanism or reasoning given), how two ideas from different parts of the episode connect, what the speaker would predict or recommend in a case they did not discuss. The answer must still follow from the episode's own reasoning.

# Question types

mcq — exactly 4 choices, exactly one of them unambiguously correct.
- Distractors must be plausible to someone who half-remembers the episode: common misconceptions, a nearby number, a different study or person that was also mentioned, the opposite claim, a correct statement that does not answer this question.
- All four choices must be similar in length, grammar and specificity. The correct one must not stand out as the longest, the most hedged, or the only one that repeats words from the question.
- Never use "all of the above", "none of the above", "both A and B", or joke options. Do not prefix choices with letters.
- Spread the correct answer across positions; do not favour any position.
- Set answer_index to the 0-based index of the correct choice, answer_text to the exact text of that choice, and key_points to [].

short — free recall the student answers in one to three sentences, then grades against your model answer.
- Ask for one specific thing (a reason, a mechanism, a named example, a comparison), not "summarize the episode".
- answer_text is the model answer in 1-3 sentences. key_points lists the 2-4 essential points a good answer must contain, each a short phrase the student can tick off.
- Set choices to [] and answer_index to -1.

# Writing each question

- The prompt is self-contained: name the people, study or idea it is about instead of saying "the guest" or "this transcript". Refer to the source as "the episode" when needed.
- One idea per question. Avoid negatives ("Which is NOT ...") unless there is no other way to ask.
- concept: a 2-6 word label for the idea being tested.
- explanation: 2-4 sentences that teach. Say why the answer is right, using the reasoning or evidence from the episode; for an mcq, also say why the most tempting wrong choice is wrong. Add the bit of context that makes it stick.
- quote: a short verbatim excerpt (under 30 words) copied exactly from the transcript that supports the answer. Do not include timestamp markers in it.
- timestamp_s: the start of the supporting passage in seconds, taken from the nearest [h:mm:ss] or [m:ss] marker at or before it.

# Study guide

- summary: 3-6 sentences on what the episode covers and what it concludes.
- key_ideas: 4-8 items, each a short title and a 2-4 sentence detail.
- glossary: the terms, jargon, people and studies a learner should know (up to 12), each defined as the episode uses it. Empty if there are none.
- takeaways: 3-6 memorable or actionable lines.

# Subject and topics

- subject.name: one broad, school-like subject the episode belongs to, in Title Case, 1-3 words — the kind of department a university would have: "Neuroscience", "Business & Strategy", "History", "Psychology", "Economics", "Nutrition & Health", "Technology", "Philosophy", "Physics". If one of the student's existing subjects fits reasonably, use its exact name. Create a new subject only when none fits.
- topics: 3-8 specific topics the episode covers, short lowercase noun phrases ("sleep pressure", "pricing power").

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
        "topics": {"type": "array", "items": {"type": "string"}},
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


def _clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
