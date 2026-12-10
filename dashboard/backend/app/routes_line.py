"""รับ webhook จาก LINE Messaging API · ตอนนี้ใช้เก็บ userId/groupId ของคนที่ทักหรือเพิ่มบอตเป็นเพื่อน
เพื่อเอาไปใส่ LINE_TO (คอนโซลไม่แสดง User ID เมื่อล็อกอินด้วย Business ID) · ต่อยอดปุ่ม "เป็นฉันเอง" (postback) ได้ที่นี่."""
import base64
import hashlib
import hmac
import json
import logging

from fastapi import APIRouter, HTTPException, Request

from .config import settings
from .db import SessionLocal
from .services import get_setting, set_setting
from .timeutil import iso, now

log = logging.getLogger("line")
router = APIRouter(prefix="/line")
SEEN_KEY = "line_seen_ids"  # รายการผู้ส่งล่าสุด เก็บใน settings
SEEN_MAX = 20


def valid_signature(secret: str, body: bytes, sig: str | None) -> bool:
    if not secret or not sig:
        return False
    mac = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    return hmac.compare_digest(mac, sig)


@router.post("/webhook")
async def webhook(request: Request):
    if not settings.line_channel_secret:
        raise HTTPException(503, {"code": "LINE_NOT_CONFIGURED", "message": "ยังไม่ได้ตั้ง LINE_CHANNEL_SECRET"})
    body = await request.body()
    if not valid_signature(settings.line_channel_secret, body, request.headers.get("x-line-signature")):
        raise HTTPException(401, {"code": "BAD_SIGNATURE", "message": "ลายเซ็นไม่ถูกต้อง"})
    events = json.loads(body or b"{}").get("events", [])  # ปุ่ม Verify ในคอนโซลส่ง events ว่าง
    seen = []
    for e in events:
        src = e.get("source") or {}
        sid = src.get("groupId") or src.get("roomId") or src.get("userId")
        if sid:
            seen.append({"id": sid, "type": src.get("type"), "event": e.get("type"), "ts": iso(now())})
            log.info("LINE %s from %s %s", e.get("type"), src.get("type"), sid)
    if seen:
        with SessionLocal() as db:
            old = [x for x in (get_setting(db, SEEN_KEY) or []) if x["id"] not in {s["id"] for s in seen}]
            set_setting(db, SEEN_KEY, (seen + old)[:SEEN_MAX])
            db.commit()
    return {"ok": True}
