"""YouTube URL parsing and search-result matching."""

import pytest

from academy.transcripts import matching
from academy.youtube import parse_video_id


@pytest.mark.parametrize(
    "inp",
    [
        "dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com/watch?v=dQw4w9WgXcQ&t=42s&list=PL123",
        "youtube.com/watch?feature=share&v=dQw4w9WgXcQ",
        "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://music.youtube.com/watch?v=dQw4w9WgXcQ&si=abc",
        "https://youtu.be/dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ?t=120",
        "https://www.youtube.com/embed/dQw4w9WgXcQ?start=3",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ?feature=share",
        "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        "  https://www.youtube.com/watch?v=dQw4w9WgXcQ  ",
    ],
)
def test_parse_video_id_valid(inp):
    assert parse_video_id(inp) == "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "inp",
    [
        "",
        "not a url",
        "https://vimeo.com/123456",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/@hubermanlab",
        "https://www.youtube.com/playlist?list=PL123",
        "https://evil.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
    ],
)
def test_parse_video_id_invalid(inp):
    assert parse_video_id(inp) is None


def test_title_score_ignores_show_decoration():
    a = "Dr. Andy Galpin: How to Assess & Improve All Aspects of Your Fitness"
    b = "Dr. Andy Galpin: How to Assess & Improve All Aspects of Your Fitness | Huberman Lab Guest Series"
    assert matching.title_score(a, b, "Huberman Lab") >= 95
    assert matching.title_score("#504 – Russia-Ukraine War: Putin", "Russia-Ukraine War: Putin | Lex Fridman Podcast #504", "Lex Fridman Podcast") == 100


def test_title_score_rejects_sibling_episode():
    a = "Dr. Andy Galpin: How to Build Physical Endurance & Lose Fat"
    b = "Dr. Andy Galpin: How to Assess & Improve All Aspects of Your Fitness | Huberman Lab Guest Series"
    assert matching.title_score(a, b, "Huberman Lab") < matching.YT_MIN_SCORE


def test_short_titles_need_near_exact_match():
    assert matching.title_score("LEGO", "LEGO") == 100
    assert matching.title_score("LEGO", "The LEGO Movie Review and Everything Else") < 60


def _video(title, dur, channel="Some Channel"):
    return {"id": "x" * 11, "title": title, "channel": channel, "duration_s": dur}


def test_youtube_candidate_duration_gate():
    t = "698. Is Happiness the Wrong Goal?"
    ok, why = matching.score_youtube_candidate(t, "Freakonomics Radio", 3660, _video(t + " | Freakonomics Radio", 3647))
    assert why is None and ok == 100
    # Same title but half the length → a highlight/clip, not the episode.
    _, why = matching.score_youtube_candidate(t, "Freakonomics Radio", 3660, _video(t, 1800))
    assert why and "duration" in why
    # Clips under 5 minutes are never accepted.
    _, why = matching.score_youtube_candidate(t, "Freakonomics Radio", None, _video(t, 120))
    assert why and "short" in why


def test_youtube_candidate_unknown_duration_needs_higher_title_score():
    q = "How to Improve Sleep Quality Tonight"
    v = _video("How to Improve Your Sleep Quality", None)
    score, why = matching.score_youtube_candidate(q, None, None, v)
    assert (why is None) == (score >= matching.YT_MIN_SCORE_NO_DURATION)


def test_duration_ok_tolerance():
    assert matching.duration_ok(6000, 6800) is True  # 13%
    assert matching.duration_ok(6000, 7200) is False  # 20%
    assert matching.duration_ok(600, 800) is True  # absolute 4-min slack for short episodes
    assert matching.duration_ok(None, 100) is None


def test_search_title():
    assert matching.search_title("729. Watergate: The Rise of Richard Nixon (Part 1)") == "Watergate: The Rise of Richard Nixon"
    assert matching.search_title("#504 – Russia-Ukraine War") == "Russia-Ukraine War"
    assert matching.search_title("LEGO") == "LEGO"


def test_channel_matches():
    assert matching.channel_matches("Lex Fridman Podcast", "Lex Fridman")
    assert matching.channel_matches("The Rest Is History", "The Rest Is History")
    assert not matching.channel_matches("Huberman Lab", "Some Clips Channel")
