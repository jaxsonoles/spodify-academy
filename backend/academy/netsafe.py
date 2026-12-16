"""Network safety helpers: SSRF protection and safe HTTP Retry-After parsing.

Every outbound request to a user-supplied or feed-supplied URL (RSS feeds,
`<podcast:transcript>` links, enclosure audio, web-push endpoints) must validate
the target URL before connecting and on every redirect hop so it cannot reach
localhost, LAN, link-local, or Tailscale/CGNAT services.
"""

from __future__ import annotations

import ipaddress
import math
import socket
from contextlib import contextmanager
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Iterator
from urllib.parse import urlsplit

import httpx

MAX_REDIRECTS = 5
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
) -> Iterator[httpx.Response]:
    """Stream an HTTP GET while validating the initial URL and every redirect hop."""
    current = validate_url(url, https_only=https_only)
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=headers, transport=transport) as client:
        for hop in range(max_redirects + 1):
            req_params = params if hop == 0 else None
            with client.stream("GET", current, params=req_params) as resp:
                location = resp.headers.get("location")
                if resp.status_code in _REDIRECT_STATUSES and location:
                    if hop >= max_redirects:
                        raise UnsafeURLError(f"Too many redirects (max {max_redirects})")
                    next_url = str(resp.url.join(location))
                    current = validate_url(next_url, https_only=https_only)
                    continue
                yield resp
                return


def safe_requests_session(*, https_only: bool = False, max_redirects: int = MAX_REDIRECTS):
    """A `requests.Session` that validates every request and redirect hop."""
    import requests

    class _SafeSession(requests.Session):
        def send(self, request, **kwargs):
            validate_url(request.url, https_only=https_only)
            return super().send(request, **kwargs)

    session = _SafeSession()
    session.max_redirects = max_redirects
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
