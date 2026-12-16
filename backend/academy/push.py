"""Web push: one VAPID keypair for the life of the install, plus sending.

The private key is a PEM file in data_dir (generated on first use). Changing it
would silently invalidate every browser subscription, so it is never rotated.

Payload the service worker receives: {"title", "body", "url", "tag"}.
"""

from __future__ import annotations

import json
import logging
import threading

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02, b64urlencode
from pywebpush import WebPushException, webpush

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
            v.save_key(str(path))
            path.chmod(0o600)
        return Vapid02.from_file(str(path))


def public_key() -> str:
    """The applicationServerKey for PushManager.subscribe (base64url, uncompressed point)."""
    raw = _vapid().public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64urlencode(raw)


def subscribe(endpoint: str, keys: dict) -> None:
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

    404/410 mean the browser dropped the subscription — delete it. Other
    failures are logged and the subscription is kept for next time.
    """
    with tx() as conn:
        subs = conn.execute("SELECT endpoint, keys FROM push_subscriptions").fetchall()
    if not subs:
        return 0
    vapid = _vapid()
    payload = json.dumps({"title": title, "body": body, "url": url, "tag": tag})
    sent = 0
    for sub in subs:
        try:
            webpush(
                {"endpoint": sub["endpoint"], "keys": json.loads(sub["keys"])},
                data=payload,
                vapid_private_key=vapid,
                vapid_claims={"sub": settings.contact_email},
                timeout=15,
                ttl=12 * 3600,
            )
            sent += 1
        except WebPushException as e:
            status = getattr(e.response, "status_code", None)
            if status in (404, 410):
                unsubscribe(sub["endpoint"])
            else:
                log.warning("push to %s failed: %s", sub["endpoint"][:60], e)
    return sent
