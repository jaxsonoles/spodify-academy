"""Web-push subscriptions and a test send."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import push

router = APIRouter()


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class Subscription(BaseModel):
    endpoint: str = Field(min_length=1)
    keys: PushKeys


class Unsubscribe(BaseModel):
    endpoint: str


@router.post("/push/subscribe")
def subscribe(body: Subscription) -> dict:
    push.subscribe(body.endpoint, body.keys.model_dump())
    return {"ok": True}


@router.post("/push/unsubscribe")
def unsubscribe(body: Unsubscribe) -> dict:
    push.unsubscribe(body.endpoint)
    return {"ok": True}


@router.post("/push/test")
def test() -> dict:
    return {"sent": push.send_all("Spodify Academy", "Notifications are working 🎧", tag="test")}
