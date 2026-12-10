"""ภาพเหตุการณ์ (snapshot) จากโมเดล → เก็บ + แนบใน LINE + แสดงในหน้าเหตุการณ์ (10 ธ.ค. 2569)

live.py ส่ง JSON เหตุการณ์ทาง cctv/<cam>/event แล้วตามด้วย JPEG (960 px, q80) ทาง cctv/<cam>/snapshot ทันที
ภาพไม่มี event_id → ผูกกับเหตุการณ์ล่าสุดของกล้องนั้นที่เพิ่งเข้ามาไม่เกิน LINK_WINDOW_S

LINE ต้องดึงภาพเองจากลิงก์ https สาธารณะ → /media/<token>.jpg ไม่ต้องล็อกอิน แต่ token สุ่ม 24 ไบต์ เดาไม่ได้
ไฟล์อยู่ MEDIA_DIR · ลบตามระยะเก็บเหตุการณ์ (retention.incidents_days) ตอนล้างข้อมูลประจำวัน
คลิปวิดีโอ: clip.py (แถว kind="clip" ไฟล์ <token>.mp4 + ปก <token>.jpg)
"""
import asyncio
import secrets
from datetime import timedelta

from fastapi import APIRouter
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import err
from .config import settings
from .models import Event, Media
from .timeutil import now

router = APIRouter()
LINK_WINDOW_S = 30
MAX_BYTES = 5 * 1024 * 1024
WAIT_FOR_SNAPSHOT_S = 3.0     # LINE รอภาพได้ไม่เกินนี้ (เกณฑ์เล่ม LINE ≤ 15 วิ)


def save_snapshot(db: Session, camera_id: int | None, jpeg: bytes) -> Media | None:
    if not jpeg.startswith(b"\xff\xd8") or len(jpeg) > MAX_BYTES:
        return None
    ev = db.scalars(select(Event).where(Event.camera_id == camera_id, Event.created_at >= now() - timedelta(seconds=LINK_WINDOW_S))   # เวลารับ ไม่ใช่เวลาเครื่องโมเดล (นาฬิกาอาจไม่ตรง)
                    .order_by(Event.id.desc()).limit(1)).first()
    if ev is None:
        return None
    token = secrets.token_urlsafe(24)
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    (settings.media_dir / f"{token}.jpg").write_bytes(jpeg)
    m = Media(incident_id=ev.incident_id, event_id=ev.id, kind="snapshot", token=token, bytes=len(jpeg), created_at=now())
    db.add(m)
    db.commit()
    return m


def url(m: Media, ext: str = "jpg") -> str | None:
    """ลิงก์ https สาธารณะสำหรับ LINE · คลิปใช้ ext="mp4" (ภาพปกของคลิปคือ .jpg ชื่อเดียวกัน)"""
    base = settings.public_base_url or settings.ota_base_url
    return f"{base}/media/{m.token}.{ext}" if base.startswith("https://") else None


async def wait_snapshot(db: Session, event_id: int) -> Media | None:
    """ภาพมาหลัง JSON เหตุการณ์ไม่กี่ ms แต่ LINE อาจถูกเรียกก่อน → รอสั้น ๆ"""
    end = asyncio.get_running_loop().time() + WAIT_FOR_SNAPSHOT_S
    while True:
        m = db.scalars(select(Media).where(Media.event_id == event_id, Media.kind == "snapshot").limit(1)).first()
        if m is not None or asyncio.get_running_loop().time() >= end:
            return m
        await asyncio.sleep(0.25)
        db.expire_all()


def purge_incidents(db: Session, incident_ids: list[int]) -> int:
    old = db.scalars(select(Media).where(Media.incident_id.in_(incident_ids))).all()
    for m in old:
        for ext in ("jpg", "mp4"):
            (settings.media_dir / f"{m.token}.{ext}").unlink(missing_ok=True)
        db.delete(m)
    return len(old)


@router.get("/media/{name}", include_in_schema=False)
def get_media(name: str):
    """<token>.jpg = ภาพ/ปกคลิป · <token>.mp4 = คลิป (FileResponse รองรับ Range ให้มือถือเลื่อนดูได้)"""
    token, _, ext = name.rpartition(".")
    types = {"jpg": "image/jpeg", "mp4": "video/mp4"}
    if ext not in types or len(token) != 32 or not all(c.isalnum() or c in "-_" for c in token):
        raise err(404, "NOT_FOUND", "ไม่พบ")
    p = settings.media_dir / f"{token}.{ext}"
    if not p.exists():
        raise err(404, "NOT_FOUND", "ไม่พบ")
    return FileResponse(p, media_type=types[ext], headers={"Cache-Control": "private, max-age=86400"})
