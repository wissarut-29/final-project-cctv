"""อัปเดตเฟิร์มแวร์ตู้ ESP32 แบบดึง (HTTP OTA · 10 ธ.ค. 2569)

ทำไมแบบดึง: ตู้อยู่หลังเราเตอร์/hotspot เครื่องอื่นส่งเข้าไปหาตู้ไม่ได้ แต่ตู้ต่อออกมาหา broker ได้อยู่แล้ว
1. เจ้าของอัปโหลดไฟล์ .bin ในแดชบอร์ด (ใส่ PIN · หรือผู้ดูแล curl /internal/esp32/firmware บนเครื่องแม่ข่าย) · ตรวจว่าเป็นเฟิร์มแวร์ตู้ AI-IDS จากเครื่องหมาย AIIDS_FW=<รุ่น>
2. กด "ส่งอัปเดต" (ใส่ PIN) → สร้างลิงก์ดาวน์โหลดใช้ครั้งเดียว อายุ 10 นาที → ส่ง aiids/cmd/ota ทาง MQTT
3. ตู้ดาวน์โหลดเองผ่าน HTTPS ตรวจ SHA-256 ที่ได้จาก MQTT ก่อนติดตั้ง · ไม่ตรง = ทิ้ง
4. ตู้รีบูตเป็นรุ่นใหม่ · ถ้ารุ่นใหม่ต่อ Backend ไม่ได้ใน 5 นาที ตู้ย้อนกลับรุ่นเดิมเอง (rollback)
ความถูกต้องของไฟล์มาจาก SHA-256 ใน MQTT (broker มีรหัสผ่าน + ACL) ไม่ได้มาจากลิงก์
"""
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .auth import check_pin, client_ip, current_user, err, require_role
from .config import settings
from .db import get_db
from .models import User
from .runtime import rt
from .services import audit, get_setting, set_setting
from .timeutil import iso, now

def ota_on():
    """ใช้เฉพาะช่วงทดสอบ (ผู้ใช้สั่ง 10 ธ.ค. 69 · รีวิว #17): FW_OTA=0 (ค่าเริ่มต้น) = ปิดทั้งชุด เหลือ espota ในวงบ้าน
    ติดตั้งจริงต้องเอาไฟล์นี้ + ส่วนรับ aiids/cmd/ota ในเฟิร์มแวร์ออก"""
    if not settings.fw_ota:
        raise err(404, "OTA_OFF", "ปิดการอัปเดตเฟิร์มแวร์จากแดชบอร์ดอยู่ (FW_OTA=0)")


router = APIRouter(dependencies=[Depends(ota_on)])
OWNER = require_role("owner")

T_CMD_OTA = "aiids/cmd/ota"
T_OTA = "aiids/esp32/ota"
MAX_SIZE = 1966080            # ขนาดช่องแอปของ partition Minimal SPIFFS
LINK_TTL_S = 600
MARK = re.compile(rb"AIIDS_FW=([0-9A-Za-z.\-_]{1,24})\x00")

publish = None                # esp32_link.run() ตั้งให้ตอนต่อ MQTT: publish(topic, payload_str, qos)
link: dict | None = None      # {"token", "expires", "used"}
job: dict | None = None       # {"cmd_id", "version", "state", "pct", "reason", "at"}


def fw_path() -> Path:
    return settings.fw_dir / "aiids_box.bin"


def inspect(data: bytes) -> str:
    """คืนรุ่นเฟิร์มแวร์ · โยน ValueError ถ้าไม่ใช่ไฟล์ของตู้"""
    if not data or data[0] != 0xE9:
        raise ValueError("ไม่ใช่ไฟล์เฟิร์มแวร์ ESP32 (.bin ที่ได้จาก Export Compiled Binary)")
    if len(data) > MAX_SIZE:
        raise ValueError(f"ไฟล์ใหญ่เกินช่องเฟิร์มแวร์ ({len(data):,} > {MAX_SIZE:,} ไบต์)")
    m = MARK.search(data)
    if not m:
        raise ValueError("ไม่พบเครื่องหมาย AIIDS_FW ในไฟล์ (ต้องเป็นเฟิร์มแวร์ตู้ AI-IDS รุ่น 1.3.0 ขึ้นไป)")
    return m.group(1).decode()


