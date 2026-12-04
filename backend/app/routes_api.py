"""REST API สำหรับหน้าเว็บ (สเปก §3.1) · ทุก route ตรวจสิทธิ์ฝั่ง server"""
import csv
import io
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import COOKIE, check_pin, client_ip, current_user, err, require_role, start_session, user_from_token
from .config import settings
from .db import get_db
from .enums import BEHAVIOR_TH, LEVEL_TH, SOURCE_TH
from .models import AuthSession, Event, Incident, ModeLog, NotificationLog, User
from .pipeline_in import push_status
from .runtime import rt
from .schemas import FeedbackIn, LoginIn, ModeIn, NotifySettingsIn, PasswordIn, PinChangeIn, PinIn
from .security import LOCK_AFTER, hash_secret, lock_time, token_id, verify_secret, weak_pin
from .services import (audit, build_status, current_mode, get_setting, incident_dict, line_quota_used, paths_ok,
                       set_setting, siren_off)
from .timeutil import BKK, bkk_day_start, iso, now
from .ws import hub, viewer_status

router = APIRouter(prefix="/api/v1")
OWNER_MEMBER = require_role("owner", "member")


# ---------- auth ----------
@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    u = db.scalars(select(User).where(User.username == body.username)).first()
    if u and u.locked_until and u.locked_until > now():
        raise err(423, "LOGIN_LOCKED", "ล็อกอินผิดหลายครั้ง บัญชีนี้ถูกล็อก 15 นาที")
    if not u or not u.active or not verify_secret(body.password, u.password_hash):
        if u:
            u.failed_login_count += 1
            if u.failed_login_count >= LOCK_AFTER:
                u.locked_until, u.failed_login_count = lock_time(), 0
            audit(db, u.id, "auth.login_fail", ip=client_ip(request))
            db.commit()
        raise err(401, "BAD_CREDENTIALS", "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง")
    u.failed_login_count = 0
    start_session(db, u, request, response)
    audit(db, u.id, "login", ip=client_ip(request))
    db.commit()
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    tok = request.cookies.get(COOKIE)
    if tok and (s := db.get(AuthSession, token_id(tok))):
        s.revoked_at = now()
        db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/auth/password")
