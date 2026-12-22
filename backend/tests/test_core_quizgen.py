import dataclasses
import json
import os
import random
import stat
from collections import Counter

import pytest

from academy.ai import provider as provider_mod
from academy.ai.prompts import QUIZ_SCHEMA, SYSTEM_PROMPT, build_prompt
from academy.ai.quizgen import (
    QuizGenError,
    format_transcript,
    heard_segments,
    mix,
    question_count,
    validate_output,
)

STUDIES = ("Whitehall II", "Framingham", "Nurses' Health", "UK Biobank")


def mcq(prompt="Which study did the guest cite?", choices=STUDIES, answer_index=0, **kw):
    q = {"type": "mcq", "tier": "detail", "concept": "cited study", "prompt": prompt, "choices": list(choices),
         "answer_index": answer_index, "answer_text": dict(enumerate(choices)).get(answer_index, ""), "key_points": [],
         "explanation": "Because.", "quote": "\"we looked at Whitehall\"", "timestamp_s": 754}
    q.update(kw)
    return q


def short(prompt="Why does caffeine mask sleepiness?", **kw):
    q = {"type": "short", "tier": "deep", "concept": "adenosine", "prompt": prompt, "choices": [], "answer_index": -1,
         "answer_text": "It blocks adenosine receptors.", "key_points": ["blocks receptors", "adenosine builds up"],
         "explanation": "Because.", "quote": "blocks the receptor", "timestamp_s": 120}
    q.update(kw)
    return q


def raw(questions):
    return {"subject": {"name": "Neuroscience"}, "topics": ["sleep", "caffeine", "sleep"],
            "guide": {"summary": "S.", "key_ideas": [{"title": "T", "detail": "D"}, {"title": "", "detail": "x"}],
                      "glossary": [{"term": "Adenosine", "definition": "A molecule."}], "takeaways": ["Sleep more."]},
            "questions": questions}


def test_question_count_scales_and_clamps():
    assert question_count(10 * 60, 0) == 10          # short episode → floor
    assert question_count(64 * 60, 0) == 14          # 64/8 + 6
    assert question_count(5 * 3600, 0) == 25         # long episode → ceiling
    assert question_count(241 * 60, 0) == 25         # Acquired-length episode hits the ceiling too
    assert question_count(None, 150 * 64) == 14      # duration estimated from words
    assert question_count(60 * 60, 0, override=7) == 7


def test_mix_targets_add_up():
    m = mix(20)
    assert m["core"] + m["detail"] + m["deep"] == 20
    assert m["mcq"] + m["short"] == 20
    assert (m["core"], m["detail"], m["deep"], m["mcq"], m["short"]) == (7, 7, 6, 12, 8)


def test_validation_drops_malformed_and_keeps_good():
    out = validate_output(raw([
        mcq(),
        mcq(prompt="Three choices?", choices=("a", "b", "c")),
        mcq(prompt="Bad index?", answer_index=7),
        mcq(prompt="Cop-out?", choices=("x", "y", "z", "All of the above")),
        mcq(prompt="Dupes?", choices=("same", "Same", "b", "c")),
        {"type": "essay", "prompt": "nope"},
        short(),
        short(prompt="Empty answer?", answer_text=""),
        "garbage",
    ]))
    assert [q["prompt"] for q in out.questions] == [
        "Which study did the guest cite?", "Why does caffeine mask sleepiness?"]
    assert out.subject == "Neuroscience"
    assert out.topics == ["sleep", "caffeine"]
    assert out.guide["key_ideas"] == [{"title": "T", "detail": "D"}]
    m, s = out.questions
    assert m["quote"] == "we looked at Whitehall"
    assert s["choices"] is None and s["answer_index"] is None and s["key_points"]


def test_mcq_choices_are_shuffled_and_answer_index_follows():
    positions = Counter()
    rng = random.Random(7)
    for _ in range(200):
        q = validate_output(raw([mcq()]), rng=rng).questions[0]
        assert q["choices"][q["answer_index"]] == "Whitehall II" == q["answer_text"]
        positions[q["answer_index"]] += 1
    assert set(positions) == {0, 1, 2, 3} and min(positions.values()) > 25


