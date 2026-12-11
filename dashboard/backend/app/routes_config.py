"""ตั้งค่าที่มีผลจริงกับระบบ: กล้อง, พื้นที่ (รั้วเสมือน), ค่าการตรวจจับ, ตารางโหมด, ผู้ใช้
ทุกการแก้นับ config_version ใหม่ ให้ pipeline โหลดผ่าน GET /internal/config (สเปก §2.1 zones.version, §3.2)
การกระทำที่ลดการป้องกันต้องใส่ PIN (สเปก §13.3)
"""
import re

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import check_pin, client_ip, current_user, err, require_role
from .db import get_db
from .enums import OBJECT_CLASSES
from . import watchdog as wd
from .models import AuditLog, Camera, ModeSchedule, User, WatchdogLog, Zone
from .pipeline_in import push_status
from .config import settings
from .schemas import LEGACY_SOURCE, CameraIn, CameraOpts, CamerasSaveIn, PinIn, DetectionIn, RestartIn, WatchdogIn, SchedulesSaveIn, UserCreateIn, UserUpdateIn, ZonesSaveIn
from .security import hash_secret, weak_pin
from .services import audit, get_setting, set_setting
from .timeutil import iso
from .ws import hub

router = APIRouter(prefix="/api/v1")
OWNER = require_role("owner")

DETECTION_DEFAULTS = {"dwell_sec_default": 60, "siren_delay_sec": 30, "vlm_timeout_sec": 10, "min_confidence": 0.5,
                      "confirm_frames": 3, "siren_max_sec": 180,
                      "model": "yolo11m", "iou": 0.45, "track_cooldown_sec": 30, "classes": list(OBJECT_CLASSES)}


def detection(db: Session) -> dict:
    saved = dict(get_setting(db, "detection") or {})
    if "entry_delay_sec" in saved and "siren_delay_sec" not in saved:  # ชื่อเดิมก่อนตัดเซ็นเซอร์
        saved["siren_delay_sec"] = saved["entry_delay_sec"]
    return {**DETECTION_DEFAULTS, **{k: v for k, v in saved.items() if k in DETECTION_DEFAULTS}}


def bump_version(db: Session) -> int:
    v = int(get_setting(db, "config_version") or 0) + 1
    set_setting(db, "config_version", v)
    return v


def cam_opts(db: Session, key: str) -> dict:
    return CameraOpts(**(get_setting(db, f"cam_opts:{key}") or {})).model_dump()


def camera_dict(c: Camera, zones: list[Zone] | None = None, opts: dict | None = None) -> dict:
    d = {"id": c.id, "key": c.key, "name": c.name, "location": c.location, "source_type": LEGACY_SOURCE.get(c.source_type, c.source_type),
         "source_ref": c.source_ref, "enabled": c.enabled, "is_demo": c.is_demo, "sort": c.sort,
         "opts": opts or CameraOpts().model_dump()}
    if zones is not None:
        d["zones"] = [zone_dict(z) for z in zones]
    return d


def zone_dict(z: Zone) -> dict:
    return {"id": z.id, "camera_id": z.camera_id, "name": z.name, "kind": z.kind, "points": z.points,
            "direction": z.direction, "dwell_sec": z.dwell_sec, "active_modes": z.active_modes, "enabled": z.enabled}


def full_config(db: Session) -> dict:
    cams = db.scalars(select(Camera).order_by(Camera.sort, Camera.id)).all()
    zones = db.scalars(select(Zone).order_by(Zone.sort, Zone.id)).all()
    return {"version": int(get_setting(db, "config_version") or 0), "detection": detection(db),
            "cameras": [camera_dict(c, [z for z in zones if z.camera_id == c.id], cam_opts(db, c.key)) for c in cams]}


async def changed(db: Session, what: str):
    v = bump_version(db)
    db.commit()
    await hub.broadcast("config", {"what": what, "version": v})
    return v


