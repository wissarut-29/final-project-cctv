"""ตรรกะที่หลาย route ใช้ร่วมกัน: โหมด, ค่าตั้งค่า, ไซเรน, สถานะรวม 5 แบบ, สถิติ."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import AlarmLog, AuditLog, Camera, Event, Incident, ModeLog, NotificationLog, Setting
from .runtime import Siren, rt
from .timeutil import bkk_day_start, iso, now

DEFAULT_SETTINGS = {"line_enabled": True, "test_use_line": False}


def get_setting(db: Session, key: str):
    row = db.get(Setting, key)
    return DEFAULT_SETTINGS.get(key) if row is None else row.value


def set_setting(db: Session, key: str, value):
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def current_mode(db: Session) -> ModeLog:
    row = db.scalars(select(ModeLog).order_by(ModeLog.id.desc()).limit(1)).first()
    if row is None:
        row = ModeLog(mode="away", source="system")
        db.add(row)
        db.commit()
    elif row.mode not in ("home", "away"):  # โหมดกลางคืนถูกตัดตามเล่ม → ถือเป็นไม่อยู่บ้าน
        row = ModeLog(mode="away", source="system")
        db.add(row)
        db.commit()
    return row


def audit(db: Session, user_id, action: str, target: str | None = None, meta: dict | None = None, ip: str | None = None):
    db.add(AuditLog(user_id=user_id, action=action, target=target, meta=meta, ip=ip))


# ---------- ไซเรน ----------
def siren_on(db: Session, incident_id: int | None, source="policy"):
    t = now()
    if rt.siren is None:
        db.add(AlarmLog(incident_id=incident_id, action="siren_on", source=source))
    max_sec = int((get_setting(db, "detection") or {}).get("siren_max_sec", settings.siren_max_sec))
    rt.siren = Siren(incident_id=incident_id, started_at=t, ends_at=t + timedelta(seconds=max_sec))


def siren_off(db: Session, source="user", user_id=None):
    if rt.siren is None:
        return False
    db.add(AlarmLog(incident_id=rt.siren.incident_id, action="siren_off", source=source, user_id=user_id))
    rt.siren = None
    return True


def spotlight_on(db: Session, incident_id: int):
    """เปิดไฟ LED ในตัวกล้อง (สั่งผ่านเครือข่ายด้วย pytapo ในระบบจริง) · ชื่อฟังก์ชันเดิมคงไว้."""
    db.add(AlarmLog(incident_id=incident_id, action="light_on", source="policy"))
    sec = int((get_setting(db, "esp32") or {}).get("spotlight_on_sec", 120))
    rt.spotlight_until = now() + timedelta(seconds=sec)


# ---------- สถานะรวม ----------
def _fresh(component: str, max_age: int) -> bool:
    hb = rt.heartbeats.get(component)
    return bool(hb and hb["status"] != "down" and (now() - hb["ts"]).total_seconds() <= max_age)


def paths_ok():
    """(ทางภาพใช้ได้, ตู้ควบคุมไซเรนใช้ได้) · กล้องเป็นแหล่งข้อมูลเดียว ไม่มีเซ็นเซอร์แล้ว."""
    vision = _fresh("cam:front", settings.stale_vision_sec) and _fresh("pipeline", settings.stale_vision_sec)
    siren_box = _fresh("esp32", settings.stale_esp32_sec)
    return vision, siren_box


def overall_status(mode: str, blocked: bool = False) -> tuple[str, str]:
    """คืน (status, เหตุผล) ตาม 5 สถานะของอุปกรณ์ · 'unknown' ตัดสินที่หน้าเว็บ."""
    vision, siren_box = paths_ok()
    if mode == "home":
        return "off", "โหมดอยู่บ้าน ระบบบันทึกเหตุการณ์และแจ้งเฉพาะผู้บุกรุก ไม่เปิดไซเรน"
    if blocked:
        return "down", "มีสิ่งบดบังหน้ากล้อง ระบบตรวจจับไม่ได้ (แจ้ง LINE แล้ว)"
    if not vision:
        return "down", "กล้องหน้าบ้านขาดการเชื่อมต่อ ระบบตรวจจับไม่ได้ (แจ้ง LINE แล้ว)"
    if not siren_box:
        return "partial", "ตู้ควบคุมขาดการติดต่อ ไซเรนภายนอกใช้ไม่ได้ ใช้ไซเรนในตัวกล้องแทน"
    return "armed", "กล้องและตู้ควบคุมไซเรนทำงานครบ"


def line_quota_used(db: Session) -> int:
    t = now()
    month_start = t.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    used = db.scalar(select(func.coalesce(func.sum(NotificationLog.recipients), 0)).where(
        NotificationLog.channel == "line", NotificationLog.status == "sent", NotificationLog.sent_at >= month_start))
    return int(used or 0)


def today_stats(db: Session) -> dict:
    start = bkk_day_start()
    incs = db.scalars(select(Incident).where(Incident.started_at >= start)).all()
    lat = db.scalars(select(NotificationLog.latency_ms).where(NotificationLog.sent_at >= start,
                                                             NotificationLog.latency_ms.is_not(None))).all()
    return {
        "incidents": len(incs),
        "intruders": sum(1 for i in incs if i.max_level == "INTRUDER"),
        "false_alarms": sum(1 for i in incs if i.verdict == "false_positive"),
        "avg_latency_s": round(sum(lat) / len(lat) / 1000, 1) if lat else None,
    }


def build_status(db: Session) -> dict:
    from .schedule import next_change
    m = current_mode(db)
    blocked = db.scalar(select(func.count(Incident.id)).where(Incident.status != "closed", Incident.max_level == "FAIL_SAFE",
                                                              Incident.behavior == "camera_blocked")) or 0
    status, reason = overall_status(m.mode, blocked=bool(blocked))
    cam_keys = db.scalars(select(Camera.key).where(Camera.enabled.is_(True))).all()
    det = rt.last_detection if rt.last_detection and (now() - rt.last_detection["ts_dt"]).total_seconds() < 20 else None
    return {
        "server_time": iso(now()),
        "status": status, "reason": reason,
        "mode": m.mode, "mode_source": m.source, "mode_set_at": iso(m.ts),
        "siren": None if rt.siren is None else {"incident_id": rt.siren.incident_id, "ends_at": iso(rt.siren.ends_at)},
        "spotlight": bool(rt.spotlight_until and rt.spotlight_until > now()),
        "pending": None if rt.pending is None else {
            "incident_id": rt.pending.incident_id, "vlm_state": rt.pending.vlm_state,
            "vlm_deadline": iso(rt.pending.vlm_deadline), "siren_deadline": iso(rt.pending.siren_deadline)},
        "camera_online": _fresh("cam:front", settings.stale_vision_sec),
        "cameras_online": {k: _fresh(f"cam:{k}", settings.stale_vision_sec) for k in cam_keys},
        "next_change": next_change(db),
        "esp32_online": _fresh("esp32", settings.stale_esp32_sec),
        "last_detection": None if det is None else {k: v for k, v in det.items() if k != "ts_dt"},
        "open_count": db.scalar(select(func.count(Incident.id)).where(Incident.status == "open")) or 0,
        "today": today_stats(db),
        "line_quota": {"used": line_quota_used(db), "limit": settings.line_monthly_quota},
        "demo": settings.demo_mode,
    }


def incident_dict(db: Session, inc: Incident, with_events=False) -> dict:
    last_box = db.scalars(select(Event).where(Event.incident_id == inc.id, Event.bbox.is_not(None))
                          .order_by(Event.ts.desc()).limit(1)).first()
    count = db.scalar(select(func.count(Event.id)).where(Event.incident_id == inc.id)) or 0
    d = {
        "id": inc.id, "level": inc.max_level, "status": inc.status, "behavior": inc.behavior, "source": inc.source,
        "camera_id": inc.camera_id, "mode": inc.mode, "started_at": iso(inc.started_at), "last_event_at": iso(inc.last_event_at),
        "ended_at": iso(inc.ended_at), "event_count": count, "is_test": inc.is_test, "verdict": inc.verdict,
        "verdict_reason": inc.verdict_reason, "resolution": inc.resolution, "acked_at": iso(inc.acked_at),
        "bbox": last_box.bbox if last_box else None,
    }
    if with_events:
        evs = db.scalars(select(Event).where(Event.incident_id == inc.id).order_by(Event.ts, Event.id)).all()
        d["events"] = [{
            "id": e.id, "uid": e.event_uid, "ts": iso(e.ts), "level": e.level, "behavior": e.behavior, "source": e.source,
            "confidence": e.confidence, "track_id": e.track_id, "bbox": e.bbox, "sensor_ctx": e.sensor_ctx,
            "actions": e.actions, "policy_rule": e.policy_rule, "vlm_text": e.vlm_text, "vlm_label": e.vlm_label,
            "vlm_latency_ms": e.vlm_latency_ms, "t_notified": iso(e.t_notified),
        } for e in evs]
        d["notifications"] = [{"channel": n.channel, "status": n.status, "recipients": n.recipients, "error": n.error,
                               "latency_ms": n.latency_ms, "sent_at": iso(n.sent_at)}
                              for n in db.scalars(select(NotificationLog).where(NotificationLog.incident_id == inc.id).order_by(NotificationLog.id))]
        from .models import Media
        d["snapshots"] = [{"event_id": m.event_id, "url": f"/media/{m.token}.jpg", "at": iso(m.created_at)}
                          for m in db.scalars(select(Media).where(Media.incident_id == inc.id, Media.kind == "snapshot").order_by(Media.id))]
        d["clips"] = [{"event_id": m.event_id, "url": f"/media/{m.token}.mp4", "poster": f"/media/{m.token}.jpg", "at": iso(m.created_at)}
                      for m in db.scalars(select(Media).where(Media.incident_id == inc.id, Media.kind == "clip").order_by(Media.id))]
        d["alarms"] = [{"action": a.action, "source": a.source, "at": iso(a.requested_at)}
                       for a in db.scalars(select(AlarmLog).where(AlarmLog.incident_id == inc.id).order_by(AlarmLog.id))]
    return d
