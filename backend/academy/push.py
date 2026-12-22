"""Web push: one VAPID keypair for the life of the install, plus sending.

The private key is a PEM file in data_dir (generated on first use). Changing it
would silently invalidate every browser subscription, so it is never rotated.

Payload the service worker receives: {"title", "body", "url", "tag"}.
"""

from __future__ import annotations

import json
import logging
import os
import threading

import requests
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02, b64urlencode
from pywebpush import WebPushException, webpush

from . import netsafe
from .config import settings
from .db import now_iso, tx

log = logging.getLogger(__name__)
_lock = threading.Lock()


def _key_path():
    return settings.data_dir / "vapid_private.pem"


def _vapid() -> Vapid02:
    with _lock:
        path = _key_path()
        if not path.exists():
            v = Vapid02()
            v.generate_keys()
            tmp = path.with_suffix(".pem.tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "wb") as f:
                    f.write(v.private_pem())
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
            os.replace(tmp, path)
        return Vapid02.from_file(str(path))


def public_key() -> str:
    """The applicationServerKey for PushManager.subscribe (base64url, uncompressed point)."""
    raw = _vapid().public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64urlencode(raw)


def subscribe(endpoint: str, keys: dict) -> None:
    endpoint = netsafe.validate_url(endpoint, https_only=True)
    with tx() as conn:
        conn.execute(
            "INSERT INTO push_subscriptions(endpoint, keys, created_at) VALUES (?, ?, ?) "
            "ON CONFLICT(endpoint) DO UPDATE SET keys = excluded.keys",
            (endpoint, json.dumps({"p256dh": keys["p256dh"], "auth": keys["auth"]}), now_iso()),
        )


def unsubscribe(endpoint: str) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))


def send_all(title: str, body: str, *, url: str = "/", tag: str = "academy") -> int:
    """Send to every subscription; returns how many accepted it.

    404/410 mean the browser dropped the subscription, so delete it. Other
    failures are logged and the subscription is kept for next time.
    """
    with tx() as conn:
        subs = conn.execute("SELECT endpoint, keys FROM push_subscriptions").fetchall()
    if not subs:
        return 0
    vapid = _vapid()
    payload = json.dumps({"title": title, "body": body, "url": url, "tag": tag})
    sent = 0
    with netsafe.safe_requests_session(https_only=True) as session:
        for sub in subs:
            endpoint = sub["endpoint"]
            try:
                netsafe.validate_url(endpoint, https_only=True)
                webpush(
                    {"endpoint": endpoint, "keys": json.loads(sub["keys"])},
                    data=payload,
                    vapid_private_key=vapid,
                    vapid_claims={"sub": settings.contact_email},
                    timeout=15,
                    ttl=12 * 3600,
                    requests_session=session,
                )
                sent += 1
            except WebPushException as e:
                status = getattr(e.response, "status_code", None)
                if status in (404, 410):
                    unsubscribe(endpoint)
                else:
                    log.warning("push to %s failed: %s", endpoint[:60], e)
            except (requests.RequestException, ValueError, KeyError, TypeError) as e:
                log.warning("push to %s failed: %s", endpoint[:60], e)
            except Exception as e:  # noqa: BLE001 (one bad device must not abort others)
                log.warning("push to %s failed unexpectedly: %s", endpoint[:60], e)
    return sent