# ---------- อ่านค่า ----------
@router.get("/config")
def get_config(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return full_config(db)


# ---------- กล้อง ----------
def _key(name: str, db: Session) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "cam"
    n = db.scalar(select(func.count(Camera.id))) or 0
    key = base[:20] if base[0].isalpha() and base != "cam" else f"cam{n + 1}"  # ชื่อไทยล้วน → cam<n>
    while db.scalars(select(Camera).where(Camera.key == key)).first():
        n += 1
        key = f"{base[:16]}{n}"
    return key


@router.post("/cameras")
async def add_camera(body: CameraIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    sort = (db.scalar(select(func.max(Camera.sort))) or 0) + 1
    c = _create_camera(db, body, sort)
    audit(db, user.id, "camera.add", c.key, ip=client_ip(request))
    await changed(db, "cameras")
    return camera_dict(c, [], cam_opts(db, c.key))


def _create_camera(db: Session, body: CameraIn, sort: int) -> Camera:
    c = Camera(key=_key(body.name, db), name=body.name, location=body.location, source_type=body.source_type,
               source_ref=body.source_ref, enabled=body.enabled, sort=sort)
    db.add(c)
    db.flush()
    if body.opts:
        set_setting(db, f"cam_opts:{c.key}", body.opts.model_dump())
    return c


def _apply_camera(db: Session, c: Camera, body: CameraIn):
    c.name, c.location, c.source_type, c.source_ref, c.enabled = body.name, body.location, body.source_type, body.source_ref, body.enabled
    if body.opts:
        set_setting(db, f"cam_opts:{c.key}", body.opts.model_dump())


@router.put("/cameras/{cam_id}")
async def update_camera(cam_id: int, body: CameraIn, request: Request, user: User = Depends(OWNER),
                        db: Session = Depends(get_db)):
    c = db.get(Camera, cam_id)
    if c is None:
        raise err(404, "NOT_FOUND", "ไม่พบกล้องนี้")
    if c.enabled and not body.enabled:  # ปิดกล้อง = ลดการป้องกัน
        check_pin(db, user, body.pin, request, "camera.disable")
    _apply_camera(db, c, body)
    audit(db, user.id, "camera.update", c.key, {"enabled": c.enabled}, ip=client_ip(request))
    await changed(db, "cameras")
    return camera_dict(c, None, cam_opts(db, c.key))


@router.put("/cameras")
async def save_cameras(body: CamerasSaveIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    """บันทึกทุกกล้องในครั้งเดียว (ปุ่มบันทึกปุ่มเดียว) · มีการปิดกล้องอย่างน้อย 1 ตัว = ลดการป้องกัน ต้องใส่ PIN"""
    cams = {c.id: c for c in db.scalars(select(Camera))}
    for it in body.cameras:
        if it.id is not None and it.id not in cams:
            raise err(404, "NOT_FOUND", f"ไม่พบกล้อง id {it.id}")
    if any(it.id is not None and cams[it.id].enabled and not it.enabled for it in body.cameras):
        check_pin(db, user, body.pin, request, "camera.disable")
    sort = (db.scalar(select(func.max(Camera.sort))) or 0) + 1
    for it in body.cameras:
        if it.id is None:
            c = _create_camera(db, it, sort)
            sort += 1
            audit(db, user.id, "camera.add", c.key, ip=client_ip(request))
        else:
            c = cams[it.id]
            _apply_camera(db, c, it)
            audit(db, user.id, "camera.update", c.key, {"enabled": c.enabled}, ip=client_ip(request))
    v = await changed(db, "cameras")
    return {**full_config(db), "version": v}


VIDEO_EXT = {".mp4", ".webm", ".ogg", ".mov", ".m4v"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


@router.get("/config/samples")
def list_samples(user: User = Depends(OWNER)):
    """ไฟล์ใน web/samples ให้เลือกเป็นแหล่งภาพ (ไม่รับอัปโหลดผ่านเว็บ)"""
    d = settings.web_dir / "samples"
    files = sorted(f.name for f in d.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT | IMAGE_EXT) if d.is_dir() else []
    return {"dir": "web/samples", "items": files}


@router.delete("/cameras/{cam_id}")
async def delete_camera(cam_id: int, body: PinIn, request: Request, user: User = Depends(OWNER),
                        db: Session = Depends(get_db)):
    c = db.get(Camera, cam_id)
    if c is None:
        raise err(404, "NOT_FOUND", "ไม่พบกล้องนี้")
    check_pin(db, user, body.pin, request, "camera.delete")
    for z in db.scalars(select(Zone).where(Zone.camera_id == cam_id)):
        db.delete(z)
    if c.source_type == "go2rtc":
        from .routes_go2rtc import forget        # import ข้างในกัน import วน
        await forget(db, c.key, c.source_ref)
    db.delete(c)
    audit(db, user.id, "camera.delete", c.key, ip=client_ip(request))
    await changed(db, "cameras")
    return {"ok": True}


# ---------- พื้นที่ (บันทึกทั้งชุดต่อกล้อง ใส่ PIN ครั้งเดียว) ----------
@router.put("/cameras/{cam_id}/zones")
async def save_zones(cam_id: int, body: ZonesSaveIn, request: Request, user: User = Depends(OWNER),
                     db: Session = Depends(get_db)):
    c = db.get(Camera, cam_id)
    if c is None:
        raise err(404, "NOT_FOUND", "ไม่พบกล้องนี้")
    for z in body.zones:
        try:
            z.check_shape()
        except ValueError as e:
            raise err(422, "VALIDATION", str(e))
        if z.kind == "fence_line" and not z.direction:
            z.direction = "in"
    check_pin(db, user, body.pin, request, "zone.update")
    old = {z.id: z for z in db.scalars(select(Zone).where(Zone.camera_id == cam_id))}
    keep = set()
    for i, z in enumerate(body.zones):
        row = old.get(z.id) if z.id else None
        if row is None:
            row = Zone(camera_id=cam_id)
            db.add(row)
        row.name, row.kind, row.points, row.direction = z.name, z.kind, z.points, z.direction if z.kind == "fence_line" else None
        row.dwell_sec = z.dwell_sec if z.kind == "watch" else None
        row.active_modes, row.enabled, row.sort = list(z.active_modes), z.enabled, i
        db.flush()
        keep.add(row.id)
    for zid, row in old.items():
        if zid not in keep:
            db.delete(row)
    audit(db, user.id, "zone.update", c.key, {"count": len(body.zones)}, ip=client_ip(request))
    v = await changed(db, "zones")
    zones = db.scalars(select(Zone).where(Zone.camera_id == cam_id).order_by(Zone.sort)).all()
    return {"version": v, "zones": [zone_dict(z) for z in zones]}


# ---------- ค่าการตรวจจับ ----------
@router.get("/settings/detection")
def get_detection(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return detection(db)


@router.put("/settings/detection")
async def put_detection(body: DetectionIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    check_pin(db, user, body.pin, request, "detection.update")
    data = body.model_dump(exclude={"pin"})
    set_setting(db, "detection", data)
    audit(db, user.id, "settings.update", "detection", data, ip=client_ip(request))
    await changed(db, "detection")
    return detection(db)


# ---------- ตารางโหมด ----------
def schedule_list(db: Session):
    return [{"id": r.id, "mode": r.mode, "days": r.days, "start": r.start, "enabled": r.enabled}
            for r in db.scalars(select(ModeSchedule).order_by(ModeSchedule.start, ModeSchedule.id))]


@router.get("/schedules")
def get_schedules(user: User = Depends(current_user), db: Session = Depends(get_db)):
    from .schedule import next_change
    return {"rules": schedule_list(db), "next": next_change(db)}


@router.put("/schedules")
async def put_schedules(body: SchedulesSaveIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    from .schedule import next_change
    check_pin(db, user, body.pin, request, "schedule.update")  # ตารางที่เปลี่ยนเป็น home เองได้ = ลดการป้องกัน
    for r in db.scalars(select(ModeSchedule)):
        db.delete(r)
    for r in body.rules:
        db.add(ModeSchedule(mode=r.mode, days=r.days, start=r.start, enabled=r.enabled))
    audit(db, user.id, "schedule.update", meta={"rules": len(body.rules)}, ip=client_ip(request))
    await changed(db, "schedules")
    await push_status(db)
    return {"rules": schedule_list(db), "next": next_change(db)}


# ---------- ผู้ใช้ ----------
def user_dict(u: User):
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role, "active": u.active,
            "has_pin": bool(u.pin_hash), "created_at": u.created_at.isoformat() + "Z"}


@router.get("/users")
def list_users(user: User = Depends(OWNER), db: Session = Depends(get_db)):
    return {"items": [user_dict(u) for u in db.scalars(select(User).order_by(User.id))]}


@router.post("/users")
async def add_user(body: UserCreateIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    check_pin(db, user, body.pin, request, "user.create")
    if db.scalars(select(User).where(User.username == body.username)).first():
        raise err(409, "USERNAME_TAKEN", "มีชื่อผู้ใช้นี้แล้ว")
    pin_hash = None
    if body.role == "member":
        if not body.new_pin or (why := weak_pin(body.new_pin)):
            raise err(422, "WEAK_PIN", why if body.new_pin else "สมาชิกต้องตั้ง PIN 6 หลัก")
        pin_hash = hash_secret(body.new_pin)
    u = User(username=body.username, display_name=body.display_name, role=body.role,
             password_hash=hash_secret(body.password), pin_hash=pin_hash)
    db.add(u)
    audit(db, user.id, "user.create", body.username, {"role": body.role}, ip=client_ip(request))
    db.commit()
    return user_dict(u)


@router.put("/users/{uid}")
async def update_user(uid: int, body: UserUpdateIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u is None:
        raise err(404, "NOT_FOUND", "ไม่พบผู้ใช้นี้")
    if u.role == "owner" and not body.active:
        owners = db.scalar(select(func.count(User.id)).where(User.role == "owner", User.active.is_(True))) or 0
        if owners <= 1:
            raise err(409, "LAST_OWNER", "ปิดเจ้าของคนสุดท้ายไม่ได้")
    check_pin(db, user, body.pin, request, "user.update")
    u.active = body.active
    audit(db, user.id, "user.update", u.username, {"active": body.active}, ip=client_ip(request))
    db.commit()
    return user_dict(u)


# ---------- watchdog: รีสตาร์ทอุปกรณ์/บริการที่ค้าง ----------
WD_STATUS_KEEP = 20


def _wd_log_dict(r: WatchdogLog, names: dict) -> dict:
    return {"id": r.id, "component": r.component, "kind": r.kind, "status": r.status, "reason": r.reason,
            "by": names.get(r.user_id), "ts": iso(r.ts)}


@router.get("/watchdog")
def get_watchdog(user: User = Depends(OWNER), db: Session = Depends(get_db)):
    cfg = wd.config(db)
    comps = []
    for c in wd.components(db):
        last = db.scalars(select(WatchdogLog).where(WatchdogLog.component == c["component"], WatchdogLog.status != "skipped_limit")
                          .order_by(WatchdogLog.id.desc()).limit(1)).first()
        comps.append({**c, **wd.health_of(c["component"], cfg["after_sec"]),
                      "restarts_last_hour": wd.restarts_last_hour(db, c["component"]), "last_restart": iso(last.ts) if last else None})
    rows = db.scalars(select(WatchdogLog).order_by(WatchdogLog.id.desc()).limit(WD_STATUS_KEEP)).all()
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))}
    return {"config": cfg, "components": comps, "log": [_wd_log_dict(r, names) for r in rows],
            "executor": "simulated" if settings.demo_mode else "none"}


@router.put("/watchdog")
def put_watchdog(body: WatchdogIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    cur, new = wd.config(db), body.model_dump(exclude={"pin"})
    reducing = (cur["enabled"] and not new["enabled"]) or any(cur["targets"].get(k) and not v for k, v in new["targets"].items())
    if reducing:  # ปิด watchdog = อุปกรณ์ค้างแล้วไม่มีใครกู้ ถือเป็นการลดการป้องกัน
        check_pin(db, user, body.pin, request, "watchdog.disable")
    set_setting(db, "watchdog", new)
    audit(db, user.id, "watchdog.update", meta=new, ip=client_ip(request))
    db.commit()
    return get_watchdog(user, db)


@router.post("/watchdog/restart")
async def restart_component(body: RestartIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    comps = {c["component"]: c for c in wd.components(db)}
    if body.component not in comps:
        raise err(404, "NOT_FOUND", "ไม่พบอุปกรณ์นี้")
    check_pin(db, user, body.pin, request, "watchdog.restart")  # ระหว่างรีสตาร์ทไม่มีการเฝ้า ต้องใส่ PIN
    row = wd.request_restart(db, body.component, "manual", "สั่งจากหน้าเว็บ", user.id)
    audit(db, user.id, "watchdog.restart", body.component, ip=client_ip(request))
    db.commit()
    await hub.broadcast("watchdog", {"component": body.component})
    return _wd_log_dict(row, {user.id: user.display_name})


# ---------- บันทึกการแก้ไข (audit log) ----------
AUDIT_GROUPS = ("auth", "camera", "zone", "settings", "schedule", "mode", "siren", "incident", "user", "report", "watchdog")


@router.get("/audit")
def get_audit(limit: int = 50, before: int | None = None, group: str | None = None,
              user: User = Depends(OWNER), db: Session = Depends(get_db)):
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 200) + 1)
    if before:
        q = q.where(AuditLog.id < before)
    if group in AUDIT_GROUPS:
        cond = AuditLog.action.like(f"{group}.%")
        q = q.where(cond | (AuditLog.action == "login") if group == "auth" else cond)
    rows = db.scalars(q).all()
    more, rows = len(rows) > min(max(limit, 1), 200), rows[:min(max(limit, 1), 200)]
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))}
    return {"items": [{"id": r.id, "ts": iso(r.ts), "action": r.action, "target": r.target, "meta": r.meta, "ip": r.ip,
                       "user": users[r.user_id].display_name if r.user_id in users else None,
                       "username": users[r.user_id].username if r.user_id in users else None} for r in rows],
            "has_more": more}
