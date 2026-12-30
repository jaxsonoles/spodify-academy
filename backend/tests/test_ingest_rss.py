"""RSS feed parsing, episode matching, and the find_transcript lookup order (network mocked)."""

import time
import types

import pytest

import academy.transcripts as tr
from academy import podcasts
from academy.transcripts import EpisodeQuery, Segment, TranscriptNotFound, matching
from academy.transcripts.captions import CaptionsUnavailable

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd"
     xmlns:podcast="https://podcastindex.org/namespace/1.0">
<channel>
  <title>Test Show</title>
  <itunes:author>Test Publisher</itunes:author>
  <language>en-us</language>
  <itunes:image href="https://img/show.jpg"/>
  <item>
    <title>Episode 12: The Science of Sleep</title>
    <guid isPermaLink="false">guid-12</guid>
    <pubDate>Mon, 07 Dec 2026 08:00:00 GMT</pubDate>
    <itunes:duration>1:30:00</itunes:duration>
    <description><![CDATA[<p>About <b>sleep</b> &amp; memory.</p>]]></description>
    <enclosure url="https://cdn/ep12.mp3" type="audio/mpeg" length="1"/>
    <podcast:transcript url="https://cdn/ep12.txt" type="text/plain"/>
    <podcast:transcript url="https://cdn/ep12.vtt" type="text/vtt" rel="captions"/>
    <podcast:transcript url="https://cdn/ep12.es.srt" type="application/x-subrip" language="es"/>
  </item>
  <item>
    <title>Episode 11: Caffeine</title>
    <guid>guid-11</guid>
    <pubDate>Mon, 30 Nov 2026 08:00:00 GMT</pubDate>
    <itunes:duration>3600</itunes:duration>
    <enclosure url="https://cdn/ep11.mp3" type="audio/mpeg" length="1"/>
    <itunes:image href="https://img/ep11.jpg"/>
  </item>
