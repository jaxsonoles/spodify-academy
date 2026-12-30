"""Network safety helpers: SSRF protection and safe HTTP Retry-After parsing.

Every outbound request to a user-supplied or feed-supplied URL (RSS feeds,
`<podcast:transcript>` links, enclosure audio, web-push endpoints) must validate
the target URL before connecting and on every redirect hop so it cannot reach
localhost, LAN, link-local, or Tailscale/CGNAT services.

Validation resolves the host, but the HTTP client resolves it again when it
connects, so a DNS-rebinding host could answer with a public IP first and a
private one second. `safe_stream` and `safe_requests_session` therefore also
check the address the socket actually connected to, before any request bytes
are sent.
"""

from __future__ import annotations

import ipaddress
import math
import socket
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Iterator
from urllib.parse import urlsplit

import httpx

MAX_REDIRECTS = 5
MAX_SECONDS = 300.0  # one whole fetch, redirects and body included
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


class UnsafeURLError(ValueError):
    """A URL points to a disallowed scheme, unresolved host, or non-public address."""


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True for any IP that must not be reached by server-side fetches."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return _is_blocked_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None and _is_blocked_ip(ip.sixtofour):
            return True
        if ip.teredo is not None and (_is_blocked_ip(ip.teredo[0]) or _is_blocked_ip(ip.teredo[1])):
            return True
    if isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def resolve_host(host: str, port: int) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Resolve a hostname (or literal IP) to all its IP addresses."""
    try:
        return [ipaddress.ip_address(host)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise UnsafeURLError(f"Could not resolve host {host!r}") from e
    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    seen: set[str] = set()
    for _, _, _, _, sockaddr in infos:
        addr = sockaddr[0]
        if addr not in seen:
            seen.add(addr)
            ips.append(ipaddress.ip_address(addr))
    if not ips:
        raise UnsafeURLError(f"Could not resolve host {host!r}")
    return ips


def validate_url(url: str, *, https_only: bool = False) -> str:
    """Validate that `url` uses http(s) and resolves exclusively to public global IPs."""
    if not isinstance(url, str):
        raise UnsafeURLError("URL must be a string")
    raw = url.strip()
    if not raw or any(ch.isspace() or ord(ch) < 0x20 for ch in raw):
        raise UnsafeURLError("URL is empty or contains invalid characters")
    try:
        parts = urlsplit(raw)
    except ValueError as e:
        raise UnsafeURLError(f"Invalid URL: {e}") from e
    scheme = parts.scheme.lower()
    allowed = ("https",) if https_only else ("http", "https")
    if scheme not in allowed:
        need = "https://" if https_only else "http:// or https://"
        raise UnsafeURLError(f"URL must use {need}")
    host = parts.hostname
    if not host:
        raise UnsafeURLError("URL has no hostname")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as e:
        raise UnsafeURLError(f"Invalid port in URL: {e}") from e
    for ip in resolve_host(host, port):
        if _is_blocked_ip(ip):
            raise UnsafeURLError(f"Refusing to connect to non-public address for {host!r}")
    return raw


def check_peer(addr) -> None:
    """Raise UnsafeURLError when a connected socket's peer address (getpeername()) is non-public."""
    if not addr:
        raise UnsafeURLError("Could not determine the address the connection went to")
    host = addr[0] if isinstance(addr, tuple) else addr
    try:
        ip = ipaddress.ip_address(str(host).split("%", 1)[0])
    except ValueError as e:
        raise UnsafeURLError(f"Connected to an unrecognised address {host!r}") from e
    if _is_blocked_ip(ip):
        raise UnsafeURLError("Refusing to talk to a non-public address (the host's DNS changed after validation)")


def _check_new_connection(event: str, info: dict) -> None:
    """httpcore `trace` hook: vet a fresh TCP connection before TLS or the request goes out."""
    if event != "connection.connect_tcp.complete":
        return
    stream = info.get("return_value")
    if stream is None:
        return
    try:
        check_peer(stream.get_extra_info("server_addr"))
    except UnsafeURLError:
        stream.close()
        raise


def _check_response_peer(resp: httpx.Response) -> None:
    """Second line of defence: the response's own connection. Absent for mock transports."""
    stream = resp.extensions.get("network_stream")
    if stream is not None:
        check_peer(stream.get_extra_info("server_addr"))