def stored() -> dict | None:
    from .db import SessionLocal
    with SessionLocal() as db:
        meta = get_setting(db, "esp32_fw")
    return meta if meta and fw_path().exists() else None


def device_fw() -> str | None:
    hb = rt.heartbeats.get("esp32")
    return (hb or {}).get("metrics", {}).get("fw")


def state() -> dict:
    j = dict(job) if job else None
    hb = (rt.heartbeats.get("esp32") or {}).get("metrics", {})
    rebooted = j and j["state"] == "ok" and hb.get("uptime_s") is not None and hb["uptime_s"] < time.time() - j["at"]
    if j and (rebooted or (j["state"] in ("sent", "downloading", "ok") and j.get("from") != j["version"]
                           and device_fw() == j["version"])):
        j["state"] = "done"          # ตู้รีบูตแล้วรายงานรุ่นใหม่ (ลงรุ่นเดิมซ้ำ: ดูจากเวลาเปิดเครื่องหลังติดตั้ง)
    if j and j["state"] == "sent" and time.time() - j["at"] > 60:
        j["state"], j["reason"] = "fail", "no_reply"
    return {"stored": stored(), "job": j, "device_fw": device_fw(), "mqtt": publish is not None}


def on_report(d: dict):
    """aiids/esp32/ota จากตู้: {cmd_id, state: rejected|downloading|fail|ok, pct, reason}"""
    global job
    if not job or d.get("cmd_id") != job["cmd_id"] or job["state"] in ("fail", "rejected"):
        return
    job.update(state=str(d.get("state", "")), pct=int(d.get("pct") or 0), reason=d.get("reason"), at=time.time())
    if job["state"] in ("fail", "rejected", "ok"):
        from .db import SessionLocal
        with SessionLocal() as db:
            audit(db, None, f"esp32.ota_{job['state']}", job["version"], {"reason": job.get("reason")})
            db.commit()


@router.get("/api/v1/esp32/firmware")
def get_fw(user: User = Depends(current_user)):
    return state()


def store(db: Session, data: bytes, user_id, ip: str | None) -> dict:
    if len(data) > MAX_SIZE:
        raise err(413, "FW_TOO_BIG", "ไฟล์ใหญ่เกินช่องเฟิร์มแวร์")
    try:
        version = inspect(data)
    except ValueError as e:
        raise err(400, "FW_INVALID", str(e))
    settings.fw_dir.mkdir(parents=True, exist_ok=True)
    tmp = fw_path().with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(fw_path())
    meta = {"version": version, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "uploaded_at": iso(now())}
    set_setting(db, "esp32_fw", meta)
    audit(db, user_id, "esp32.firmware_upload", version, {"sha256": meta["sha256"][:16], "size": len(data)}, ip=ip)
    db.commit()
    return state()


