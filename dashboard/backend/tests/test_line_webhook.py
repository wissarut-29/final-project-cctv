"""webhook LINE: ตรวจลายเซ็น และเก็บ userId/groupId ผู้ส่งไว้ใช้ตั้ง LINE_TO"""
import base64
import hashlib
import hmac
import json

import pytest

from test_core import c  # noqa: F401  ใช้ fixture เดียวกัน (DB ทดสอบ)
from app.config import settings
from app.db import SessionLocal
from app.routes_line import SEEN_KEY
from app.services import get_setting

SECRET = "test-secret"


def sign(body: bytes) -> str:
    return base64.b64encode(hmac.new(SECRET.encode(), body, hashlib.sha256).digest()).decode()


@pytest.fixture()
def secret(monkeypatch):
    monkeypatch.setattr(settings, "line_channel_secret", SECRET)


def post(c, payload, sig=None):
    body = json.dumps(payload).encode()
    return c.post("/line/webhook", content=body,
                  headers={"content-type": "application/json", "x-line-signature": sig or sign(body)})


def test_no_secret_refuses(c, monkeypatch):
    monkeypatch.setattr(settings, "line_channel_secret", "")
    assert post(c, {"events": []}).status_code == 503


def test_bad_signature(c, secret):
    assert post(c, {"events": []}, sig="bad").status_code == 401


def test_verify_button_empty_events(c, secret):
    assert post(c, {"destination": "U0", "events": []}).status_code == 200


def test_stores_sender_ids(c, secret):
    uid, gid = "U" + "a" * 32, "C" + "b" * 32
    r = post(c, {"events": [
        {"type": "follow", "source": {"type": "user", "userId": uid}},
        {"type": "message", "source": {"type": "group", "groupId": gid, "userId": uid}},
    ]})
    assert r.status_code == 200
    with SessionLocal() as db:
        ids = [x["id"] for x in get_setting(db, SEEN_KEY)]
    assert ids[:2] == [uid, gid]
