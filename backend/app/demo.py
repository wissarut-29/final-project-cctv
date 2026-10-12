"""โหมดสาธิต (DEMO_MODE=1): อุปกรณ์จำลอง, ข้อมูลย้อนหลัง, ปุ่มเล่นฉาก · ปิดได้ตอนติดตั้งจริง"""
import asyncio
import random
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .auth import err, require_role
from .config import settings
from .db import SessionLocal, get_db
from .models import AlarmLog, Camera, Event, Incident, ModeLog, ModeSchedule, NotificationLog, User, Zone
from .pipeline_in import handle_event, handle_heartbeat, handle_sensor, handle_vlm, push_status
from .runtime import Runtime, rt
from .scenarios import SCENES
from .schemas import EventIn, HeartbeatIn, SensorIn, VlmIn
from .security import hash_secret
from .services import current_mode, get_setting, set_setting
from .timeutil import bkk_day_start, now
from .ws import hub


class LocalBus:
    async def event(self, d: dict) -> str:
        with SessionLocal() as db:
            await handle_event(db, EventIn(**d))
        return d["event_uid"]

    async def vlm(self, uid, text, label, ms):
        with SessionLocal() as db:
            await handle_vlm(db, uid, VlmIn(vlm_text=text, vlm_label=label, vlm_latency_ms=ms))

    async def sensor(self, name, value):
        with SessionLocal() as db:
            await handle_sensor(db, SensorIn(name=name, value=value))

    async def mode(self) -> str:
        with SessionLocal() as db:
            return current_mode(db).mode

    async def set_mode(self, mode):
        with SessionLocal() as db:
            if current_mode(db).mode != mode:
                db.add(ModeLog(mode=mode, source="demo"))
                db.commit()
                await push_status(db)

    async def camera_down(self, down: bool):
        rt.demo_camera_down = down
        with SessionLocal() as db:
            await handle_heartbeat(db, HeartbeatIn(component="cam:front", status="down" if down else "ok"))

    def line_fail(self, on: bool):
        rt.force_line_fail = on


_BOOT = now()  # ตู้จำลองเริ่มทำงานพร้อมเซิร์ฟเวอร์


async def virtual_devices():
    """จำลอง heartbeat ของกล้อง, pipeline, VLM, ESP32 ทุก 5 วินาที (ระบบจริงอุปกรณ์ส่งมาเอง)."""
    while True:
        with SessionLocal() as db:
            beats = [("pipeline", {"fps": round(random.uniform(15.6, 16.8), 1), "model": "YOLO11m"}),
                     ("vlm", {"latency_ms": random.randint(1300, 1900), "model": "Qwen3-VL-4B"}),
                     ("esp32", {"rssi": random.randint(-66, -58), "local_mode": False, "firmware": "demo-1.0", "ip": "192.168.1.50",
                                "uptime_s": int((now() - _BOOT).total_seconds())}),
                     ("disk", {"used_pct": 41}), ("db", {"ok": True})]
            for key in db.scalars(select(Camera.key).where(Camera.enabled.is_(True))).all():
                if key == "front" and rt.demo_camera_down:
                    continue
                beats.append((f"cam:{key}", {"resolution": "2560x1440" if key == "front" else "1920x1080", "codec": "H.264"}))
            for comp, m in beats:
                await handle_heartbeat(db, HeartbeatIn(component=comp, status="ok", metrics=m))
        await asyncio.sleep(5)


def ensure_users(db: Session):
    if db.scalars(select(User).limit(1)).first():
        return
    db.add_all([
        User(username="owner", display_name="เจ้าของบ้าน", role="owner",
             password_hash=hash_secret(settings.demo_password), pin_hash=hash_secret(settings.demo_pin)),
        User(username="member", display_name="สมาชิกในบ้าน", role="member",
             password_hash=hash_secret(settings.demo_password), pin_hash=hash_secret(settings.demo_pin)),
    ])
    db.commit()


