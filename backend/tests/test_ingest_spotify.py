"""Spotify OAuth + listening history against httpx.MockTransport (payload shapes from the Web API docs)."""

import json
import time
import types
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from academy import spotify


@pytest.fixture
def store(monkeypatch):
    data: dict = {}
    monkeypatch.setattr(spotify, "get_setting", lambda k, default=None: data.get(k, default))
    monkeypatch.setattr(spotify, "set_setting", lambda k, v: data.pop(k, None) if v is None else data.__setitem__(k, v))
    monkeypatch.setattr(
        spotify,
        "settings",
        types.SimpleNamespace(
            spotify_client_id="cid",
            spotify_client_secret="secret",
            spotify_redirect_uri="https://birdserv.tail746162.ts.net:8446/api/spotify/callback",
            spotify_configured=True,
        ),
    )
    monkeypatch.setattr(spotify.time, "sleep", lambda s: None)
    return data


def use(monkeypatch, handler):
    monkeypatch.setattr(spotify, "_transport", httpx.MockTransport(handler))


def connected(store, expires_in=3600):
    store["spotify_token"] = {
        "access_token": "AT1", "refresh_token": "RT", "expires_at": int(time.time()) + expires_in,
        "scope": " ".join(spotify.SCOPES), "token_type": "Bearer",
    }


def ep(id, name, rp=None, show=None, release="2026-12-01", **kw):
    d = {
        "id": id, "name": name, "description": f"about {name}", "duration_ms": 3_600_000,
        "release_date": release, "release_date_precision": "day", "type": "episode",
        "images": [{"url": f"https://i.scdn.co/{id}.jpg", "height": 640, "width": 640}],
        "external_urls": {"spotify": f"https://open.spotify.com/episode/{id}"},
        "is_playable": True, "languages": ["en"],
    }
    if rp is not None:
        d["resume_point"] = {"fully_played": rp[0], "resume_position_ms": rp[1]}
    if show:
        d["show"] = show
    d.update(kw)
    return d


SHOW_A = {"id": "showA", "name": "Huberman Lab", "publisher": "Scicomm Media", "images": [{"url": "https://i/a.jpg"}]}
SHOW_B = {"id": "showB", "name": "Acquired", "publisher": "Ben Gilbert and David Rosenthal", "images": []}


def test_authorize_url(store):
    url = spotify.authorize_url("st4te")
    q = parse_qs(urlparse(url).query)
    assert url.startswith("https://accounts.spotify.com/authorize?")
    assert q["client_id"] == ["cid"] and q["response_type"] == ["code"] and q["state"] == ["st4te"]
    assert q["redirect_uri"] == ["https://birdserv.tail746162.ts.net:8446/api/spotify/callback"]
    assert set(q["scope"][0].split()) == {"user-read-playback-position", "user-library-read", "user-read-currently-playing"}


def test_not_configured(monkeypatch, store):
    store_settings = types.SimpleNamespace(spotify_configured=False)
    monkeypatch.setattr(spotify, "settings", store_settings)
    with pytest.raises(spotify.SpotifyAuthError, match="SPOTIFY_CLIENT_ID"):
        spotify.authorize_url("s")


def test_exchange_code_persists_token(monkeypatch, store):
    def handler(req: httpx.Request):
        assert req.url == "https://accounts.spotify.com/api/token"
        assert req.headers["authorization"].startswith("Basic ")
        body = parse_qs(req.content.decode())
        assert body["grant_type"] == ["authorization_code"] and body["code"] == ["C0DE"]
        return httpx.Response(200, json={"access_token": "AT", "token_type": "Bearer", "scope": "user-library-read",
                                          "expires_in": 3600, "refresh_token": "RT"})

    use(monkeypatch, handler)
    tok = spotify.exchange_code("C0DE")
    assert store["spotify_token"]["refresh_token"] == "RT" and tok["access_token"] == "AT"
    assert store["spotify_token"]["expires_at"] > time.time() + 3000
    assert spotify.is_connected()


def test_not_connected_raises(store):
    with pytest.raises(spotify.SpotifyAuthError):
        spotify.get_valid_token()


def test_expired_token_is_refreshed_and_refresh_token_kept(monkeypatch, store):
    connected(store, expires_in=-10)

    def handler(req):
        body = parse_qs(req.content.decode())
        assert body == {"grant_type": ["refresh_token"], "refresh_token": ["RT"]}
        return httpx.Response(200, json={"access_token": "AT2", "expires_in": 3600, "token_type": "Bearer"})

    use(monkeypatch, handler)
    assert spotify.get_valid_token() == "AT2"
    assert store["spotify_token"]["refresh_token"] == "RT"