@router.post("/api/v1/esp32/firmware")
async def upload_fw(request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    """ตัวไฟล์ส่งเป็น body ตรง ๆ (application/octet-stream) · PIN ใน header X-PIN"""
    check_pin(db, user, request.headers.get("x-pin"), request, "esp32.firmware_upload")
    if int(request.headers.get("content-length") or 0) > MAX_SIZE:
        raise err(413, "FW_TOO_BIG", "ไฟล์ใหญ่เกินช่องเฟิร์มแวร์")
    return store(db, await request.body(), user.id, client_ip(request))


class InstallIn(BaseModel):
    pin: str | None = None


def install(db: Session, user_id, ip: str | None) -> dict:
    global link, job
    meta = stored()
    if not meta:
        raise err(409, "FW_NONE", "ยังไม่ได้อัปโหลดไฟล์เฟิร์มแวร์")
    if publish is None:
        raise err(503, "MQTT_DOWN", "Backend ยังไม่ได้ต่อ MQTT สั่งตู้ไม่ได้")
    hb = rt.heartbeats.get("esp32")
    if not hb or hb["status"] == "down" or (now() - hb["ts"]).total_seconds() > settings.stale_esp32_sec:
        raise err(409, "ESP32_OFFLINE", "ตู้ขาดการติดต่ออยู่ รอให้ออนไลน์ก่อน")
    if rt.siren is not None:
        raise err(409, "SIREN_ACTIVE", "ไซเรนกำลังดังอยู่ ระหว่างอัปเดตไซเรนใช้ไม่ได้ ปิดก่อนแล้วค่อยสั่ง")
    if job and job["state"] in ("sent", "downloading") and time.time() - job["at"] < 120:
        raise err(409, "OTA_BUSY", "กำลังอัปเดตอยู่")
    base = settings.ota_base_url
    if not base.startswith("https://"):
        raise err(503, "OTA_URL", "ยังไม่ได้ตั้ง OTA_BASE_URL (ลิงก์ https ที่ตู้เข้าถึงได้)")
    link = {"token": secrets.token_urlsafe(24), "expires": time.time() + LINK_TTL_S, "used": False}
    job = {"cmd_id": uuid.uuid4().hex[:12], "version": meta["version"], "from": device_fw(), "state": "sent", "pct": 0,
           "reason": None, "at": time.time()}
    publish(T_CMD_OTA, json.dumps({"cmd_id": job["cmd_id"], "url": f"{base}/fw/{link['token']}.bin", "sha256": meta["sha256"],
                                   "size": meta["size"], "version": meta["version"], "issued_at": round(time.time(), 3)}), 1)
    audit(db, user_id, "esp32.firmware_install", meta["version"], {"from": job["from"]}, ip=ip)
    db.commit()
    return state()


@router.post("/api/v1/esp32/firmware/install")
def install_fw(body: InstallIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    check_pin(db, user, body.pin, request, "esp32.firmware_install")
    return install(db, user.id, client_ip(request))


# ผู้ดูแลส่งเฟิร์มแวร์จากเครื่องแม่ข่ายเองได้ (curl 127.0.0.1 + X-Api-Key) ไม่ต้องล็อกอินแดชบอร์ด · ใช้เฉพาะช่วงทดสอบเหมือน OTA ทั้งชุด
def require_key(x_api_key: str | None = Header(default=None)):   # เหมือน routes_internal.require_key (ไม่ import กัน import วน)
    if not x_api_key or not settings.internal_api_key or not hmac.compare_digest(x_api_key, settings.internal_api_key):
        raise err(401, "BAD_API_KEY", "ต้องมี X-Api-Key ที่ถูกต้อง")


internal_router = APIRouter(prefix="/internal", dependencies=[Depends(require_key), Depends(ota_on)])


@internal_router.get("/esp32/firmware")
def internal_get():
    return state()


@internal_router.post("/esp32/firmware")
async def internal_upload(request: Request, db: Session = Depends(get_db)):
    return store(db, await request.body(), None, "internal")


@internal_router.post("/esp32/firmware/install")
def internal_install(db: Session = Depends(get_db)):
    return install(db, None, "internal")


@router.get("/fw/{token}.bin", include_in_schema=False)
def download(token: str):
    """ตู้ดาวน์โหลดไฟล์ (ไม่มี session) · ลิงก์ใช้ได้ครั้งเดียว อายุ 10 นาที"""
    if not link or link["used"] or time.time() > link["expires"] or not secrets.compare_digest(token, link["token"]):
        raise err(404, "NOT_FOUND", "ไม่พบ")
    link["used"] = True
    if job and job["state"] == "sent":
        job.update(state="downloading", at=time.time())
    return FileResponse(fw_path(), media_type="application/octet-stream")