def change_password(body: PasswordIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """เปลี่ยนรหัสผ่านตัวเอง · ต้องใส่รหัสเดิม · ออกจากระบบเครื่องอื่นทั้งหมด (เครื่องนี้ยังอยู่)"""
    if not verify_secret(body.current, user.password_hash):
        audit(db, user.id, "auth.password_fail", ip=client_ip(request))
        db.commit()
        raise err(403, "BAD_PASSWORD", "รหัสผ่านเดิมไม่ถูกต้อง")
    if body.new == body.current:
        raise err(422, "SAME_PASSWORD", "รหัสผ่านใหม่ต้องไม่ซ้ำกับรหัสเดิม")
    user.password_hash = hash_secret(body.new)
    keep = token_id(request.cookies.get(COOKIE) or "")
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))):
        if s.id != keep:
            s.revoked_at = now()
    audit(db, user.id, "auth.password_change", ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/auth/pin")
def change_pin(body: PinChangeIn, request: Request, user: User = Depends(require_role("owner", "member")),
               db: Session = Depends(get_db)):
    """เปลี่ยน PIN ตัวเอง · ต้องใส่ PIN เดิม (ผิดนับรวมกับการล็อก 5 ครั้ง / 15 นาที) · ห้าม PIN ง่าย · ไม่เก็บค่า PIN ลง log"""
    check_pin(db, user, body.current, request, "auth.pin_change")
    bad = weak_pin(body.new)
    if bad:
        raise err(422, "WEAK_PIN", bad)
    if body.new == body.current:
        raise err(422, "SAME_PIN", "PIN ใหม่ต้องไม่ซ้ำกับ PIN เดิม")
    user.pin_hash = hash_secret(body.new)
    audit(db, user.id, "auth.pin_change", ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role,
            "has_pin": bool(user.pin_hash)}


# ---------- สถานะ ----------
@router.get("/status")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = build_status(db)
    return viewer_status(st) if user.role == "viewer" else st


@router.get("/incidents")
def list_incidents(days: int = 7, level: str | None = None, status: str | None = None, limit: int = 100,
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Incident).where(Incident.started_at >= now() - timedelta(days=days))
    if user.role == "viewer":
        q = q.where(Incident.is_test.is_(True))
    if level:
        q = q.where(Incident.max_level == level)
    if status == "open":
        q = q.where(Incident.status != "closed")
    elif status:
        q = q.where(Incident.status == status)
    rows = db.scalars(q.order_by(Incident.started_at.desc()).limit(min(limit, 500))).all()
    return {"items": [incident_dict(db, i) for i in rows]}


def _get_inc(db, inc_id: int, user: User) -> Incident:
    inc = db.get(Incident, inc_id)
    if inc is None or (user.role == "viewer" and not inc.is_test):
        raise err(404, "NOT_FOUND", "ไม่พบเหตุการณ์นี้")
    return inc


@router.get("/incidents/{inc_id}")
def get_incident(inc_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return incident_dict(db, _get_inc(db, inc_id, user), with_events=True)


@router.post("/incidents/{inc_id}/ack")
async def ack(inc_id: int, user: User = Depends(OWNER_MEMBER), db: Session = Depends(get_db)):
    inc = _get_inc(db, inc_id, user)
    if inc.status == "open":
        inc.status, inc.acked_by, inc.acked_at = "acked", user.id, now()
    audit(db, user.id, "incident.ack", str(inc_id))
    db.commit()
    await hub.broadcast("incident", {"id": inc.id, "status": inc.status}, is_test=inc.is_test)
    await push_status(db)
    return incident_dict(db, inc)


@router.post("/incidents/{inc_id}/resolve")
async def resolve(inc_id: int, user: User = Depends(OWNER_MEMBER), db: Session = Depends(get_db)):
    inc = _get_inc(db, inc_id, user)
    inc.status, inc.ended_at = "closed", now()
    audit(db, user.id, "incident.resolve", str(inc_id))
    db.commit()
    await hub.broadcast("incident", {"id": inc.id, "status": inc.status}, is_test=inc.is_test)
    await push_status(db)
    return incident_dict(db, inc)


@router.post("/incidents/{inc_id}/feedback")
async def feedback(inc_id: int, body: FeedbackIn, user: User = Depends(OWNER_MEMBER), db: Session = Depends(get_db)):
    inc = _get_inc(db, inc_id, user)
    inc.verdict, inc.verdict_reason = body.verdict, body.reason if body.verdict == "false_positive" else None
    audit(db, user.id, "incident.feedback", str(inc_id), {"verdict": body.verdict, "reason": body.reason})
    db.commit()
    await hub.broadcast("incident", {"id": inc.id}, is_test=inc.is_test)
    return incident_dict(db, inc)


# ---------- โหมดและไซเรน ----------
@router.put("/mode")
async def put_mode(body: ModeIn, request: Request, user: User = Depends(OWNER_MEMBER), db: Session = Depends(get_db)):
    cur = current_mode(db).mode
    if body.mode == cur:
        return build_status(db)
    if body.mode == "home":  # ลดการป้องกัน ต้องใส่ PIN ทุกครั้ง
        check_pin(db, user, body.pin, request, "mode.home")
    db.add(ModeLog(mode=body.mode, source="user", user_id=user.id))
    audit(db, user.id, "mode.change", body.mode, {"from": cur}, ip=client_ip(request))
    if body.mode == "home":
        from .pipeline_in import cancel_siren
        cancel_siren(db, source="mode", user_id=user.id)  # เปลี่ยนเป็นอยู่บ้านระหว่างนับถอยหลัง = ไม่เปิดไซเรน
    db.commit()
    await push_status(db)
    return build_status(db)


@router.post("/alarm/silence")
async def silence(body: PinIn, request: Request, user: User = Depends(OWNER_MEMBER), db: Session = Depends(get_db)):
    check_pin(db, user, body.pin, request, "siren.silence")
    if not siren_off(db, source="user", user_id=user.id):
        raise err(409, "SIREN_OFF", "ไซเรนไม่ได้ดังอยู่")
    audit(db, user.id, "siren.silence", ip=client_ip(request))
    db.commit()
    await push_status(db)
    return build_status(db)


@router.post("/alarm/cancel")
async def cancel_pending_siren(body: PinIn, request: Request, user: User = Depends(OWNER_MEMBER), db: Session = Depends(get_db)):
    """ยกเลิกไซเรนระหว่างนับถอยหลัง 30 วินาที (เล่ม 1.3.2 ข้อ 6) · ต้องใส่ PIN"""
    check_pin(db, user, body.pin, request, "siren.cancel")
    from .pipeline_in import cancel_siren
    if not cancel_siren(db, source="user", user_id=user.id):
        raise err(409, "NO_PENDING", "ไม่มีไซเรนที่กำลังนับถอยหลัง")
    audit(db, user.id, "siren.cancel", ip=client_ip(request))
    db.commit()
    await push_status(db)
    return build_status(db)


# ---------- สรุปผลและรายงาน ----------
@router.get("/stats/summary")
def summary(days: int = 7, user: User = Depends(current_user), db: Session = Depends(get_db)):
    start = bkk_day_start() - timedelta(days=days - 1)
    incs = db.scalars(select(Incident).where(Incident.started_at >= start)).all()
    to_local = lambda d: d.replace(tzinfo=timezone.utc).astimezone(BKK)  # noqa: E731
    per_day = {}
    for k in range(days):
        day = (start + timedelta(days=k)).replace(tzinfo=timezone.utc).astimezone(BKK).date().isoformat()
        per_day[day] = {"SUSPICIOUS": 0, "INTRUDER": 0, "FAIL_SAFE": 0}
    heat = [[0] * 24 for _ in range(7)]
    beh = {}
    for i in incs:
        loc = to_local(i.started_at)
        if loc.date().isoformat() in per_day and i.max_level in per_day[loc.date().isoformat()]:
            per_day[loc.date().isoformat()][i.max_level] += 1
        heat[loc.weekday()][loc.hour] += 1
        beh[i.behavior] = beh.get(i.behavior, 0) + 1
    normal = db.scalar(select(func.count(Event.id)).where(Event.ts >= start, Event.level == "NORMAL")) or 0
    notif = db.execute(select(NotificationLog.channel, NotificationLog.status, func.count(NotificationLog.id))
                       .where(NotificationLog.sent_at >= start).group_by(NotificationLog.channel, NotificationLog.status)).all()
    return {"days": [{"date": d, **v} for d, v in per_day.items()], "heat": heat,
            "behaviors": sorted(beh.items(), key=lambda x: -x[1]), "normal_events": normal,
            "notifications": [{"channel": c, "status": s, "count": n} for c, s, n in notif],
            "line_quota": {"used": line_quota_used(db), "limit": settings.line_monthly_quota}}


@router.get("/stats/quality")
def quality(days: int = 7, user: User = Depends(current_user), db: Session = Depends(get_db)):
    start = now() - timedelta(days=days)
    incs = db.scalars(select(Incident).where(Incident.started_at >= start)).all()
    tp = sum(1 for i in incs if i.verdict == "true_positive")
    fp = sum(1 for i in incs if i.verdict == "false_positive")
    lat = sorted(x for x in db.scalars(select(NotificationLog.latency_ms).where(
        NotificationLog.sent_at >= start, NotificationLog.latency_ms.is_not(None))).all())
    pct = lambda p: round(lat[min(len(lat) - 1, int(p * len(lat)))] / 1000, 1) if lat else None  # noqa: E731
    return {"precision": round(tp / (tp + fp), 2) if tp + fp else None, "tp": tp, "fp": fp,
            "false_per_day": round(fp / days, 2), "labelled": tp + fp, "total": len(incs),
            "latency_p50_s": pct(0.5), "latency_p95_s": pct(0.95), "latency_n": len(lat)}


@router.get("/reports/export.csv")
def export_csv(days: int = 7, include_test: bool = False, user: User = Depends(require_role("owner")),
               db: Session = Depends(get_db)):
    q = select(Incident).where(Incident.started_at >= now() - timedelta(days=days))
    if not include_test:
        q = q.where(Incident.is_test.is_(False))
    buf = io.StringIO()
    buf.write("﻿")  # ให้ Excel อ่านภาษาไทยได้
    w = csv.writer(buf)
    w.writerow(["id", "เริ่ม (เวลาไทย)", "ระดับ", "เรื่อง", "แหล่ง", "สถานะ", "ผลตรวจ", "ฉากทดสอบ"])
    for i in db.scalars(q.order_by(Incident.started_at)):
        w.writerow([i.id, i.started_at.replace(tzinfo=timezone.utc).astimezone(BKK).strftime("%Y-%m-%d %H:%M:%S"),
                    LEVEL_TH[i.max_level], BEHAVIOR_TH.get(i.behavior, i.behavior), SOURCE_TH.get(i.source, i.source),
                    i.status, i.verdict or "", "ใช่" if i.is_test else ""])
    audit(db, user.id, "report.export", meta={"days": days})
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="incidents-{days}d.csv"'})


@router.get("/health")
def health(user: User = Depends(current_user), db: Session = Depends(get_db)):
    vision, siren_box = paths_ok()
    comps = []
    for name in ("cam:front", "pipeline", "vlm", "esp32", "disk", "db"):
        hb = rt.heartbeats.get(name)
        comps.append({"component": name, "status": "unknown" if hb is None else hb["status"],
                      "metrics": hb["metrics"] if hb else {}, "seen": iso(hb["ts"]) if hb else None,
                      "age_s": round((now() - hb["ts"]).total_seconds()) if hb else None})
    return {"vision_ok": vision, "siren_box_ok": siren_box, "components": comps,
            "line_quota": {"used": line_quota_used(db), "limit": settings.line_monthly_quota},
            "line_configured": bool(settings.line_token and settings.line_to)}


# ---------- ตั้งค่าการแจ้งเตือน ----------
@router.get("/settings/notify")
def get_notify(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"line_enabled": get_setting(db, "line_enabled"), "test_use_line": get_setting(db, "test_use_line"),
            "line_quota": {"used": line_quota_used(db), "limit": settings.line_monthly_quota},
            "line_max_per_hour": settings.line_max_per_hour,
            "line_configured": bool(settings.line_token and settings.line_to)}


@router.put("/settings/notify")
def put_notify(body: NotifySettingsIn, request: Request, user: User = Depends(require_role("owner")),
               db: Session = Depends(get_db)):
    if body.line_enabled is False and get_setting(db, "line_enabled"):
        check_pin(db, user, body.pin, request, "notify.line_off")
    for k in ("line_enabled", "test_use_line"):
        v = getattr(body, k)
        if v is not None:
            set_setting(db, k, v)
            audit(db, user.id, "settings.update", k, {"value": v}, ip=client_ip(request))
    db.commit()
    return get_notify(user, db)