def test_revoked_refresh_disconnects(monkeypatch, store):
    connected(store, expires_in=-10)
    store["spotify_user"] = {"display_name": "Jax", "image_url": None}
    use(monkeypatch, lambda req: httpx.Response(400, json={"error": "invalid_grant", "error_description": "Refresh token revoked"}))
    with pytest.raises(spotify.SpotifyAuthError, match="reconnect"):
        spotify.get_valid_token()
    assert "spotify_token" not in store
    assert "spotify_user" not in store


def test_invalid_client_refresh_does_not_disconnect(monkeypatch, store):
    connected(store, expires_in=-10)
    store["spotify_user"] = {"display_name": "Jax", "image_url": None}
    use(monkeypatch, lambda req: httpx.Response(400, json={"error": "invalid_client", "error_description": "Bad client"}))
    with pytest.raises(spotify.SpotifyAuthError, match="SPOTIFY_CLIENT_ID"):
        spotify.get_valid_token()
    assert "spotify_token" in store
    assert "spotify_user" in store
    assert spotify.is_connected()


def test_401_refreshes_once_then_succeeds(monkeypatch, store):
    connected(store)
    seen = []

    def handler(req):
        if req.url.host == "accounts.spotify.com":
            return httpx.Response(200, json={"access_token": "AT2", "expires_in": 3600})
        seen.append(req.headers["authorization"])
        if req.headers["authorization"] == "Bearer AT1":
            return httpx.Response(401, json={"error": {"status": 401, "message": "The access token expired"}})
        return httpx.Response(200, json={"id": "u1", "display_name": "Jax", "images": [{"url": "https://i/me.jpg"}]})

    use(monkeypatch, handler)
    assert spotify.current_user() == {"display_name": "Jax", "id": "u1", "image_url": "https://i/me.jpg"}
    assert seen == ["Bearer AT1", "Bearer AT2"]


def test_429_waits_retry_after(monkeypatch, store):
    connected(store)
    sleeps, n = [], {"i": 0}
    monkeypatch.setattr(spotify.time, "sleep", sleeps.append)

    def handler(req):
        n["i"] += 1
        if n["i"] == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, json={"id": "u1", "display_name": None, "images": []})

    use(monkeypatch, handler)
    assert spotify.current_user()["display_name"] == "u1"
    assert sleeps == [3]


def test_429_handles_http_date_and_non_numeric_retry_after(monkeypatch, store):
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    connected(store)
    sleeps, n = [], {"i": 0}
    monkeypatch.setattr(spotify.time, "sleep", sleeps.append)
    future_hdr = format_datetime(datetime.now(UTC) + timedelta(seconds=2), usegmt=True)

    def handler(req):
        n["i"] += 1
        if n["i"] == 1:
            return httpx.Response(429, headers={"Retry-After": "soon"})
        if n["i"] == 2:
            return httpx.Response(429, headers={"Retry-After": future_hdr})
        return httpx.Response(200, json={"id": "u1", "display_name": "Jax", "images": []})

    use(monkeypatch, handler)
    assert spotify.current_user()["display_name"] == "Jax"
    assert len(sleeps) == 2 and sleeps[0] == 5.0 and 0.0 <= sleeps[1] <= 5.0


def test_429_long_wait_gives_readable_error(monkeypatch, store):
    connected(store)
    use(monkeypatch, lambda req: httpx.Response(429, headers={"Retry-After": "7200"}))
    with pytest.raises(spotify.SpotifyError, match="rate limit"):
        spotify.current_user()


def test_429_quota_exceeded_not_retried(monkeypatch, store):
    connected(store)
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, headers={"Retry-After": "20"}, json={"error": {"status": 429}, "reason": "QUOTA_EXCEEDED"})

    use(monkeypatch, handler)
    with pytest.raises(spotify.SpotifyError, match="quota"):
        spotify.current_user()
    assert len(calls) == 1


def test_403_explains_dev_mode(monkeypatch, store):
    connected(store)
    use(monkeypatch, lambda req: httpx.Response(403, json={"error": {"status": 403, "message": "Forbidden"}}))
    with pytest.raises(spotify.SpotifyError, match="User Management"):
        spotify.current_user()


