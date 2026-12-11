"""ตั้งค่าเพิ่มเติม (12 ต.ค. 2569): ตู้ควบคุม ESP32, การแจ้งเตือน (ทดสอบส่ง/ไม่แจ้งซ้ำ), ข้อมูล (ระยะเก็บ/ล้าง), ระบบ (ออกจากระบบอัตโนมัติ)
ทุกค่าเก็บในตาราง settings ไม่ต้องเพิ่มคอลัมน์ · ค่าที่ลดการป้องกันหรือลบข้อมูลต้องใส่ PIN (สเปก §13.3)
"""
from datetime import timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .auth import check_pin, client_ip, current_user, err, require_role
from .config import settings
from .db import get_db
from .models import AlarmLog, AuditLog, Event, Incident, NotificationLog, User, WatchdogLog
from .pipeline_in import push_status
from .runtime import Siren, rt
from .services import audit, get_setting, set_setting
from .timeutil import bkk_day_start, iso, now

router = APIRouter(prefix="/api/v1")
OWNER = require_role("owner")


# ---------- ค่าเริ่มต้นและรูปแบบข้อมูล ----------
class Esp32Cfg(BaseModel):
    spotlight_on_sec: int = Field(default=120, ge=10, le=1800)   # ไฟ LED ในตัวกล้องดับเองหลังเปิด (ชื่อเดิม spotlight)
    siren_test_sec: int = Field(default=3, ge=1, le=10)          # ปุ่มทดสอบไซเรนดังสั้น ๆ
    siren_volume: int = Field(default=10, ge=1, le=10)           # ระดับเสียงไซเรนตู้ 1–10 (ไม่มี 0 ผู้ใช้สั่ง 11 ธ.ค.) ใช้ทั้งเหตุจริงและทดสอบ
    heartbeat_sec: int = Field(default=5, ge=2, le=60)           # ESP32 ส่ง heartbeat ทุกกี่วินาที (ส่งให้ตัวเชื่อมผ่าน /internal/config)
    mqtt_broker: str = Field(default="mqtt://localhost:1883", max_length=128, pattern=r"^mqtts?://[A-Za-z0-9_.\-]+(:\d{1,5})?$")
    mqtt_topic: str = Field(default="aiids/esp32", max_length=64, pattern=r"^[A-Za-z0-9_\-/]+$")


class NotifyPrefs(BaseModel):
    cooldown_sec: int = Field(default=60, ge=0, le=3600)          # เรื่องน่าสงสัยจากจุดเดิม ไม่ส่งซ้ำภายใน (ผู้บุกรุก/ขัดข้องส่งเสมอ)
    quiet_test: bool = False                                      # ฉากทดสอบไม่ส่งออกนอกระบบ (บันทึกเป็น dry_run)


class RetentionCfg(BaseModel):
    incidents_days: int = Field(default=180, ge=7, le=3650)
    notify_log_days: int = Field(default=180, ge=7, le=3650)
    audit_days: int = Field(default=365, ge=30, le=3650)
    auto_purge: bool = True                                       # ล้างข้อมูลเกินกำหนดทุกวัน 03:00


class SystemCfg(BaseModel):
    idle_logout_min: int = Field(default=30, ge=0, le=240)        # 0 = ไม่ออกจากระบบเอง


DEFS = {"esp32": Esp32Cfg, "notify_prefs": NotifyPrefs, "retention": RetentionCfg, "system": SystemCfg}


def cfg(db: Session, key: str) -> dict:
    return DEFS[key](**(get_setting(db, key) or {})).model_dump()


# ---------- ตู้ควบคุม ESP32 ----------
@router.get("/esp32")
def esp32_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    hb = rt.heartbeats.get("esp32")
    day = bkk_day_start()
    count = lambda action: db.scalar(select(func.count(AlarmLog.id)).where(AlarmLog.action == action, AlarmLog.requested_at >= day)) or 0
    last = db.scalars(select(AlarmLog).order_by(AlarmLog.id.desc()).limit(8)).all()
    return {
        "online": bool(hb and hb["status"] != "down" and (now() - hb["ts"]).total_seconds() <= settings.stale_esp32_sec),
        "seen": iso(hb["ts"]) if hb else None, "metrics": hb["metrics"] if hb else {},
        "offline_after_sec": settings.stale_esp32_sec,
        "siren": None if rt.siren is None else {"ends_at": iso(rt.siren.ends_at), "test": rt.siren.incident_id is None},
        "spotlight_until": iso(rt.spotlight_until) if rt.spotlight_until and rt.spotlight_until > now() else None,
        "today": {"siren": count("siren_on"), "light": count("light_on")},
        "recent": [{"action": a.action, "source": a.source, "incident_id": a.incident_id, "at": iso(a.requested_at)} for a in last],
        "config": cfg(db, "esp32"),
    }