def test_markdown_emphasis_is_unwrapped():
    q = validate_output(raw([short(prompt="What mistake about *which phase* of a **war** do __analysts__ make?")]))
    assert q.questions[0]["prompt"] == "What mistake about which phase of a war do analysts make?"
    assert validate_output(raw([short(prompt="Is 2 * 3 * 4 = 24?")])).questions[0]["prompt"] == "Is 2 * 3 * 4 = 24?"


def test_letter_prefixes_are_stripped():
    q = validate_output(raw([mcq(choices=("A) one", "B) two", "C) three", "D) four"))])).questions[0]
    assert sorted(q["choices"]) == ["four", "one", "three", "two"]


def test_previous_prompts_are_not_repeated():
    out = validate_output(raw([mcq(), short()]), avoid_prompts=["which study did the guest cite"])
    assert [q["type"] for q in out.questions] == ["short"]


def test_nothing_usable_raises():
    with pytest.raises(QuizGenError):
        validate_output(raw([mcq(choices=("a", "b"))]))


def test_format_transcript_timestamps_and_sampling():
    segs = [{"start": i * 10.0, "text": f"word{i} " * 20} for i in range(800)]  # ~2.2 h
    text, sampled = format_transcript(segs)
    assert not sampled and text.startswith("[0:00] ") and "[1:00:00]" in text
    small, sampled = format_transcript(segs, max_chars=len(text) // 4)
    assert sampled and "[...]" in small and len(small) < len(text) // 3
    assert "[2:13:00]" in small or "[2:10:00]" in small  # the end is still represented


def test_prompt_includes_task_and_retake_context():
    p = build_prompt(transcript="[0:00] hi", transcript_source="youtube", word_count=2, sampled=False, title="Ep",
                     show_name="Show", duration_s=3700, release_date="2024-01-01", description="notes",
                     existing_subjects=["History"], counts=mix(12), focus="the sleep part",
                     avoid_prompts=["Old question?"])
    assert p.index("<transcript") < p.index("<task>")
    assert "Write exactly 12 questions" in p and "- History" in p and "Old question?" in p and "sleep part" in p
    assert "sponsor" in SYSTEM_PROMPT and QUIZ_SCHEMA["properties"]["questions"]["type"] == "array"


def test_partial_listen_cuts_transcript_and_says_so():
    segs = [{"start": i * 60.0, "text": f"minute {i}"} for i in range(60)]
    assert len(heard_segments(segs, 1500)) == 25 and heard_segments(segs, None) == segs
    assert heard_segments(segs, 0) == []
    p = build_prompt(transcript="[0:00] hi", transcript_source="youtube", word_count=2, sampled=False, title="Ep",
                     show_name=None, duration_s=3600, release_date=None, description=None, existing_subjects=[],
                     counts=mix(10), focus=None, avoid_prompts=[], heard_until_s=1500)
    assert "only listened up to 25:00" in p and "never mention" in p
    full = build_prompt(transcript="[0:00] hi", transcript_source="youtube", word_count=2, sampled=False, title="Ep",
                        show_name=None, duration_s=3600, release_date=None, description=None, existing_subjects=[],
                        counts=mix(10), focus=None, avoid_prompts=[])
    assert "only listened" not in full


def test_quotes_pin_the_timestamp_to_the_segment_that_contains_them():
    segs = [{"start": 0.0, "text": "Welcome back to the show."},
            {"start": 12.5, "text": "We looked at the Whitehall study"},
            {"start": 15.0, "text": "of British civil servants, and the gradient was steep."},
            {"start": 400.0, "text": "Again: we looked at the Whitehall study of British civil servants."}]
    q1 = mcq(quote="\u201cwe looked at the Whitehall study of British civil servants\u201d", timestamp_s=0)
    q2 = mcq(prompt="Second mention?", quote="we looked at the Whitehall study of British civil servants",
             timestamp_s=390)
    q3 = mcq(prompt="Made up?", quote="this sentence was never said in the episode at all", timestamp_s=77)
    out = validate_output(raw([q1, q2, q3]), segments=segs)
    assert [q["timestamp_s"] for q in out.questions] == [12, 400, 77]


def _fake_claude(tmp_path, envelope: dict, exit_code: int = 0):
    """A stand-in `claude` binary that records its stdin/env and prints an envelope."""
    script = tmp_path / "claude"
    script.write_text(
        "#!/bin/sh\n"
        f"cat > {tmp_path}/stdin.txt\n"
        f"env > {tmp_path}/env.txt\n"
        f"printf '%s\\n' \"$@\" > {tmp_path}/args.txt\n"
        f"printf '%s\\n' '{json.dumps(envelope)}'\n"
        f"exit {exit_code}\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def test_cli_provider_uses_structured_output_and_stdin(tmp_path, monkeypatch, fresh_db):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    binary = _fake_claude(tmp_path, {"is_error": False, "result": "", "structured_output": {"ok": 1}})
    p = provider_mod.ClaudeCLIProvider("opus", claude_bin=binary)
    assert p.generate_json("sys", "x" * 300_000, {"type": "object"}) == {"ok": 1}
    assert len((tmp_path / "stdin.txt").read_text()) == 300_000
    assert "ANTHROPIC_API_KEY" not in (tmp_path / "env.txt").read_text()
    args = (tmp_path / "args.txt").read_text().splitlines()
    assert "--json-schema" in args and "--strict-mcp-config" in args and "--max-turns" not in args
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-should-not-leak"


def test_cli_provider_falls_back_to_result_text(tmp_path, fresh_db):
    binary = _fake_claude(tmp_path, {"is_error": False, "result": "```json\n{\"a\": 2}\n```"})
    assert provider_mod.ClaudeCLIProvider("opus", claude_bin=binary).generate_json("s", "p", {}) == {"a": 2}


def test_cli_provider_reports_errors(tmp_path, fresh_db):
    binary = _fake_claude(tmp_path, {"is_error": True, "result": "Not logged in"}, exit_code=1)
    with pytest.raises(provider_mod.AIError, match="Not logged in"):
        provider_mod.ClaudeCLIProvider("opus", claude_bin=binary).generate_json("s", "p", {})


def test_provider_selection(fresh_db, monkeypatch):
    from academy.db import set_setting

    assert isinstance(provider_mod.get_provider(), provider_mod.ClaudeCLIProvider)
    monkeypatch.setattr(provider_mod, "settings", dataclasses.replace(provider_mod.settings, anthropic_api_key=""))
    set_setting("ai_provider", "anthropic_api")
    assert isinstance(provider_mod.get_provider(), provider_mod.ClaudeCLIProvider)  # no key → CLI
    set_setting("anthropic_api_key", "sk-test")
    set_setting("model", "sonnet")
    p = provider_mod.get_provider()
    assert isinstance(p, provider_mod.AnthropicAPIProvider) and p.model == "claude-sonnet-5-5"


@pytest.mark.parametrize("bad", ["", "-opus", "--dangerously-skip-permissions", "bad model", "opus\n", "a" * 81, "a/b"])
def test_model_validation_rejects_invalid_names(bad):
    with pytest.raises(provider_mod.AIError):
        provider_mod.ClaudeCLIProvider(bad)
    with pytest.raises(provider_mod.AIError):
        provider_mod.AnthropicAPIProvider(bad, "sk-test")


def test_model_validation_accepts_valid_names():
    for good in ("opus", "claude-opus-5-5", "claude_3.5:latest", "a" * 80):
        assert provider_mod.validate_model(good) == good


def test_cli_provider_raises_on_nonzero_exit_without_structured_output(tmp_path, fresh_db):
    binary = _fake_claude(tmp_path, {"is_error": False, "result": "something broke"}, exit_code=2)
    with pytest.raises(provider_mod.AIError, match="exit 2"):
        provider_mod.ClaudeCLIProvider("opus", claude_bin=binary).generate_json("s", "p", {})

    # Clean structured_output still succeeds even if exit code were non-zero.
    binary_ok = _fake_claude(tmp_path, {"is_error": False, "structured_output": {"ok": True}}, exit_code=1)
    assert provider_mod.ClaudeCLIProvider("opus", claude_bin=binary_ok).generate_json("s", "p", {}) == {"ok": True}


def test_mcq_length_bias_logs_warning_without_rejecting(caplog):
    import logging

    biased = [
        mcq(prompt="Q1?", choices=("this is clearly the longest correct answer by far", "short a", "short b", "short c"), answer_index=0),
        mcq(prompt="Q2?", choices=("another very long and detailed correct option here", "tiny a", "tiny b", "tiny c"), answer_index=0),
        mcq(prompt="Q3?", choices=("short right", "a much longer distractor choice", "medium b", "medium c"), answer_index=0),
    ]
    with caplog.at_level(logging.WARNING, logger="academy.ai.quizgen"):
        out = validate_output(raw(biased))
    assert len(out.questions) == 3  # logged, not rejected
    assert any("67%" in r.message for r in caplog.records)

    caplog.clear()
    balanced = [
        mcq(prompt="Q1?", choices=("this is clearly the longest correct answer by far", "short a", "short b", "short c"), answer_index=0),
        mcq(prompt="Q2?", choices=("short right", "a much longer distractor choice", "medium b", "medium c"), answer_index=0),
    ]
    with caplog.at_level(logging.WARNING, logger="academy.ai.quizgen"):
        validate_output(raw(balanced))
    assert not caplog.records


def test_prompts_enforce_atomic_short_answers_and_mcq_length_balance():
    assert "ONE single thing" in SYSTEM_PROMPT
    assert "NOT be systematically the longest" in SYSTEM_PROMPT
    assert "3-6 short topic tags" in SYSTEM_PROMPT
    assert "3-6" in QUIZ_SCHEMA["properties"]["topics"]["description"]


def test_topics_validation_drops_over_40_chars_and_trims_to_6():
    data = raw([mcq()])
    exact_40 = "a" * 40
    over_40 = "b" * 41
    data["topics"] = [
        "Unconscious bias",
        over_40,
        "Group behavior",
        "unconscious bias",  # duplicate (case-insensitive)
        exact_40,
        "Sleep pressure",
        "Memory",
        "Habits",
        "Extra seventh tag",
        "Extra eighth tag",
    ]
    out = validate_output(data)
    assert out.topics == [
        "Unconscious bias",
        "Group behavior",
        exact_40,
        "Sleep pressure",
        "Memory",
        "Habits",
    ]


def test_unicode_prompts_and_quotes_are_preserved_and_deduped_accurately():
    segs = [
        {"start": 10.0, "text": "Мы изучили влияние кофеина на аденозиновые рецепторы мозга"},
        {"start": 75.0, "text": "睡眠不足は海馬の記憶定着を大きく低下させると報告された"},
    ]
    questions = [
        short(prompt="睡眠不足が記憶に与える影響は？"),
        short(prompt="カフェインが眠気を抑える仕組みは？"),
        short(prompt="睡眠不足が記憶に与える影響は!"),  # duplicate after punctuation stripping
        short(prompt="Как кофеин влияет на аденозиновые рецепторы?",
              quote="влияние кофеина на аденозиновые рецепторы мозга", timestamp_s=0),
        short(prompt="Почему недосып ухудшает консолидацию памяти?"),
        short(prompt="как кофеин влияет на аденозиновые рецепторы"),  # duplicate after casefold
        short(prompt="???"),
        short(prompt="!!!"),  # empty normalized key must never dedupe against another empty key
    ]
    out = validate_output(
        raw(questions),
        avoid_prompts=["既出の質問ですか？", "Старый вопрос?"],
        segments=segs,
    )
    prompts = [q["prompt"] for q in out.questions]
    assert prompts == [
        "睡眠不足が記憶に与える影響は？",
        "カフェインが眠気を抑える仕組みは？",
        "Как кофеин влияет на аденозиновые рецепторы?",
        "Почему недосып ухудшает консолидацию памяти?",
        "???",
        "!!!",
    ]
    ru_q = next(q for q in out.questions if "кофеин" in q["prompt"])
    assert ru_q["timestamp_s"] == 10

    # Non-Latin prompts in avoid_prompts are also filtered out properly.
    filtered = validate_output(
        raw([short(prompt="既出の質問ですか？"), short(prompt="新しい日本語の質問は？")]),
        avoid_prompts=["既出の質問ですか"],
    )
    assert [q["prompt"] for q in filtered.questions] == ["新しい日本語の質問は？"]
