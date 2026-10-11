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
from .models import Camera, ModeSchedule, User, Zone
from .pipeline_in import push_status
from .schemas import CameraIn, DetectionIn, SchedulesSaveIn, UserCreateIn, UserUpdateIn, ZonesSaveIn
from .security import hash_secret, weak_pin
from .services import audit, get_setting, set_setting
from .ws import hub

router = APIRouter(prefix="/api/v1")
OWNER = require_role("owner")

DETECTION_DEFAULTS = {"dwell_sec_default": 60, "entry_delay_sec": 30, "min_confidence": 0.5,
                      "confirm_frames": 3, "siren_max_sec": 180, "night_requires_sensor": True}


def detection(db: Session) -> dict:
    return {**DETECTION_DEFAULTS, **(get_setting(db, "detection") or {})}


def bump_version(db: Session) -> int:
    v = int(get_setting(db, "config_version") or 0) + 1
    set_setting(db, "config_version", v)
    return v


def camera_dict(c: Camera, zones: list[Zone] | None = None) -> dict:
    d = {"id": c.id, "key": c.key, "name": c.name, "location": c.location, "source_type": c.source_type,
         "source_ref": c.source_ref, "enabled": c.enabled, "is_demo": c.is_demo, "sort": c.sort}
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
            "cameras": [camera_dict(c, [z for z in zones if z.camera_id == c.id]) for c in cams]}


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
    key = base[:20] if base != "cam" else f"cam{n + 1}"
    while db.scalars(select(Camera).where(Camera.key == key)).first():
        n += 1
        key = f"{base[:16]}{n}"
    return key


@router.post("/cameras")
async def add_camera(body: CameraIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    sort = (db.scalar(select(func.max(Camera.sort))) or 0) + 1
    c = Camera(key=_key(body.name, db), name=body.name, location=body.location, source_type=body.source_type,
               source_ref=body.source_ref, enabled=body.enabled, sort=sort)
    db.add(c)
    db.flush()
    audit(db, user.id, "camera.add", c.key, ip=client_ip(request))
    await changed(db, "cameras")
    return camera_dict(c, [])


@router.put("/cameras/{cam_id}")
async def update_camera(cam_id: int, body: CameraIn, request: Request, user: User = Depends(OWNER),
                        db: Session = Depends(get_db)):
    c = db.get(Camera, cam_id)
    if c is None:
        raise err(404, "NOT_FOUND", "ไม่พบกล้องนี้")
    if c.enabled and not body.enabled:  # ปิดกล้อง = ลดการป้องกัน
        check_pin(db, user, body.pin, request, "camera.disable")
    c.name, c.location, c.source_type, c.source_ref, c.enabled = body.name, body.location, body.source_type, body.source_ref, body.enabled
    audit(db, user.id, "camera.update", c.key, {"enabled": c.enabled}, ip=client_ip(request))
    await changed(db, "cameras")
    return camera_dict(c)


@router.delete("/cameras/{cam_id}")
async def delete_camera(cam_id: int, request: Request, pin: str | None = None, user: User = Depends(OWNER),
                        db: Session = Depends(get_db)):
    c = db.get(Camera, cam_id)
    if c is None:
        raise err(404, "NOT_FOUND", "ไม่พบกล้องนี้")
    check_pin(db, user, request.headers.get("X-Pin") or pin, request, "camera.delete")
    for z in db.scalars(select(Zone).where(Zone.camera_id == cam_id)):
        db.delete(z)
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
