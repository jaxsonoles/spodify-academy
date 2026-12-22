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


def test_episode_and_part_number_conflicts_are_rejected():
    # Differing episode / part / season numbers must be rejected on both YouTube and RSS.
    for a, b in [
        ("Episode 1: Foundations of Sleep", "Episode 2: Foundations of Sleep"),
        ("Watergate (Part 1)", "Watergate (Part 2)"),
        ("Watergate Part I", "Watergate Part II"),
        ("Watergate Part 1 of 3", "Watergate Part 2 of 3"),
        ("#504 – Russia-Ukraine War", "Russia-Ukraine War | Lex Fridman #505"),
        ("S1E1 Pilot Episode", "S1E2 Pilot Episode"),
        ("729. Watergate: Nixon (Part 1)", "729. Watergate: Nixon (Part 2)"),
    ]:
        _, yt_why = matching.score_youtube_candidate(a, None, 3600, _video(b, 3600))
        assert yt_why and "differs" in yt_why, (a, b, yt_why)
        _, rss_why = matching.score_rss_item(a, "2026-01-01", 3600, {"title": b, "release_date": "2026-01-01", "duration_s": 3600})
        assert rss_why and "differs" in rss_why, (a, b, rss_why)

    # Matching numbers (including Roman vs digit) or number only on one side are accepted.
    assert matching.numbers_conflict("Watergate Part I", "Watergate (Part 1)") is None
    assert matching.numbers_conflict("729. Watergate (Part 1)", "Watergate (Part 1)") is None
    assert matching.numbers_conflict("Episode 12: The Science of Sleep", "The Science of Sleep") is None


def test_rss_rejects_mismatched_duration_even_on_exact_title():
    item = {"title": "The Science of Sleep", "release_date": "2026-12-07", "duration_s": 600}
    _, why = matching.score_rss_item("The Science of Sleep", "2026-12-07", 5400, item)
    assert why and "duration" in why


def test_uncapped_scores_and_proximity_tie_breaking():
    # Channel match bonus is not capped at 100 before comparing.
    s_ch, w1 = matching.score_youtube_candidate("The Science of Sleep", "Test Show", 3600, _video("The Science of Sleep", 3600, "Test Show"))
    s_no, w2 = matching.score_youtube_candidate("The Science of Sleep", "Test Show", 3600, _video("The Science of Sleep", 3600, "Other"))
    assert w1 is None and w2 is None and s_ch > s_no

    # RSS score bonuses (+5 date, +3 duration) are not capped at 100 before comparing.
    it_exact = {"title": "The Science of Sleep", "release_date": "2026-12-07", "duration_s": 5400}
    it_old = {"title": "The Science of Sleep", "release_date": "2025-01-01", "duration_s": 5400}
    sc_exact, w1 = matching.score_rss_item("The Science of Sleep", "2026-12-07", 5400, it_exact)
    sc_old, w2 = matching.score_rss_item("The Science of Sleep", "2026-12-07", 5400, it_old)
    assert w1 is None and w2 is None and sc_exact > sc_old

    # Equal scores break ties by date and duration proximity.
    it_near = {"title": "The Science of Sleep", "release_date": "2026-12-07", "duration_s": 5390}
    it_far = {"title": "The Science of Sleep", "release_date": "2026-12-09", "duration_s": 5100}
    assert matching.rss_rank_key(sc_exact, "2026-12-07", 5400, it_near) > matching.rss_rank_key(sc_exact, "2026-12-07", 5400, it_far)


def test_channel_bonus_never_lifts_a_weak_title_over_the_bar():
    # Raw title score ~71-75: under the 75 bar, so a matching channel must not rescue it.
    for a, b in [("The Hidden History of Coffee", "History of Coffee and Tea Trade"),
                 ("The Science of Sleep and Dreams Explained", "Sleep Science: What Dreams Really Mean")]:
        ts = matching.title_score(a, b, "Test Show")
        assert matching.YT_MIN_SCORE - 5 <= ts < matching.YT_MIN_SCORE, ts
        score, why = matching.score_youtube_candidate(a, "Test Show", 3600, _video(b, 3600, "Test Show"))
        assert score >= matching.YT_MIN_SCORE  # boosted score still ranks higher...
        assert why and "title similarity" in why  # ...but the title alone decides acceptance
    # Same for the no-duration bar (88).
    a, b = "The Science of Sleep", "Science of Sleep and Rest"
    ts = matching.title_score(a, b, "Test Show")
    assert matching.YT_MIN_SCORE_NO_DURATION - 5 <= ts < matching.YT_MIN_SCORE_NO_DURATION, ts
    _, why = matching.score_youtube_candidate(a, "Test Show", None, _video(b, None, "Test Show"))
    assert why and "title similarity" in why
