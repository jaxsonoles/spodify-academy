"""Caption cleaning, overlap dedupe, transcript file formats, timestamped output."""

import time

import pytest

from academy.transcripts import Segment, Transcript
from academy.transcripts.parse import (
    clean_caption_text,
    dedupe_segments,
    format_timestamp,
    parse_json_transcript,
    parse_srt,
    parse_text_transcript,
    parse_timestamp,
    parse_transcript_file,
    parse_vtt,
)


def test_clean_caption_text_strips_annotations_and_entities():
    assert clean_caption_text("[Music] so we&#39;re back &amp;amp; ready") == "so we're back & ready"
    assert clean_caption_text("♪ la la la ♪ okay") == "okay"
    assert clean_caption_text(">> HOST: hello (laughter) there") == "HOST: hello there"
    assert clean_caption_text("<c>tagged</c>   text\n") == "tagged text"
    assert clean_caption_text("[Applause]") == ""
    # Escaped angle brackets must survive (tags stripped before html.unescape).
    assert clean_caption_text("x &lt; 5 and y &gt; 10") == "x < 5 and y > 10"
    assert clean_caption_text("<b>x &lt; 5</b> and <i>y &gt; 10</i>") == "x < 5 and y > 10"
    assert parse_text_transcript("<p>x &lt; 5 and y &gt; 10</p>", is_html=True)[0].text == "x < 5 and y > 10"


def test_dedupe_rolling_auto_captions():
    segs = [
        Segment(0.0, "so today we are going"),
        Segment(2.0, "so today we are going to talk about"),
        Segment(4.0, "to talk about sleep and"),
        Segment(6.0, "sleep and memory"),
    ]
    out = dedupe_segments(segs)
    assert " ".join(s.text for s in out) == "so today we are going to talk about sleep and memory"
    assert [s.start for s in out] == [0.0, 2.0, 4.0, 6.0]


def test_dedupe_keeps_single_word_natural_repeats():
    segs = [Segment(0, "we were going to"), Segment(1, "to the store")]
    assert " ".join(s.text for s in dedupe_segments(segs)) == "we were going to to the store"


def test_dedupe_drops_exact_repeats_and_empty():
    segs = [Segment(0, "hello there friend"), Segment(1, "hello there friend"), Segment(2, "[Music]")]
    out = dedupe_segments(segs)
    assert [s.text for s in out] == ["hello there friend"]


def test_timestamps():
    assert parse_timestamp("01:02:03.500") == 3723.5
    assert parse_timestamp("02:03,5") == 123.5
    assert format_timestamp(3750) == "1:02:30"
    assert format_timestamp(95) == "1:35"
    assert format_timestamp(5) == "0:05"


VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:02.500 align:start position:0%
<v Adam Curry>Welcome back to the show

00:00:02.500 --> 00:00:05.000
<v Dave Jones>Thanks &amp; good to be here

NOTE this is a comment

1:00:01.000 --> 1:00:03.000
[Music]

1:00:03.000 --> 1:00:06.000
last words
"""


def test_parse_vtt():
    segs = parse_vtt(VTT)
    assert [s.text for s in segs] == ["Welcome back to the show", "Thanks & good to be here", "last words"]
    assert segs[0].start == 0.0 and segs[1].start == 2.5 and segs[2].start == 3603.0


SRT = """1
00:00:01,000 --> 00:00:04,000
First caption line
continues here

2
00:00:04,500 --> 00:00:07,000
Second &quot;quoted&quot;