def history_handler(req: httpx.Request):
    path = req.url.path
    if path == "/v1/me/player/currently-playing":
        assert req.url.params["additional_types"] == "episode"
        return httpx.Response(200, json={
            "is_playing": True, "progress_ms": 600_000, "currently_playing_type": "episode",
            "item": ep("now1", "Playing Now", rp=(False, 0), show=SHOW_B, release="2026-10-01"),
        })
    if path == "/v1/me/episodes":
        return httpx.Response(200, json={"href": "", "limit": 50, "next": None, "offset": 0, "total": 2, "items": [
            {"added_at": "2026-12-01T00:00:00Z", "episode": ep("saved1", "Saved And Finished", rp=(True, 0), show=SHOW_B, release="2026-11-20")},
            {"added_at": "2026-12-02T00:00:00Z", "episode": ep("saved2", "Saved Never Played", rp=(False, 0), show=SHOW_B)},
        ]})
    if path == "/v1/me/shows":
        if req.url.params.get("offset") == "1":
            return httpx.Response(200, json={"next": None, "items": [{"added_at": "x", "show": SHOW_B}]})
        return httpx.Response(200, json={"next": "https://api.spotify.com/v1/me/shows?offset=1&limit=50",
                                         "items": [{"added_at": "x", "show": SHOW_A}]})
    if path == "/v1/shows/showA/episodes":
        return httpx.Response(200, json={"next": None, "items": [
            ep("a3", "Newest In Progress", rp=(False, 1_234_000), release="2026-12-14"),
            ep("a2", "Not Started", rp=(False, 0), release="2026-12-07"),
            None,
            ep("a1", "Old Finished", rp=(True, 0), release="2026-11-01"),
        ]})
    if path == "/v1/shows/showB/episodes":
        # saved1 again (dedupe) and the playing episode with an older resume point
        return httpx.Response(200, json={"next": None, "items": [
            ep("saved1", "Saved And Finished", rp=(True, 0), release="2026-11-20"),
            ep("now1", "Playing Now", rp=(False, 300_000), release="2026-10-01"),
        ]})
    return httpx.Response(404, json={"error": {"status": 404, "message": "nope"}})


def test_listening_history_merges_dedupes_and_sorts(monkeypatch, store):
    connected(store)
    use(monkeypatch, history_handler)
    hist = spotify.listening_history()
    assert [h["spotify_id"] for h in hist] == ["now1", "a3", "saved1", "a1"]
    now = hist[0]
    assert now["currently_playing"] and now["resume_ms"] == 600_000 and now["show_name"] == "Acquired"
    a3 = hist[1]
    assert a3 == {
        "spotify_id": "a3", "title": "Newest In Progress", "show_name": "Huberman Lab", "show_id": "showA",
        "publisher": "Scicomm Media", "description": "about Newest In Progress",
        "image_url": "https://i.scdn.co/a3.jpg", "duration_ms": 3_600_000, "release_date": "2026-12-14",
        "resume_ms": 1_234_000, "fully_played": False, "url": "https://open.spotify.com/episode/a3",
        "currently_playing": False,
    }
    assert hist[2]["fully_played"] is True
    assert spotify.listening_history(limit=2) == hist[:2]


def test_listening_history_nothing_playing(monkeypatch, store):
    connected(store)

    def handler(req):
        if req.url.path == "/v1/me/player/currently-playing":
            return httpx.Response(204)
        if req.url.path in ("/v1/me/episodes", "/v1/me/shows"):
            return httpx.Response(200, json={"items": [], "next": None})
        return httpx.Response(404)

    use(monkeypatch, handler)
    assert spotify.listening_history() == []


def test_release_date_precision():
    assert spotify._release_date({"release_date": "2019", "release_date_precision": "year"}) == "2019-01-01"
    assert spotify._release_date({"release_date": "2019-05", "release_date_precision": "month"}) == "2019-05-01"
    assert spotify._release_date({"release_date": "2019-05-06", "release_date_precision": "day"}) == "2019-05-06"


def test_token_never_logged_in_errors(monkeypatch, store):
    connected(store)
    use(monkeypatch, lambda req: httpx.Response(500, text="boom"))
    with pytest.raises(spotify.SpotifyError) as e:
        spotify.current_user()
    assert "AT1" not in str(e.value) and "secret" not in json.dumps(str(e.value))