class Esp32In(Esp32Cfg):
    pin: str | None = None


@router.put("/settings/esp32")
async def put_esp32(body: Esp32In, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    data = body.model_dump(exclude={"pin"})
    set_setting(db, "esp32", data)
    audit(db, user.id, "settings.update", "esp32", data, ip=client_ip(request))
    from .routes_config import changed
    await changed(db, "esp32")
    return esp32_status(user, db)


class Esp32TestIn(BaseModel):
    target: Literal["siren", "spotlight", "all_off"]
    pin: str | None = None


@router.post("/esp32/test")
async def esp32_test(body: Esp32TestIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    """สั่งงานด้วยมือ: เปลี่ยนสถานะที่ backend ถือ (source of truth) แล้ว ESP32 ทำตาม
    ไซเรนทดสอบดังสั้นตามที่ตั้ง (ไม่เกิน 10 วินาที) · ดับทั้งหมดไม่ต้องใส่ PIN (เพิ่มความปลอดภัย ไม่ได้ลด)"""
    c = cfg(db, "esp32")
    t = now()
    if body.target == "all_off":
        if rt.siren is not None:
            db.add(AlarmLog(incident_id=rt.siren.incident_id, action="siren_off", source="user", user_id=user.id))
        rt.siren, rt.spotlight_until = None, None
    else:
        check_pin(db, user, body.pin, request, f"esp32.test_{body.target}")  # ไซเรนดังกลางดึกรบกวนบ้านข้างเคียง ต้องยืนยัน
        if body.target == "siren":
            if rt.siren is not None and rt.siren.incident_id is not None:
                raise err(409, "SIREN_ACTIVE", "ไซเรนกำลังดังจากเหตุจริงอยู่ ปิดก่อนแล้วค่อยทดสอบ")
            rt.siren = Siren(incident_id=None, started_at=t, ends_at=t + timedelta(seconds=c["siren_test_sec"]))
            db.add(AlarmLog(incident_id=None, action="siren_on", source="test", user_id=user.id))
        else:
            rt.spotlight_until = t + timedelta(seconds=c["spotlight_on_sec"])
            db.add(AlarmLog(incident_id=None, action="light_on", source="test", user_id=user.id))
    audit(db, user.id, "esp32.command", body.target, ip=client_ip(request))
    db.commit()
    await push_status(db)
    return esp32_status(user, db)


# ---------- การแจ้งเตือน ----------
@router.get("/settings/notify_prefs")
def get_notify_prefs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cfg(db, "notify_prefs")


@router.put("/settings/notify_prefs")
def put_notify_prefs(body: NotifyPrefs, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    data = body.model_dump()
    set_setting(db, "notify_prefs", data)
    audit(db, user.id, "settings.update", "notify_prefs", data, ip=client_ip(request))
    db.commit()
    return data


class NotifyTestIn(BaseModel):
    channel: Literal["line"] = "line"


@router.post("/settings/notify/test")
async def notify_test(body: NotifyTestIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    """ส่งข้อความทดสอบจริง 1 ข้อความ (LINE นับโควตา) · ไม่มี token = จำลองการส่ง"""
    from .notify import _send_line
    text = f"[ทดสอบ] AI-IDS ส่งข้อความทดสอบจาก {user.display_name}"
    st, n, error = await _send_line(db, text)
    db.add(NotificationLog(incident_id=None, channel=body.channel, status=st, recipients=n, error=error, sent_at=now()))
    audit(db, user.id, "notify.test", body.channel, {"status": st}, ip=client_ip(request))
    db.commit()
    return {"channel": body.channel, "status": st, "recipients": n, "error": error}


def should_skip(db: Session, inc: Incident) -> str | None:
    """คืนเหตุผลถ้าไม่ควรส่งออก: เรื่องน่าสงสัยจากจุดเดิมเพิ่งแจ้งไป หรือปิดการส่งฉากทดสอบ"""
    p = cfg(db, "notify_prefs")
    if inc.is_test and p["quiet_test"]:
        return "ปิดการส่งฉากทดสอบออกนอกระบบ"
    if inc.max_level == "SUSPICIOUS" and p["cooldown_sec"]:
        since = now() - timedelta(seconds=p["cooldown_sec"])
        recent = db.scalar(select(func.count(NotificationLog.id)).join(Incident, Incident.id == NotificationLog.incident_id).where(
            Incident.source == inc.source, Incident.id != inc.id, NotificationLog.sent_at >= since,
            NotificationLog.status.in_(["sent", "dry_run"])))
        if recent:
            return f"จุดเดียวกันเพิ่งแจ้งไปภายใน {p['cooldown_sec']} วินาที"
    return None


# ---------- ข้อมูล ----------
def _db_size() -> int | None:
    url = settings.database_url
    if url.startswith("sqlite:///"):
        p = Path(url.removeprefix("sqlite:///"))
        return p.stat().st_size if p.exists() else None
    return None


@router.get("/data/stats")
def data_stats(user: User = Depends(OWNER), db: Session = Depends(get_db)):
    c = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(*w)) or 0
    r = cfg(db, "retention")
    oldest = db.scalar(select(func.min(Incident.started_at)))
    return {
        "counts": {"incidents": c(Incident), "test_incidents": c(Incident, Incident.is_test.is_(True)), "events": c(Event),
                   "notifications": c(NotificationLog), "audit": c(AuditLog), "watchdog": c(WatchdogLog)},
        "expired": {"incidents": c(Incident, Incident.started_at < now() - timedelta(days=r["incidents_days"])),
                    "notifications": c(NotificationLog, NotificationLog.sent_at < now() - timedelta(days=r["notify_log_days"])),
                    "audit": c(AuditLog, AuditLog.ts < now() - timedelta(days=r["audit_days"]))},
        "oldest_incident": iso(oldest) if oldest else None,
        "db_bytes": _db_size(), "last_purge": get_setting(db, "last_purge"), "retention": r,
    }


class RetentionIn(RetentionCfg):
    pin: str | None = None


@router.put("/settings/retention")
def put_retention(body: RetentionIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    data = body.model_dump(exclude={"pin"})
    cur = cfg(db, "retention")
    if any(data[k] < cur[k] for k in ("incidents_days", "notify_log_days", "audit_days")):
        check_pin(db, user, body.pin, request, "retention.reduce")  # ลดระยะเก็บ = หลักฐานถูกลบเร็วขึ้น
    set_setting(db, "retention", data)
    audit(db, user.id, "settings.update", "retention", data, ip=client_ip(request))
    db.commit()
    return data_stats(user, db)


def _delete_incidents(db: Session, where) -> int:
    ids = db.scalars(select(Incident.id).where(where)).all()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        from .media import purge_incidents
        purge_incidents(db, part)                       # ลบไฟล์ภาพด้วย (แถวใน DB ลบตาม CASCADE ไม่ลบไฟล์)
        for m in (Event, NotificationLog, AlarmLog):
            db.execute(delete(m).where(m.incident_id.in_(part)))
        db.execute(delete(Incident).where(Incident.id.in_(part)))
    return len(ids)


def purge(db: Session, scope: str = "expired") -> dict:
    r = cfg(db, "retention")
    t = now()
    if scope == "test":
        out = {"incidents": _delete_incidents(db, Incident.is_test.is_(True)), "notifications": 0, "audit": 0}
    else:
        out = {"incidents": _delete_incidents(db, Incident.started_at < t - timedelta(days=r["incidents_days"])),
               "notifications": db.execute(delete(NotificationLog).where(NotificationLog.sent_at < t - timedelta(days=r["notify_log_days"]))).rowcount,
               "audit": db.execute(delete(AuditLog).where(AuditLog.ts < t - timedelta(days=r["audit_days"]))).rowcount}
        db.execute(delete(WatchdogLog).where(WatchdogLog.ts < t - timedelta(days=r["notify_log_days"])))
    set_setting(db, "last_purge", {"at": iso(t), "scope": scope, **out})
    return out


class PurgeIn(BaseModel):
    scope: Literal["expired", "test"] = "expired"
    pin: str | None = None


@router.post("/data/purge")
async def data_purge(body: PurgeIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    check_pin(db, user, body.pin, request, "data.purge")
    out = purge(db, body.scope)
    audit(db, user.id, "data.purge", body.scope, out, ip=client_ip(request))
    db.commit()
    await push_status(db)
    return {**out, "stats": data_stats(user, db)}


# ---------- ระบบ ----------
@router.get("/settings/system")
def get_system(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return cfg(db, "system")


@router.put("/settings/system")
def put_system(body: SystemCfg, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    data = body.model_dump()
    set_setting(db, "system", data)
    audit(db, user.id, "settings.update", "system", data, ip=client_ip(request))
    db.commit()
    return data