@contextmanager
def _deadline(client: httpx.Client, seconds: float) -> Iterator[None]:
    """Close `client` after `seconds`, which ends whatever read it is waiting in."""
    expired = threading.Event()

    def expire() -> None:
        expired.set()
        client.close()

    timer = threading.Timer(seconds, expire)
    timer.daemon = True
    timer.start()
    try:
        yield
    except (httpx.HTTPError, RuntimeError) as e:  # RuntimeError: the next hop on a closed client
        if expired.is_set():
            raise httpx.ReadTimeout(f"took longer than {seconds:.0f} s") from e
        raise
    finally:
        timer.cancel()


@contextmanager
def safe_stream(
    url: str,
    *,
    params: dict | None = None,
    headers: dict | None = None,
    timeout: httpx.Timeout | float = 30.0,
    max_redirects: int = MAX_REDIRECTS,
    https_only: bool = False,
    transport: httpx.BaseTransport | None = None,
    max_seconds: float = MAX_SECONDS,
) -> Iterator[httpx.Response]:
    """Stream an HTTP GET while validating the initial URL, every redirect hop, and the
    address each connection actually reached.

    `timeout` bounds each read, so a server sending a byte now and then would hold the job
    thread for good. `max_seconds` bounds the whole fetch: past it the connection is closed
    and httpx.ReadTimeout raised."""
    current = validate_url(url, https_only=https_only)
    # trust_env=False: through an HTTP(S)_PROXY the peer would be the proxy, which the check rejects.
    with httpx.Client(
        timeout=timeout, follow_redirects=False, headers=headers, transport=transport, trust_env=False
    ) as client, _deadline(client, max_seconds):
        for hop in range(max_redirects + 1):
            req_params = params if hop == 0 else None
            with client.stream(
                "GET", current, params=req_params, extensions={"trace": _check_new_connection}
            ) as resp:
                _check_response_peer(resp)
                location = resp.headers.get("location")
                if resp.status_code in _REDIRECT_STATUSES and location:
                    if hop >= max_redirects:
                        raise UnsafeURLError(f"Too many redirects (max {max_redirects})")
                    next_url = str(resp.url.join(location))
                    current = validate_url(next_url, https_only=https_only)
                    continue
                yield resp
                return


def _peer_checked(conn_cls):
    """A urllib3 connection class that vets the connected peer before TLS or the request."""

    class PeerChecked(conn_cls):
        def _new_conn(self):
            sock = super()._new_conn()
            try:
                check_peer(sock.getpeername())
            except UnsafeURLError:
                sock.close()
                raise
            return sock

    return PeerChecked


def safe_requests_session(*, https_only: bool = False, max_redirects: int = MAX_REDIRECTS):
    """A `requests.Session` that validates every request, redirect hop, and connected peer."""
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.connection import HTTPConnection, HTTPSConnection
    from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

    class _HTTPPool(HTTPConnectionPool):
        ConnectionCls = _peer_checked(HTTPConnection)

    class _HTTPSPool(HTTPSConnectionPool):
        ConnectionCls = _peer_checked(HTTPSConnection)

    class _PeerCheckingAdapter(HTTPAdapter):
        def init_poolmanager(self, *args, **kwargs):
            super().init_poolmanager(*args, **kwargs)
            self.poolmanager.pool_classes_by_scheme = {"http": _HTTPPool, "https": _HTTPSPool}

    class _SafeSession(requests.Session):
        def send(self, request, **kwargs):
            validate_url(request.url, https_only=https_only)
            return super().send(request, **kwargs)

    session = _SafeSession()
    session.trust_env = False  # same reason as safe_stream: never route through a proxy
    session.max_redirects = max_redirects
    adapter = _PeerCheckingAdapter()
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


def parse_retry_after(
    value: str | None,
    default: float = 5.0,
    *,
    max_s: float | None = None,
    now: datetime | None = None,
) -> float:
    """Parse an HTTP Retry-After header (seconds or HTTP-date) safely into non-negative seconds."""
    if not value or not value.strip():
        wait = float(default)
    else:
        raw = value.strip()
        try:
            num = float(raw)
            wait = num if math.isfinite(num) and num >= 0 else float(default)
        except ValueError:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                ref = now or datetime.now(UTC)
                wait = max(0.0, (dt - ref).total_seconds())
            except (TypeError, ValueError, IndexError, OverflowError):
                wait = float(default)
    wait = max(0.0, wait)
    if max_s is not None:
        wait = min(wait, max_s)
    return wait