def ensure_cameras(db: Session):
    """กล้องหน้าบ้านต้องมีเสมอ · โหมดสาธิตเพิ่มกล้องสาธิต 2 ตัวไว้ลองหน้าดูกล้องหลายช่อง พร้อมพื้นที่และตารางโหมดตัวอย่าง"""
    if db.scalars(select(Camera).limit(1)).first():
        return
    front = Camera(key="front", name="กล้องหน้าบ้าน", location="ประตูรั้วหน้าบ้าน",
                   source_type="demo" if settings.demo_mode else "go2rtc", source_ref="front", sort=0)
    db.add(front)
    if settings.demo_mode:
        db.add_all([Camera(key="side", name="ข้างบ้าน (สาธิต)", location="ทางเดินข้างบ้าน", source_type="demo",
                           source_ref="side", is_demo=True, sort=1),
                    Camera(key="garage", name="โรงรถ (สาธิต)", location="โรงรถ", source_type="demo",
                           source_ref="garage", is_demo=True, sort=2)])
    db.flush()
    db.add_all([
        Zone(camera_id=front.id, name="รั้วหน้าบ้าน", kind="fence_line", points=[[0.04, 0.68], [0.62, 0.64]],
             direction="in", active_modes=["away", "night"], sort=0),
        Zone(camera_id=front.id, name="หน้าประตูบ้าน", kind="watch",
             points=[[0.62, 0.62], [1.0, 0.58], [1.0, 1.0], [0.48, 1.0]], dwell_sec=None,
             active_modes=["home", "away", "night"], sort=1),
        Zone(camera_id=front.id, name="บังบ้านข้างเคียง", kind="privacy_mask",
             points=[[0.74, 0.27], [0.92, 0.27], [0.92, 0.6], [0.74, 0.6]], active_modes=["home", "away", "night"], sort=2),
    ])
    if not db.scalars(select(ModeSchedule).limit(1)).first():
        every, weekdays = [0, 1, 2, 3, 4, 5, 6], [0, 1, 2, 3, 4]
        db.add_all([ModeSchedule(mode="night", days=every, start="22:00"), ModeSchedule(mode="home", days=every, start="06:00"),
                    ModeSchedule(mode="away", days=weekdays, start="08:00"), ModeSchedule(mode="home", days=weekdays, start="17:00")])
    db.commit()


HISTORY = [  # (วันก่อนหน้า, ชั่วโมง, ระดับ, behavior, แหล่ง, ผลตรวจ)
    (6, 22, "SUSPICIOUS", "loitering", "cam:front", "true_positive"), (6, 3, "INTRUDER", "fence_cross", "cam:front", "true_positive"),
    (5, 21, "SUSPICIOUS", "front_door_short", "cam:front", "false_positive"), (5, 23, "SUSPICIOUS", "loitering", "cam:front", "true_positive"),
    (4, 2, "SUSPICIOUS", "night_entry", "cam:front", "true_positive"), (4, 21, "SUSPICIOUS", "loitering", "cam:front", None),
    (4, 13, "SUSPICIOUS", "front_door_short", "cam:front", "false_positive"), (4, 22, "INTRUDER", "climbing", "cam:front", "true_positive"),
    (4, 15, "FAIL_SAFE", "camera_offline", "cam:front", None), (3, 23, "SUSPICIOUS", "loitering", "cam:front", "true_positive"),
    (2, 20, "SUSPICIOUS", "face_covered_in_zone", "cam:front", "true_positive"), (2, 22, "INTRUDER", "fence_cross", "cam:front", "true_positive"),
    (2, 1, "SUSPICIOUS", "night_entry", "cam:front", "true_positive"), (2, 14, "SUSPICIOUS", "front_door_short", "cam:front", "false_positive"),
    (2, 3, "INTRUDER", "door_open_motion", "door_back", "true_positive"), (1, 22, "SUSPICIOUS", "loitering", "cam:front", "true_positive"),
    (1, 2, "INTRUDER", "climbing", "cam:front", "true_positive"), (1, 23, "SUSPICIOUS", "face_covered_in_zone", "cam:front", None),
    (1, 21, "INTRUDER", "fence_cross", "cam:front", "true_positive"), (0, 10, "INTRUDER", "door_open_motion", "door_back", "true_positive"),
    (0, 13, "SUSPICIOUS", "front_door_short", "cam:front", "false_positive"), (0, 15, "FAIL_SAFE", "camera_offline", "cam:front", None),
]


def seed_history(db: Session):
    """ข้อมูลตัวอย่าง 7 วัน (is_test) · ผู้ใช้เลือก "เริ่มจาก 0" แล้วจะไม่ใส่ซ้ำแม้รีสตาร์ท"""
    if get_setting(db, "demo_seed") is False or db.scalars(select(Incident).limit(1)).first():
        return
    rnd = random.Random(7)
    today = bkk_day_start()
    for days_ago, hour, lv, beh, src, verdict in HISTORY:
        t = today - timedelta(days=days_ago) + timedelta(hours=hour, minutes=rnd.randint(0, 59), seconds=rnd.randint(0, 59))
        if t > now():  # เวลายังมาไม่ถึง (เช่นเพิ่งเลยเที่ยงคืน) → ย่อลงในช่วงที่ผ่านมาแล้วของวันนี้ ให้ "วันนี้" มีข้อมูลเสมอ
            elapsed = max(60.0, (now() - today).total_seconds() - 60)
            t = today + timedelta(seconds=elapsed * (hour + 1) / 25)
        cam = src.startswith("cam:")
        box = [.40, .30, .53, .86] if cam and lv != "FAIL_SAFE" else None
        inc = Incident(source=src, camera_id=1 if cam else None, mode="night" if hour >= 20 or hour < 6 else "away",
                       max_level=lv, behavior=beh, started_at=t, last_event_at=t + timedelta(seconds=20), ended_at=t + timedelta(minutes=2),
                       status="closed", verdict=verdict, is_test=True)
        db.add(inc)
        db.flush()
        db.add(Event(event_uid=f"seed-{inc.id}", incident_id=inc.id, source=src, camera_id=inc.camera_id, ts=t, mode=inc.mode,
                     level=lv, behavior=beh, bbox=box, confidence=.88 if box else None, t_detect=t,
                     t_notified=t + timedelta(milliseconds=rnd.randint(1800, 3600)), is_test=True))
        db.add(NotificationLog(incident_id=inc.id, channel="line" if lv in ("INTRUDER", "FAIL_SAFE") else "telegram",
                               status="dry_run", recipients=2, latency_ms=rnd.randint(1800, 3600), sent_at=t + timedelta(seconds=3)))
    db.commit()


