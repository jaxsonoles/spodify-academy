"""SSRF protection (netsafe), redirect validation, and safe Retry-After parsing."""

from __future__ import annotations

import ipaddress
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from academy import netsafe, podcasts
from academy.transcripts import whisper

PUBLIC_IP = ipaddress.ip_address("93.184.216.34")
PUBLIC_IP6 = ipaddress.ip_address("2606:4700:4700::1111")


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not-a-url",
        "file:///etc/passwd",
        "ftp://example.com/feed.xml",
        "gopher://127.0.0.1:70/",
        "http://127.0.0.1/secret",
        "http://127.0.0.2:8980/api/settings",
        "http://10.0.0.1/feed",
        "http://172.16.0.5/feed",
        "http://192.168.1.1/feed",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/tailscale",
        "http://100.127.255.254/tailscale",
        "http://0.0.0.0/",
        "http://224.0.0.1/",
        "http://240.0.0.1/",
        "http://[::1]/",
        "http://[fe80::1]/",
        "http://[fc00::1]/",
        "http://[fd7a:115c:a1e0::1]/",
        "http://[ff02::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:100.64.0.1]/",
        "https://example.com/\nnewline",
    ],
)
def test_validate_url_blocks_unsafe_targets(url):
    with pytest.raises(netsafe.UnsafeURLError):
        netsafe.validate_url(url)


def test_validate_url_allows_public_ips_and_enforces_https_only():
    assert netsafe.validate_url("http://93.184.216.34/feed.xml") == "http://93.184.216.34/feed.xml"
    assert netsafe.validate_url("https://[2606:4700:4700::1111]/feed.xml") == "https://[2606:4700:4700::1111]/feed.xml"
    assert netsafe.validate_url("https://93.184.216.34/push", https_only=True) == "https://93.184.216.34/push"
    with pytest.raises(netsafe.UnsafeURLError, match="https://"):
        netsafe.validate_url("http://93.184.216.34/push", https_only=True)


def test_validate_url_blocks_hostname_resolving_to_mixed_or_private_ips(monkeypatch):
    monkeypatch.setattr(netsafe, "resolve_host", lambda host, port: [PUBLIC_IP, ipaddress.ip_address("100.64.1.2")])
    with pytest.raises(netsafe.UnsafeURLError):
        netsafe.validate_url("https://rebind.example/feed")

    monkeypatch.setattr(netsafe, "resolve_host", lambda host, port: [PUBLIC_IP, PUBLIC_IP6])
    assert netsafe.validate_url("https://public.example/feed") == "https://public.example/feed"


def test_safe_stream_validates_every_redirect_hop(monkeypatch):
    def fake_resolve(host, port):
        if host == "public.example":
            return [PUBLIC_IP]
        if host == "internal.tailnet":
            return [ipaddress.ip_address("100.100.100.100")]
        raise netsafe.UnsafeURLError(f"unexpected host {host}")

    monkeypatch.setattr(netsafe, "resolve_host", fake_resolve)

    # Redirect to private/Tailscale host must be blocked before connecting.
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if req.url.host == "public.example":
            return httpx.Response(302, headers={"Location": "http://internal.tailnet/secret"})
        return httpx.Response(200, text="LEAKED")

    with pytest.raises(netsafe.UnsafeURLError):
        with netsafe.safe_stream("https://public.example/start", transport=httpx.MockTransport(handler)):
            pass
    assert seen == ["https://public.example/start"]


def test_safe_stream_allows_up_to_5_redirects_and_blocks_6th(monkeypatch):
    monkeypatch.setattr(netsafe, "resolve_host", lambda host, port: [PUBLIC_IP])

    def make_handler(hops: int):
        def handler(req: httpx.Request) -> httpx.Response:
            n = int(req.url.path.strip("/") or "0")
            if n < hops:
                return httpx.Response(302, headers={"Location": f"/{n + 1}"})
            return httpx.Response(200, text=f"ok-{n}")

        return handler

    with netsafe.safe_stream("https://public.example/0", transport=httpx.MockTransport(make_handler(5))) as r:
        assert r.read() == b"ok-5"

    with pytest.raises(netsafe.UnsafeURLError, match="Too many redirects"):
        with netsafe.safe_stream("https://public.example/0", transport=httpx.MockTransport(make_handler(6))):
            pass


def test_podcasts_get_blocks_ssrf_and_handles_retry_after(monkeypatch):
    orig_resolve = netsafe.resolve_host
    monkeypatch.setattr(
        netsafe,
        "resolve_host",
        lambda host, port: [PUBLIC_IP] if host == "public.example" else orig_resolve(host, port),
    )
    sleeps: list[float] = []
    monkeypatch.setattr(podcasts.time, "sleep", sleeps.append)

    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "not-a-number"})
        return httpx.Response(200, text="ok")

    monkeypatch.setattr(podcasts, "_transport", httpx.MockTransport(handler))
    r = podcasts._get("https://public.example/feed.xml")
    assert r.text == "ok" and sleeps == [2.0]

    # HTTP-date Retry-After should also work without raising ValueError.
    calls = 0
    sleeps.clear()
    future_hdr = format_datetime(datetime.now(UTC) + timedelta(seconds=4), usegmt=True)

    def date_handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": future_hdr})
        return httpx.Response(200, text="ok2")

    monkeypatch.setattr(podcasts, "_transport", httpx.MockTransport(date_handler))
    assert podcasts._get("https://public.example/feed.xml").text == "ok2"
    assert len(sleeps) == 1 and 0.0 <= sleeps[0] <= 10.0

    # SSRF target raises UnsafeURLError immediately (no retry).
    monkeypatch.setattr(podcasts, "_transport", None)
    with pytest.raises(netsafe.UnsafeURLError):
        podcasts._get("http://127.0.0.1:8980/api/settings")


