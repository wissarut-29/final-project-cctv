"""โหมดสาธิต (DEMO_MODE=1): อุปกรณ์จำลอง, ข้อมูลย้อนหลัง, ปุ่มเล่นฉาก · ปิดได้ตอนติดตั้งจริง"""
import asyncio
import logging
import random
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .auth import err, require_role
from .config import settings
from .db import SessionLocal, get_db
from .models import AlarmLog, Camera, Event, Incident, ModeLog, ModeSchedule, NotificationLog, User, Zone
from .pipeline_in import handle_event, handle_heartbeat, handle_vlm, push_status
from .runtime import Runtime, rt
from .scenarios import SCENES
from .schemas import EventIn, HeartbeatIn, VlmIn
from .security import hash_secret, weak_pin
from .services import current_mode, get_setting, set_setting
from .timeutil import bkk_day_start, now
from .ws import hub

log = logging.getLogger("aiids.demo")


class LocalBus:
    async def event(self, d: dict) -> str:
        with SessionLocal() as db:
            await handle_event(db, EventIn(**d))
        return d["event_uid"]

    async def vlm(self, uid, text, label, ms):
        with SessionLocal() as db:
            await handle_vlm(db, uid, VlmIn(vlm_text=text, vlm_label=label, vlm_latency_ms=ms))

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


def real_vision() -> bool:
    """ต่อโมเดลจริงอยู่ (MQTT + model_bridge) → สถานะกล้อง/pipeline/VLM มาจากโมเดลเท่านั้น ห้ามจำลองทับ"""
    return bool(settings.mqtt_url) and settings.model_bridge


def virtual_beats(cam_keys: list[str]) -> list[tuple[str, dict]]:
    """heartbeat จำลองหนึ่งรอบ · ส่วนที่มีอุปกรณ์จริงต่ออยู่จะไม่จำลอง (ไม่งั้นโมเดลล่มแล้วหน้าเว็บยังขึ้นว่าปกติ)"""
    beats = [("disk", {"used_pct": 41}), ("db", {"ok": True})]
    if not settings.mqtt_url:  # มี MQTT = ESP32 ตัวจริงส่งเอง
        beats.append(("esp32", {"rssi": random.randint(-66, -58), "firmware": "demo-1.0", "ip": "192.168.1.50",
                                "uptime_s": int((now() - _BOOT).total_seconds())}))
    if real_vision():
        return beats
    beats += [("pipeline", {"fps": round(random.uniform(15.6, 16.8), 1), "model": "YOLO11m"}),
              ("vlm", {"latency_ms": random.randint(1300, 1900), "model": "Qwen3-VL-4B"})]
    for key in cam_keys:
        if key == "front" and rt.demo_camera_down:
            continue
        beats.append((f"cam:{key}", {"resolution": "2560x1440" if key == "front" else "1920x1080", "codec": "H.264"}))
    return beats


async def virtual_devices():
    """จำลอง heartbeat ของอุปกรณ์ที่ยังไม่ได้ต่อจริงทุก 5 วินาที."""
    while True:
        try:
            with SessionLocal() as db:
                keys = db.scalars(select(Camera.key).where(Camera.enabled.is_(True))).all()
                for comp, m in virtual_beats(list(keys)):
                    await handle_heartbeat(db, HeartbeatIn(component=comp, status="ok", metrics=m))
        except Exception:  # noqa: BLE001  ฐานข้อมูลสะดุดต้องไม่ทำให้หยุดถาวร
            log.exception("อุปกรณ์จำลองทำงานผิดพลาด จะลองใหม่รอบถัดไป")
        await asyncio.sleep(5)


def demo_secrets() -> tuple[str, str]:
    """รหัสบัญชีสาธิต · ไม่ได้ตั้ง DEMO_PASSWORD/DEMO_PIN = สุ่มใหม่ (repo เป็น public ห้ามมีรหัสตั้งต้นที่ใช้ได้จริง)"""
    pw, pin = settings.demo_password, settings.demo_pin
    if not pw or not pin:
        import secrets
        pw = pw or secrets.token_urlsafe(12)
        while not pin or weak_pin(pin):
            pin = "".join(secrets.choice("0123456789") for _ in range(6))
        out = settings.fw_dir.parent / "demo_accounts.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(f"owner / member\npassword: {pw}\npin: {pin}\n", encoding="utf-8")
        try:
            out.chmod(0o600)
        except OSError:
            pass
        log.warning("สร้างบัญชีสาธิตด้วยรหัสสุ่ม ดูรหัสที่ %s", out)
        settings.demo_password, settings.demo_pin = pw, pin
    return pw, pin


def ensure_users(db: Session):
    if db.scalars(select(User).limit(1)).first():
        return
    pw, pin = demo_secrets()
    db.add_all([
        User(username="owner", display_name="เจ้าของบ้าน", role="owner",
             password_hash=hash_secret(pw), pin_hash=hash_secret(pin)),
        User(username="member", display_name="สมาชิกในบ้าน", role="member",
             password_hash=hash_secret(pw), pin_hash=hash_secret(pin)),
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
             direction="in", active_modes=["home", "away"], sort=0),
        Zone(camera_id=front.id, name="หน้าประตูบ้าน", kind="watch",
             points=[[0.62, 0.62], [1.0, 0.58], [1.0, 1.0], [0.48, 1.0]], dwell_sec=None,
             active_modes=["home", "away"], sort=1),
        Zone(camera_id=front.id, name="บังบ้านข้างเคียง", kind="privacy_mask",
             points=[[0.74, 0.27], [0.92, 0.27], [0.92, 0.6], [0.74, 0.6]], active_modes=["home", "away"], sort=2),
    ])
    if not db.scalars(select(ModeSchedule).limit(1)).first():
        every, weekdays = [0, 1, 2, 3, 4, 5, 6], [0, 1, 2, 3, 4]
        db.add_all([ModeSchedule(mode="away", days=every, start="22:00"), ModeSchedule(mode="home", days=every, start="06:00"),
                    ModeSchedule(mode="away", days=weekdays, start="08:00"), ModeSchedule(mode="home", days=weekdays, start="17:00")])
    db.commit()


