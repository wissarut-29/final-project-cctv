"""Watchdog: อุปกรณ์/บริการที่เงียบหรือแจ้งว่าล่มนานเกินกำหนด → ขอรีสตาร์ทเอง (จำกัดจำนวนครั้งต่อชั่วโมง)

ยังไม่มีตัวรับคำสั่งรีสตาร์ทจริง (MQTT ไป ESP32, docker restart ของ pipeline/VLM, API กล้อง)
จึงบันทึกคำขอไว้พร้อมสถานะตามจริง: โหมดสาธิต = "simulated" · ระบบจริง = "no_executor"
ห้ามแสดงว่ารีสตาร์ทสำเร็จจนกว่าจะต่อตัวรับคำสั่งแล้ว
"""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import Camera, WatchdogLog
from .runtime import rt
from .services import get_setting
from .timeutil import now

DEFAULTS = {"enabled": True, "after_sec": 120, "max_per_hour": 3,
            "targets": {"camera": True, "pipeline": True, "vlm": True, "esp32": True}}
GROUP_TH = {"camera": "กล้อง", "pipeline": "ตัวตรวจจับ (YOLO)", "vlm": "ตัวยืนยันภาพ (VLM)", "esp32": "ตู้ควบคุม ESP32"}
_bad_since: dict[str, object] = {}  # component -> เวลาแรกที่เห็นว่าเงียบ/ล่ม


def config(db: Session) -> dict:
    v = get_setting(db, "watchdog") or {}
    return {**DEFAULTS, **v, "targets": {**DEFAULTS["targets"], **(v.get("targets") or {})}}


def components(db: Session) -> list[dict]:
    cams = db.scalars(select(Camera).where(Camera.enabled.is_(True)).order_by(Camera.sort, Camera.id)).all()
    out = [{"component": f"cam:{c.key}", "group": "camera", "label": c.name} for c in cams]
    out += [{"component": k, "group": k, "label": GROUP_TH[k]} for k in ("pipeline", "vlm", "esp32")]
    return out


def health_of(comp: str, after_sec: int) -> dict:
    """ok / bad (เงียบหรือล่ม) / unknown (ยังไม่เคยได้ heartbeat ไม่นับว่าเสีย)"""
    hb = rt.heartbeats.get(comp)
    if hb is None:
        _bad_since.pop(comp, None)
        return {"state": "unknown", "age_s": None, "bad_for_s": None}
    age = (now() - hb["ts"]).total_seconds()
    bad = hb["status"] == "down" or age > min(30, after_sec)
    if not bad:
        _bad_since.pop(comp, None)
        return {"state": "ok", "age_s": round(age), "bad_for_s": None}
    since = _bad_since.setdefault(comp, now() if hb["status"] == "down" else hb["ts"])
    return {"state": "bad", "age_s": round(age), "bad_for_s": round((now() - since).total_seconds())}


def restarts_last_hour(db: Session, comp: str) -> int:
    return db.scalar(select(func.count(WatchdogLog.id)).where(
        WatchdogLog.component == comp, WatchdogLog.kind == "auto", WatchdogLog.status != "skipped_limit",
        WatchdogLog.ts >= now() - timedelta(hours=1))) or 0


def request_restart(db: Session, comp: str, kind: str, reason: str, user_id: int | None = None) -> WatchdogLog:
    row = WatchdogLog(component=comp, kind=kind, reason=reason, user_id=user_id,
                      status="simulated" if settings.demo_mode else "no_executor")
    db.add(row)
    _bad_since.pop(comp, None)  # เริ่มนับใหม่ ให้เวลาอุปกรณ์ฟื้นก่อนลองอีกรอบ
    return row


def tick(db: Session) -> list[WatchdogLog]:
    cfg = config(db)
    if not cfg["enabled"]:
        return []
    made = []
    for c in components(db):
        if not cfg["targets"].get(c["group"], True):
            continue
        h = health_of(c["component"], cfg["after_sec"])
        if h["state"] != "bad" or h["bad_for_s"] < cfg["after_sec"]:
            continue
        if restarts_last_hour(db, c["component"]) >= cfg["max_per_hour"]:
            last = db.scalars(select(WatchdogLog).where(WatchdogLog.component == c["component"])
                              .order_by(WatchdogLog.id.desc()).limit(1)).first()
            if last is None or last.status != "skipped_limit":  # บันทึกครั้งเดียว ไม่รก
                made.append(_skip(db, c["component"], cfg))
            continue
        made.append(request_restart(db, c["component"], "auto", f"เงียบ/ล่มนาน {h['bad_for_s']} วินาที"))
    return made


def _skip(db: Session, comp: str, cfg: dict) -> WatchdogLog:
    row = WatchdogLog(component=comp, kind="auto", status="skipped_limit",
                      reason=f"ครบ {cfg['max_per_hour']} ครั้งในชั่วโมงนี้ หยุดรีสตาร์ทเองและให้คนตรวจ")
    db.add(row)
    return row