</channel>
</rss>"""


def test_parse_feed():
    info, items = podcasts.parse_feed(FEED)
    assert info == {"title": "Test Show", "publisher": "Test Publisher", "image_url": "https://img/show.jpg", "language": "en-us"}
    ep = items[0]
    assert ep["guid"] == "guid-12"
    assert ep["release_date"] == "2026-12-07"
    assert ep["duration_s"] == 5400
    assert ep["description"] == "About sleep & memory."
    assert ep["audio_url"] == "https://cdn/ep12.mp3"
    assert ep["image_url"] == "https://img/show.jpg"
    assert [t["type"] for t in ep["transcript_urls"]] == ["text/plain", "text/vtt", "application/x-subrip"]
    assert ep["transcript_urls"][0]["language"] == "en-us"  # inherited from channel
    assert ep["transcript_urls"][2]["language"] == "es"
    assert items[1]["transcript_urls"] == [] and items[1]["image_url"] == "https://img/ep11.jpg"
    assert items[1]["duration_s"] == 3600


@pytest.mark.parametrize("raw,secs", [("5025", 5025), ("1:23:45", 5025), ("83:45", 5025), ("", None), ("abc", None)])
def test_parse_duration(raw, secs):
    assert podcasts.parse_duration(raw) == secs


def test_parse_feed_rejects_garbage():
    with pytest.raises(podcasts.PodcastError):
        podcasts.parse_feed(b"<html>not a feed")


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.setattr(podcasts, "_load_feed", lambda url: podcasts.parse_feed(FEED))


def test_match_feed_episode_by_title_and_guid(feed):
    item, score, _ = podcasts.match_feed_episode("x", "The Science of Sleep", "2026-12-07", 5400, show_name="Test Show")
    assert item["guid"] == "guid-12" and score >= 85
    item, score, how = podcasts.match_feed_episode("x", "whatever", guid="guid-11")
    assert item["guid"] == "guid-11" and how == "guid"
    item, _, note = podcasts.match_feed_episode("x", "Totally Different Topic About Whales")
    assert item is None and "no episode" in note


def test_match_feed_episode_rejects_wrong_part_and_breaks_ties(monkeypatch):
    items = [
        {"guid": "p2", "title": "Watergate (Part 2)", "release_date": "2026-12-07", "duration_s": 3600, "transcript_urls": []},
        {"guid": "p1-far", "title": "Watergate (Part 1)", "release_date": "2026-12-09", "duration_s": 3800, "transcript_urls": []},
        {"guid": "p1-exact", "title": "Watergate (Part 1)", "release_date": "2026-12-07", "duration_s": 3605, "transcript_urls": []},
    ]
    monkeypatch.setattr(podcasts, "_load_feed", lambda url: ({"title": "History"}, items))
    item, _, _ = podcasts.match_feed_episode("x", "Watergate (Part 1)", "2026-12-07", 3600)
    assert item["guid"] == "p1-exact"

    # When only Part 2 exists, searching for Part 1 must return None (not Part 2).
    monkeypatch.setattr(podcasts, "_load_feed", lambda url: ({"title": "History"}, [items[0]]))
    item, _, _ = podcasts.match_feed_episode("x", "Watergate (Part 1)", "2026-12-07", 3600)
    assert item is None


def test_transcript_link_preference():
    _, items = podcasts.parse_feed(FEED)
    ranked = sorted(items[0]["transcript_urls"], key=tr._rank_transcript_link)
    assert [l["url"] for l in ranked] == ["https://cdn/ep12.vtt", "https://cdn/ep12.txt", "https://cdn/ep12.es.srt"]


def test_estimated_timing_for_untimed_text():
    segs = [Segment(0, "word " * 100), Segment(0, "word " * 100), Segment(0, "word " * 100)]
    out, est = tr._with_estimated_timing(segs, duration_s=300)
    assert est and [s.start for s in out] == [0.0, 100.0, 200.0]
    timed = [Segment(0, "a"), Segment(5, "b")]
    assert tr._with_estimated_timing(timed, 100) == (timed, False)


# --- find_transcript orchestration -------------------------------------------------

VTT_BODY = "WEBVTT\n\n" + "\n\n".join(
    f"00:{m:02d}:00.000 --> 00:{m:02d}:05.000\n" + " ".join(f"word{m}_{i}" for i in range(10)) for m in range(30)
)


@pytest.fixture
def iso(monkeypatch, tmp_path):
    """Isolate the disk cache and stub every network call; individual tests override."""
    monkeypatch.setattr(tr, "_cache_dir", lambda: tmp_path)
    monkeypatch.setattr(podcasts, "find_feed_for_show", lambda name, publisher=None: "https://feed/x")
    monkeypatch.setattr(podcasts, "_load_feed", lambda url: podcasts.parse_feed(FEED))
    monkeypatch.setattr(podcasts, "fetch_text", lambda url: (VTT_BODY, "text/vtt"))
    monkeypatch.setattr(tr.youtube, "search_videos", lambda q, limit=5: [])
    monkeypatch.setattr(tr.whisper, "available", lambda: False)
    calls = []

    def fake_caps(vid):
        calls.append(vid)
        return [Segment(i * 2.0, f"caption words number {i} here") for i in range(100)], {
            "language": "en", "language_name": "English", "is_generated": False}

    monkeypatch.setattr(tr.captions, "fetch_captions", fake_caps)
    return calls


def test_known_youtube_id_wins(iso):
    t = tr.find_transcript(EpisodeQuery(title="x", youtube_id="https://youtu.be/dQw4w9WgXcQ"))
    assert t.source == "youtube" and t.meta["youtube_id"] == "dQw4w9WgXcQ" and t.meta["caption_kind"] == "manual"
    # second call is served from cache: no new caption fetch
    tr.find_transcript(EpisodeQuery(title="x", youtube_id="dQw4w9WgXcQ"))
    assert iso == ["dQw4w9WgXcQ"]


def test_rss_transcript_used_before_youtube_search(iso):
    msgs = []
    t = tr.find_transcript(EpisodeQuery(title="The Science of Sleep", show_name="Test Show", duration_s=5400), msgs.append)
    assert t.source == "rss"
    assert t.meta["transcript_url"] == "https://cdn/ep12.vtt" and t.meta["timing"] == "exact"
    assert t.word_count() == 300
    assert any("RSS feed" in m for m in msgs)
    assert iso == []  # YouTube never touched


def test_youtube_search_fallback_records_match_score(iso, monkeypatch):
    monkeypatch.setattr(
        tr.youtube, "search_videos",
        lambda q, limit=5: [
            {"id": "aaaaaaaaaaa", "title": "Caffeine (clip)", "channel": "Test Show", "duration_s": 200},
            {"id": "bbbbbbbbbbb", "title": "Caffeine | Test Show", "channel": "Test Show", "duration_s": 3500},
        ],
    )
    t = tr.find_transcript(EpisodeQuery(title="Episode 11: Caffeine", show_name="Test Show", duration_s=3600))
    assert t.source == "youtube" and t.meta["youtube_id"] == "bbbbbbbbbbb"
    assert t.meta["match_score"] >= 75 and t.meta["matched_by"] == "search"


def test_weak_youtube_match_rejected_with_readable_message(iso, monkeypatch):
    monkeypatch.setattr(
        tr.youtube, "search_videos",
        lambda q, limit=5: [{"id": "ccccccccccc", "title": "Top 10 Coffee Facts", "channel": "Other", "duration_s": 3600}],
    )
    with pytest.raises(TranscriptNotFound) as e:
        tr.find_transcript(EpisodeQuery(title="Episode 11: Caffeine", show_name="Test Show", duration_s=3600))
    msg = str(e.value)
    assert msg.startswith("No transcript found:")
    assert "no RSS transcript" in msg and "no matching YouTube video" in msg and "Top 10 Coffee Facts" in msg


def test_captions_disabled_falls_through(iso, monkeypatch):
    def boom(vid):
        raise CaptionsUnavailable("captions are disabled for this YouTube video")

    monkeypatch.setattr(tr.captions, "fetch_captions", boom)
    with pytest.raises(TranscriptNotFound) as e:
        tr.find_transcript(EpisodeQuery(title="Not In Feed At All Whatsoever", youtube_id="dQw4w9WgXcQ"))
    assert "captions are disabled" in str(e.value)


def test_whisper_used_last_with_rss_audio(iso, monkeypatch):
    monkeypatch.setattr(tr.whisper, "available", lambda: True)
    seen = {}

    def fake_transcribe(audio_url=None, youtube_id=None, progress=None):
        seen["audio"] = audio_url
        return [Segment(0, "spoken words " * 150)], {"language": "en", "model": "base.en", "duration_s": 3600, "seconds_taken": 1}

    monkeypatch.setattr(tr.whisper, "transcribe", fake_transcribe)
    t = tr.find_transcript(EpisodeQuery(title="Episode 11: Caffeine", show_name="Test Show", duration_s=3600))
    assert t.source == "whisper" and seen["audio"] == "https://cdn/ep11.mp3"


def test_lookup_cache_keeps_same_titled_episodes_apart(iso, monkeypatch):
    # Two "Listener Q&A" episodes of one show must not share a cached transcript.
    videos = {"Q&A one": "aaaaaaaaaaa", "Q&A two": "bbbbbbbbbbb"}
    current = {}
    monkeypatch.setattr(
        tr.youtube, "search_videos",
        lambda q, limit=5: [{"id": current["id"], "title": "Listener Q&A | Test Show", "channel": "Test Show",
                             "duration_s": 3600}],
    )
    q1 = EpisodeQuery(title="Listener Q&A", show_name="Test Show", duration_s=3600, spotify_id="sp1")
    q2 = EpisodeQuery(title="Listener Q&A", show_name="Test Show", duration_s=3600, spotify_id="sp2")
    current["id"] = videos["Q&A one"]
    assert tr.find_transcript(q1).meta["youtube_id"] == "aaaaaaaaaaa"
    current["id"] = videos["Q&A two"]
    assert tr.find_transcript(q2).meta["youtube_id"] == "bbbbbbbbbbb"
    assert tr.find_transcript(q1).meta["youtube_id"] == "aaaaaaaaaaa"  # each keeps its own cache entry

    # Without a Spotify id, release date and duration tell them apart.
    a = EpisodeQuery(title="Listener Q&A", show_name="Test Show", duration_s=3600, release_date="2026-01-01")
    b = EpisodeQuery(title="Listener Q&A", show_name="Test Show", duration_s=3600, release_date="2026-02-01")
    assert tr._lookup_key(a) != tr._lookup_key(b)
    assert tr._lookup_key(a) == tr._lookup_key(EpisodeQuery(**a.to_dict()))


def test_feed_cache_is_a_small_lru_without_expired_entries(monkeypatch):
    import collections

    fetched = []

    def fake_get(url, params=None, max_bytes=None):
        fetched.append(url)
        return types.SimpleNamespace(content=FEED)

    clock = [1000.0]
    monkeypatch.setattr(podcasts, "_get", fake_get)
    monkeypatch.setattr(podcasts, "_feed_cache", collections.OrderedDict())
    monkeypatch.setattr(podcasts.time, "time", lambda: clock[0])

    for i in range(podcasts.FEED_CACHE_MAX):
        podcasts.feed_info(f"https://feed/{i}")
    podcasts.feed_info("https://feed/0")  # a hit refreshes its place in the LRU
    assert len(fetched) == podcasts.FEED_CACHE_MAX
    podcasts.feed_info("https://feed/new")
    assert len(podcasts._feed_cache) == podcasts.FEED_CACHE_MAX
    assert "https://feed/1" not in podcasts._feed_cache and "https://feed/0" in podcasts._feed_cache

    # Once the TTL passes, the next write drops every expired entry.
    clock[0] += podcasts.FEED_CACHE_TTL_S + 1
    podcasts.feed_info("https://feed/later")
    assert list(podcasts._feed_cache) == ["https://feed/later"]


def test_hostile_feed_text_is_read_in_linear_time():
    started = time.monotonic()
    _, items = podcasts.parse_feed(
        b"<rss><channel><title>S</title><item><guid>g</guid><title>" + b"(" * 300_000
        + b"</title><description>Notes " + b"&lt;" * 300_000 + b"</description></item></channel></rss>"
    )
    assert items[0]["description"].startswith("Notes <")
    matching.search_title(items[0]["title"])
    assert time.monotonic() - started < 3