HISTORY = [  # (วันก่อนหน้า, ชั่วโมง, ระดับ, behavior, แหล่ง, ผลตรวจ) · พฤติกรรม 4 แบบตามเล่ม + กล้องขัดข้อง
    (6, 22, "SUSPICIOUS", "loitering", "cam:front", "true_positive"), (6, 3, "INTRUDER", "climbing", "cam:front", "true_positive"),
    (5, 11, "SUSPICIOUS", "loitering", "cam:front", None), (5, 23, "SUSPICIOUS", "loitering", "cam:front", "true_positive"),
    (4, 2, "SUSPICIOUS", "face_covered_in_zone", "cam:front", "true_positive"), (4, 21, "SUSPICIOUS", "loitering", "cam:front", None),
    (4, 13, "SUSPICIOUS", "face_covered_in_zone", "cam:front", "false_positive"), (4, 22, "INTRUDER", "climbing", "cam:front", "true_positive"),
    (4, 15, "FAIL_SAFE", "camera_offline", "cam:front", None), (3, 23, "SUSPICIOUS", "loitering", "cam:front", "true_positive"),
    (2, 20, "SUSPICIOUS", "face_covered_in_zone", "cam:front", "true_positive"), (2, 22, "INTRUDER", "fence_cross", "cam:front", "true_positive"),
    (2, 1, "SUSPICIOUS", "vlm_not_intrusion", "cam:front", "false_positive"), (2, 14, "SUSPICIOUS", "loitering", "cam:front", "false_positive"),
    (2, 3, "FAIL_SAFE", "camera_blocked", "cam:front", None), (1, 22, "SUSPICIOUS", "loitering", "cam:front", "true_positive"),
    (1, 2, "INTRUDER", "climbing", "cam:front", "true_positive"), (1, 23, "SUSPICIOUS", "face_covered_in_zone", "cam:front", None),
    (1, 21, "INTRUDER", "fence_cross", "cam:front", "true_positive"), (0, 10, "SUSPICIOUS", "loitering", "cam:front", "true_positive"),
    (0, 13, "SUSPICIOUS", "vlm_not_intrusion", "cam:front", "false_positive"), (0, 15, "FAIL_SAFE", "camera_offline", "cam:front", None),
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
        inc = Incident(source=src, camera_id=1 if cam else None, mode="away",
                       max_level=lv, behavior=beh, started_at=t, last_event_at=t + timedelta(seconds=20), ended_at=t + timedelta(minutes=2),
                       status="closed", verdict=verdict, is_test=True)
        db.add(inc)
        db.flush()
        db.add(Event(event_uid=f"seed-{inc.id}", incident_id=inc.id, source=src, camera_id=inc.camera_id, ts=t, mode=inc.mode,
                     level=lv, behavior=beh, bbox=box, confidence=.88 if box else None, t_detect=t,
                     t_notified=t + timedelta(milliseconds=rnd.randint(1800, 3600)), is_test=True))
        db.add(NotificationLog(incident_id=inc.id, channel="line",
                               status="dry_run", recipients=2, latency_ms=rnd.randint(1800, 3600), sent_at=t + timedelta(seconds=3)))
    db.commit()


router = APIRouter(prefix="/api/v1/demo")
_running: dict = {"task": None, "scene": None}


@router.get("/accounts")
def accounts():
    """บัญชีสาธิตให้หน้าเข้าสู่ระบบแสดง (ไม่ต้องล็อกอิน) · แสดงเฉพาะเมื่อเปิด DEMO_MODE=1 และ DEMO_SHOW_ACCOUNTS=1 เอง
    (เครื่องสาธิตในห้องสอบ) · เครื่องที่เปิดออกอินเทอร์เน็ตห้ามเปิด"""
    pw, pin = settings.demo_password, settings.demo_pin
    if not settings.demo_mode or not settings.demo_show_accounts or not pw or not pin:
        return {"items": []}
    return {"items": [{"username": "owner", "role": "เจ้าของบ้าน", "password": pw, "pin": pin},
                      {"username": "member", "role": "สมาชิก", "password": pw, "pin": pin}]}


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
    rt.siren, rt.pending, rt.last_detection, rt.spotlight_until, rt.camera_siren = None, None, None, None, False
    rt.siren_sound, rt.siren_current, rt.siren_duty = None, None, 100
    # ปิดเรื่องค้างก่อน ไม่ให้ฉากใหม่ไปรวมกับเรื่องของฉากก่อนตามกฎ 120 วินาที (เฉพาะโหมดสาธิต)
    with SessionLocal() as db:
        for inc in db.scalars(select(Incident).where(Incident.status != "closed")):
            inc.status, inc.ended_at = "closed", now()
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
    db.add(ModeLog(mode="away", source="demo"))
    if seed is not None:
        set_setting(db, "demo_seed", seed)
    db.commit()
    seed_history(db)
    await hub.broadcast("incident", {"reset": True})
    await push_status(db)
    return {"ok": True, "seed": get_setting(db, "demo_seed") is not False}
