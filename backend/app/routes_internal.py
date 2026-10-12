"""ทางเข้าสำหรับ pipeline / ESP32 (X-Api-Key) · ตอนติดตั้งจริงต้องแยกเป็น listener :3001 ใน Docker network เท่านั้น
ห้ามผ่าน Tunnel (สเปก §13.1) · ในต้นแบบนี้อยู่ใน app เดียวกันแต่บังคับ API key ทุก request
"""
import hmac

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from .auth import err
from .config import settings
from .db import get_db
from .models import ModeLog
from .pipeline_in import handle_event, handle_heartbeat, handle_sensor, handle_vlm, push_status
from .runtime import rt
from .schemas import EventIn, HeartbeatIn, SensorIn, VlmIn
from .services import current_mode, get_setting


def require_key(x_api_key: str | None = Header(default=None)):
    if not x_api_key or not hmac.compare_digest(x_api_key, settings.internal_api_key):
        raise err(401, "BAD_API_KEY", "ต้องมี X-Api-Key ที่ถูกต้อง")


router = APIRouter(prefix="/internal", dependencies=[Depends(require_key)])


@router.post("/events")
async def post_event(p: EventIn, db: Session = Depends(get_db)):
    return await handle_event(db, p)


@router.post("/events/{uid}/vlm")
async def post_vlm(uid: str, body: VlmIn, db: Session = Depends(get_db)):
    r = await handle_vlm(db, uid, body)
    if r is None:
        raise err(404, "EVENT_NOT_FOUND", "ไม่พบ event นี้")
    return r


@router.post("/heartbeat")
async def post_heartbeat(hb: HeartbeatIn, db: Session = Depends(get_db)):
    await handle_heartbeat(db, hb)
    return {"ok": True}


@router.post("/sensor")
async def post_sensor(s: SensorIn, db: Session = Depends(get_db)):
    await handle_sensor(db, s)
    return {"ok": True}


@router.post("/demo/mode")
async def demo_mode(body: dict, db: Session = Depends(get_db)):
    """ใช้เฉพาะตัวจำลอง (DEMO_MODE=1) · ระบบจริงเปลี่ยนโหมดได้จากผู้ใช้หรือตารางเวลาเท่านั้น."""
    _demo_only()
    if body.get("mode") not in ("home", "away", "night"):
        raise err(422, "VALIDATION", "mode ต้องเป็น home / away / night")
    if current_mode(db).mode != body["mode"]:
        db.add(ModeLog(mode=body["mode"], source="demo"))
        db.commit()
        await push_status(db)
    return {"ok": True}


@router.post("/demo/camera")
def demo_camera(body: dict):
    _demo_only()
    rt.demo_camera_down = bool(body.get("down"))
    return {"ok": True}


@router.post("/demo/line_fail")
def demo_line_fail(body: dict):
    _demo_only()
    rt.force_line_fail = bool(body.get("on"))
    return {"ok": True}


def _demo_only():
    if not settings.demo_mode:
        raise err(403, "DEMO_OFF", "ปิดโหมดสาธิตอยู่")


@router.get("/config")
def get_config(db: Session = Depends(get_db)):
    """pipeline โหลดทุกครั้งที่ config_version เปลี่ยน: โหมด, กล้อง, พื้นที่, ค่าการตรวจจับ."""
    from .routes_config import full_config
    m = current_mode(db)
    from .routes_settings import cfg
    return {"mode": m.mode, "mode_set_at": m.ts.isoformat() + "Z", "line_enabled": get_setting(db, "line_enabled"),
            "esp32": cfg(db, "esp32"), **full_config(db)}