router = APIRouter(prefix="/api/v1/demo")
_running: dict = {"task": None, "scene": None}


@router.get("/accounts")
def accounts():
    """บัญชีสาธิตให้หน้าเข้าสู่ระบบแสดง (ไม่ต้องล็อกอิน) · แสดงเฉพาะโหมดสาธิตที่ยังใช้รหัสตั้งต้นตาม README
    ถ้าตั้ง DEMO_PASSWORD/DEMO_PIN เอง จะไม่เปิดเผยรหัสบนหน้าเว็บ"""
    if not settings.demo_mode or settings.demo_password != "demo1234" or settings.demo_pin != "246810":
        return {"items": []}
    return {"items": [{"username": "owner", "role": "เจ้าของบ้าน", "password": "demo1234", "pin": "246810"},
                      {"username": "member", "role": "สมาชิก", "password": "demo1234", "pin": "246810"}]}


@router.get("/scenes")
def scenes(user: User = Depends(require_role("owner", "member"))):
    with SessionLocal() as db:
        seed = get_setting(db, "demo_seed") is not False
    return {"enabled": settings.demo_mode, "running": _running["scene"], "seed": seed,
            "scenes": [{"id": k, "name": v[0]} for k, v in SCENES.items()]}


@router.post("/play/{scene}")
async def play(scene: int, user: User = Depends(require_role("owner", "member"))):
    if not settings.demo_mode:
        raise err(403, "DEMO_OFF", "ปิดโหมดสาธิตอยู่")
    if scene not in SCENES:
        raise err(404, "NO_SCENE", "ไม่มีฉากนี้")
    await _stop()
    rt.siren, rt.entry, rt.last_detection, rt.spotlight_until = None, None, None, None
    # ปิดเรื่องค้างก่อน ไม่ให้ฉากใหม่ไปรวมกับเรื่องของฉากก่อนตามกฎ 120 วินาที (เฉพาะโหมดสาธิต)
    with SessionLocal() as db:
        for inc in db.scalars(select(Incident).where(Incident.status != "closed")):
            inc.status, inc.ended_at = "closed", now()
        for name in rt.sensors:
            rt.sensors[name] = {"value": "closed" if name.startswith("door") else "clear", "ts": rt.sensors[name]["ts"]}
        db.commit()

    async def run():
        try:
            await SCENES[scene][1](LocalBus())
        finally:
            _running["scene"] = None
            await hub.broadcast("demo", {"running": None})

    _running["scene"] = scene
    _running["task"] = asyncio.create_task(run())
    await hub.broadcast("demo", {"running": scene})
    return {"ok": True, "scene": scene}


async def _stop():
    t = _running.get("task")
    if t and not t.done():
        t.cancel()
        try:
            await t
        except (asyncio.CancelledError, Exception):
            pass
    rt.force_line_fail = False
    rt.demo_camera_down = False


@router.post("/reset")
async def reset(seed: bool | None = None, user: User = Depends(require_role("owner")), db: Session = Depends(get_db)):
    """ล้างเหตุการณ์ทั้งหมด · seed=true ใส่ข้อมูลตัวอย่าง 7 วัน, false เริ่มจาก 0, ไม่ระบุ = ใช้ค่าที่เลือกไว้ล่าสุด"""
    if not settings.demo_mode:
        raise err(403, "DEMO_OFF", "ปิดโหมดสาธิตอยู่")
    await _stop()
    hb = rt.heartbeats
    fresh = Runtime()
    rt.__dict__.update(fresh.__dict__)
    rt.heartbeats = hb
    for model in (NotificationLog, AlarmLog, Event, Incident):
        db.execute(delete(model))
    db.add(ModeLog(mode="night", source="demo"))
    if seed is not None:
        set_setting(db, "demo_seed", seed)
    db.commit()
    seed_history(db)
    await hub.broadcast("incident", {"reset": True})
    await push_status(db)
    return {"ok": True, "seed": get_setting(db, "demo_seed") is not False}