def test_whisper_download_rejects_ssrf(tmp_path):
    with pytest.raises(whisper.WhisperUnavailable, match="refused audio URL"):
        whisper._download_url("http://100.64.0.1/private.mp3", tmp_path / "a.bin", lambda _: None)


def test_parse_retry_after_cases():
    now = datetime(2026, 5, 1, 12, 0, 0, tzinfo=UTC)
    assert netsafe.parse_retry_after(None, default=5) == 5.0
    assert netsafe.parse_retry_after("", default=5) == 5.0
    assert netsafe.parse_retry_after("7", default=5) == 7.0
    assert netsafe.parse_retry_after("7.5", default=5, max_s=6) == 6.0
    assert netsafe.parse_retry_after("garbage", default=5) == 5.0
    assert netsafe.parse_retry_after("-10", default=5) == 5.0
    assert netsafe.parse_retry_after("NaN", default=5) == 5.0
    assert netsafe.parse_retry_after("inf", default=5) == 5.0
    future = format_datetime(now + timedelta(seconds=12), usegmt=True)
    assert netsafe.parse_retry_after(future, default=5, now=now) == 12.0
    past = format_datetime(now - timedelta(seconds=12), usegmt=True)
    assert netsafe.parse_retry_after(past, default=5, now=now) == 0.0


@pytest.fixture
def loopback_server():
    """A real HTTP server on 127.0.0.1 that counts the requests it receives."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            body = b"internal secret"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://localhost:{server.server_address[1]}/secret", hits
    server.shutdown()
    server.server_close()


def _rebind(monkeypatch):
    """Validation sees a public IP; the client's own lookup then gets 127.0.0.1 (DNS rebinding)."""
    monkeypatch.setattr(netsafe, "resolve_host", lambda host, port: [PUBLIC_IP])


def test_safe_stream_blocks_dns_rebinding_before_sending(monkeypatch, loopback_server):
    url, hits = loopback_server
    _rebind(monkeypatch)
    with pytest.raises(netsafe.UnsafeURLError, match="non-public"):
        with netsafe.safe_stream(url) as r:
            r.read()
    assert hits == []  # the request never reached the server

    # The same path works when the peer is allowed, so the hook doesn't break real fetches.
    monkeypatch.setattr(netsafe, "_is_blocked_ip", lambda ip: False)
    with netsafe.safe_stream(url) as r:
        assert r.read() == b"internal secret"
    assert hits == ["/secret"]


def test_feed_and_audio_fetchers_block_dns_rebinding(monkeypatch, loopback_server, tmp_path):
    url, hits = loopback_server
    _rebind(monkeypatch)
    monkeypatch.setattr(podcasts, "_transport", None)
    with pytest.raises(netsafe.UnsafeURLError):
        podcasts._get(url)
    with pytest.raises(whisper.WhisperUnavailable, match="refused audio URL"):
        whisper._download_url(url, tmp_path / "a.mp3", lambda _m: None)
    assert hits == []


def test_requests_session_blocks_dns_rebinding(monkeypatch, loopback_server):
    url, hits = loopback_server
    _rebind(monkeypatch)
    with netsafe.safe_requests_session() as session:
        with pytest.raises(netsafe.UnsafeURLError, match="non-public"):
            session.get(url, timeout=5)
    assert hits == []

    monkeypatch.setattr(netsafe, "_is_blocked_ip", lambda ip: False)
    with netsafe.safe_requests_session() as session:
        assert session.get(url, timeout=5).content == b"internal secret"
    assert hits == ["/secret"]


def test_check_peer():
    netsafe.check_peer(("93.184.216.34", 443))
    netsafe.check_peer(("2606:4700:4700::1111", 443, 0, 0))
    for addr in [("127.0.0.1", 80), ("::1", 80, 0, 0), ("fe80::1%eth0", 80, 0, 2), ("100.100.1.1", 80), None]:
        with pytest.raises(netsafe.UnsafeURLError):
            netsafe.check_peer(addr)


@pytest.mark.parametrize("part", ["headers", "body"])
def test_a_dripping_server_is_cut_off(monkeypatch, part):
    """Every read timeout restarts with each byte, so only a limit on the whole request ends this."""
    import socket
    import threading
    import time

    listener = socket.create_server(("127.0.0.1", 0))

    def drip():
        conn, _ = listener.accept()
        with conn:
            conn.recv(4096)
            conn.sendall(b"HTTP/1.1 200 OK\r\n" + (b"\r\n" if part == "body" else b"X-Slow: "))
            try:
                for _ in range(200):
                    conn.sendall(b"x")
                    time.sleep(0.05)
            except OSError:
                pass

    threading.Thread(target=drip, daemon=True).start()
    monkeypatch.setattr(netsafe, "resolve_host", lambda host, port: [PUBLIC_IP])
    monkeypatch.setattr(netsafe, "_is_blocked_ip", lambda ip: False)
    started = time.monotonic()
    with pytest.raises(httpx.TimeoutException):
        with netsafe.safe_stream(f"http://127.0.0.1:{listener.getsockname()[1]}/", max_seconds=0.5) as r:
            r.read()
    assert time.monotonic() - started < 3
    listener.close()