3
00:01:10,250 --> 00:01:12,000
Third
"""


def test_parse_srt():
    segs = parse_srt(SRT)
    assert [(s.start, s.text) for s in segs] == [
        (1.0, "First caption line continues here"),
        (4.5, 'Second "quoted"'),
        (70.25, "Third"),
    ]


def test_parse_json_podcastindex():
    raw = """{"version": "1.0.0", "segments": [
        {"speaker": "Alice", "startTime": 0.5, "endTime": 1.0, "body": "Hello"},
        {"speaker": "Alice", "startTime": 1.0, "endTime": 1.5, "body": "hello"},
        {"speaker": "Bob", "startTime": 1.6, "endTime": 2.0, "body": "world &amp; all"}]}"""
    segs = parse_json_transcript(raw)
    # Word-level repeats in JSON are legitimate speech and must survive.
    assert [(s.start, s.text) for s in segs] == [(0.5, "Hello"), (1.0, "hello"), (1.6, "world & all")]


def test_parse_html_and_text():
    html = "<html><body><p>00:00 Intro words here.</p><p>[12:30] Later &amp; deeper.</p><script>x()</script></body></html>"
    segs = parse_text_transcript(html, is_html=True)
    assert [(s.start, s.text) for s in segs] == [(0.0, "Intro words here."), (750.0, "Later & deeper.")]
    plain = parse_text_transcript("First paragraph.\n\nSecond paragraph.")
    assert [s.text for s in plain] == ["First paragraph.", "Second paragraph."]


def test_parse_transcript_file_dispatch():
    assert parse_transcript_file(VTT, "text/vtt")[0].text == "Welcome back to the show"
    assert parse_transcript_file(SRT, "application/x-subrip")[0].start == 1.0
    assert parse_transcript_file(SRT, "application/srt")[2].text == "Third"
    assert parse_transcript_file(SRT, None, "https://x/ep.srt")[0].start == 1.0
    assert parse_transcript_file('{"segments": [{"startTime": 3, "body": "hi"}]}', "application/json")[0].start == 3.0
    assert parse_transcript_file("<p>hello</p>", "text/html")[0].text == "hello"
    assert parse_transcript_file(SRT, "text/plain")[0].start == 1.0  # mislabelled SRT is sniffed


def test_timestamped_merges_into_30s_lines():
    segs = [Segment(float(t), f"w{t}") for t in range(0, 100, 5)]
    t = Transcript(source="youtube", language="en", segments=segs, meta={})
    lines = t.timestamped(30).splitlines()
    assert lines[0] == "[0:00] w0 w5 w10 w15 w20 w25"
    assert lines[1].startswith("[0:30] w30")
    assert lines[-1].startswith("[1:30]")
    assert t.word_count() == 20
    assert t.text.startswith("w0 w5")


def test_timestamped_hours_format():
    t = Transcript("rss", "en", [Segment(3750, "late"), Segment(3790, "later")], {})
    assert t.timestamped().splitlines() == ["[1:02:30] late", "[1:03:10] later"]


def test_transcript_roundtrip():
    t = Transcript("rss", "en", [Segment(1.234, "a")], {"x": 1})
    t2 = Transcript.from_dict(t.to_dict())
    assert t2.segments[0].text == "a" and t2.meta == {"x": 1} and t2.source == "rss"


@pytest.mark.parametrize(
    ("raw", "mime"),
    [
        ("<a" * 150_000, "text/plain"),
        ("<p" * 150_000, "text/html"),
        ("<script>" * 40_000, "text/html"),
        ("<script" * 40_000, "text/html"),
        ("0:01 --> 0:02\n" + "<v." * 100_000 + ">", "text/vtt"),
        ("1" * 300_000, "text/vtt"),
    ],
    ids=["tag", "block-tag", "script", "open-script", "voice-tag", "digits"],
)
def test_hostile_transcripts_parse_in_linear_time(raw, mime):
    """A regex that rescans to the end at every "<" froze the whole server for days on a 20 MB file."""
    started = time.monotonic()
    parse_transcript_file(raw, mime)
    assert time.monotonic() - started < 3


def test_html_script_blocks_are_dropped_and_text_after_them_kept():
    html_doc = "<style>p{}</style><p>One.</p><SCRIPT src='x'>if (a<b) {}</script ><p>Two &lt; three.</p>"
    assert [s.text for s in parse_transcript_file(html_doc, "text/html")] == ["One.", "Two < three."]
