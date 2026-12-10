"""ตัวแปลงข้อความจากโมเดล (src/live.py) ทาง MQTT → Backend (ฟังก์ชันเดียวกับ /internal/*)

live.py ส่ง (prefix ตั้งด้วย MODEL_MQTT_PREFIX ค่าเริ่ม cctv):
    cctv/<cam>/event     JSON เหตุการณ์ state = start / update / clear (event_id เดิมตลอดเหตุการณ์)
    cctv/<cam>/status    online / offline / camera_lost / camera_blocked / vlm_error (retained, offline = LWT)
Backend ส่งกลับ:
    cctv/mode            home / away (retained) ตอนต่อ broker และทุกครั้งที่โหมดเปลี่ยน

หลักการ: โมเดลบอกว่า "เห็นอะไร" · Backend ตัดสินว่า "ทำอะไร" (ไซเรน/LINE/LED ตาม policy.py)

- event_uid ต้องไม่ซ้ำต่อข้อความ (ingest ทิ้ง uid ที่เคยเห็น) จึงใช้ event_id + hash ของข้อความ
  ข้อความเดิมที่ broker ส่งซ้ำ (QoS 1 / retained) ได้ uid เดิม → ไม่ถูกบันทึกซ้ำ
- ผล VLM แปลงเป็นป้ายของ Backend ก่อน (fence_climbing → climbing) ไม่งั้น _apply_vlm จะถือว่า
  "VLM บอกว่าไม่ใช่การบุกรุก" แล้วยกเลิกไซเรนของผู้บุกรุกจริง
- live.py ส่ง status เฉพาะตอนเปลี่ยน แต่หน้าเว็บถือว่าเงียบเกิน stale_vision_sec = ล่ม
  ตัวแปลงจึงส่ง heartbeat ของสถานะล่าสุดซ้ำทุก HEARTBEAT_EVERY_S จนกว่าจะได้ offline (LWT)
- ภาพ snapshot (JPEG ล้วน ไม่มี event_id) ผูกกับเหตุการณ์ล่าสุดของกล้องนั้น → media.py (แนบ LINE + หน้าเหตุการณ์)

เปิดใช้เมื่อตั้ง MQTT_URL และ MODEL_BRIDGE=1 (ค่าเริ่ม) · ชื่อกล้องของโมเดล → key ของกล้องใน Backend
ตั้งด้วย MODEL_CAM_MAP เช่น "tapo1:front" (ไม่ตั้ง = ใช้ชื่อเดียวกัน)
"""
import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from pydantic import ValidationError

from .schemas import EventIn, HeartbeatIn, VlmIn

log = logging.getLogger("model_bridge")

HEARTBEAT_EVERY_S = 10
# ระบบขัดข้องที่ยังไม่หาย: ส่งเหตุการณ์ซ้ำก่อน auto_close (เงียบเกิน INCIDENT_GAP_SEC = 120 วินาที) ปิดเรื่องทิ้ง
# ไม่งั้นกล้องถูกบังนานกว่า 2 นาทีหน้าเว็บจะกลับไปขึ้น "พร้อม" · เหตุซ้ำผูกเข้าเรื่องเดิม ไม่ส่ง LINE ซ้ำ
FAIL_REPEAT_S = 60
KEY_RE = re.compile(r"^[a-z0-9_]+$")

# พฤติกรรมของโมเดล (src/vlm_client.py BEHAVIORS) → behavior ของ Backend (enums.BEHAVIORS)
BEHAVIOR_MAP = {
    "delivery": "delivery",
    "passing": "person_passing",
    "loitering": "loitering",
    "face_covered": "face_covered_in_zone",
    "fence_climbing": "climbing",
    "unclear": "unclear",
    "unknown": "unclear",     # live.py ใช้ตอนยังไม่มีรายละเอียดของคนที่ทำให้เกิดระดับ
}
LEVEL_MAP = {"normal": "NORMAL", "suspicious": "SUSPICIOUS", "intruder": "INTRUDER"}

# สถานะของ live.py → (ส่วนประกอบ: สถานะ heartbeat) และเหตุการณ์ระบบขัดข้องที่ต้องบันทึก/แจ้ง LINE
CAM_HB = {"online": "ok", "vlm_error": "ok", "camera_blocked": "degraded", "camera_lost": "down", "offline": "down"}
FAIL_EVENT = {"camera_lost": "camera_offline", "camera_blocked": "camera_blocked", "offline": "pipeline_down"}


def parse_cam_map(s: str | None) -> dict[str, str]:
    """"tapo1:front, tapo2:side" → {"tapo1": "front", "tapo2": "side"}"""
    out = {}
    for part in (s or "").split(","):
        if not part.strip():
            continue
        src, _, dst = part.partition(":")
        src, dst = src.strip().lower(), dst.strip().lower()
        if not src or not KEY_RE.match(dst):
            raise ValueError(f"MODEL_CAM_MAP ผิดรูปแบบ: '{part.strip()}' (ต้องเป็น ชื่อกล้องของโมเดล:key ใน Backend)")
        out[src] = dst
    return out


def cam_key(cam: str, cam_map: dict[str, str]) -> str | None:
    """ชื่อกล้องใน topic → key ของ Backend · ใช้ไม่ได้ (เช่นมีตัวพิมพ์พิเศษ) คืน None"""
    key = cam_map.get(cam.lower(), cam.lower())
    return key if KEY_RE.match(key) else None


def _uid(prefix: str, raw: bytes, extra: str = "") -> str:
    h = hashlib.sha1(raw + extra.encode()).hexdigest()[:12]
    return f"{prefix[:50]}-{h}"


def _clamp01(x) -> float | None:
    try:
        return min(1.0, max(0.0, float(x)))
    except (TypeError, ValueError):
        return None


def translate_event(d: dict, raw: bytes, key: str, camera_id: int | None) -> tuple[EventIn, VlmIn | None]:
    """ข้อความ cctv/<cam>/event → (EventIn, ผล VLM ที่ต้องส่งต่อ หรือ None) · ข้อมูลผิดรูปแบบ → ValueError/ValidationError"""
    state = d.get("state")
    if state not in ("start", "update", "clear"):
        raise ValueError(f"state ไม่รู้จัก: {state!r}")
    uid = _uid(str(d.get("event_id") or f"cam-{key}"), raw)
    base = {"event_uid": uid, "source": f"cam:{key}", "camera_id": camera_id,
            "ts": d.get("ts") or datetime.now(timezone.utc).isoformat()}
    if state == "clear":     # จบเหตุการณ์ · ล้างกรอบล่าสุดบนหน้าเว็บ (incident ปิดเองเมื่อเงียบครบ incident_gap_sec)
        return EventIn(**base, level="NORMAL", behavior="person_left", track_id=d.get("track_id")), None

    level = LEVEL_MAP.get(str(d.get("level", "")).lower())
    if level is None:
        raise ValueError(f"level ไม่รู้จัก: {d.get('level')!r}")
    beh_model = str(d.get("behavior", "unclear")).lower()
    behavior = BEHAVIOR_MAP.get(beh_model, "unclear")
    reason = str(d.get("reason") or "")[:2000]
    vlm = None
    if d.get("decided_by") == "VLM" and behavior != "unclear":
        vlm = VlmIn(vlm_text=reason or d.get("behavior_th") or behavior, vlm_label=behavior)
    p = EventIn(**base, level=level, behavior=behavior, track_id=d.get("track_id"),
                confidence=_clamp01(d.get("confidence")),
                policy_rule=f"model:{d.get('decided_by', '-')} {state}"[:500],
                vlm_text=vlm.vlm_text if vlm else None, vlm_label=vlm.vlm_label if vlm else None)
    return p, vlm


@dataclass
class CamState:
    state: str | None = None       # สถานะล่าสุดจาก live.py (None = ยังไม่เคยได้)
    since: float = 0.0
    hb_at: float = 0.0             # ส่ง heartbeat ล่าสุดเมื่อไร
    fail_at: float = 0.0           # ส่งเหตุการณ์ระบบขัดข้องล่าสุดเมื่อไร
    camera_id: int | None = None


@dataclass
class StatusTracker:
    """ตรรกะล้วนของ cctv/<cam>/status (ทดสอบได้ ไม่แตะเครือข่าย/ฐานข้อมูล)"""
    cams: dict = field(default_factory=dict)    # key -> CamState

    def on_status(self, key: str, d: dict, raw: bytes, clock: float, camera_id: int | None = None) -> tuple[list[EventIn], list[HeartbeatIn]]:
        state = str(d.get("state", "")).strip()
        if state not in CAM_HB:
            raise ValueError(f"status ไม่รู้จัก: {state!r}")
        cs = self.cams.setdefault(key, CamState())
        prev, cs.state, cs.since, cs.hb_at = cs.state, state, clock, clock
        if camera_id is not None:
            cs.camera_id = camera_id
        ts = d.get("ts")
        # offline (LWT) ไม่มีเวลา ข้อความเหมือนเดิมทุกครั้ง → ผูก uid กับเวลาที่ได้รับ ไม่งั้นครั้งที่สองถูกทิ้ง
        extra = "" if ts else f"{clock:.3f}"
        ts = ts or datetime.now(timezone.utc).isoformat()
        events = []
        if state in FAIL_EVENT and prev != state:
            events.append(EventIn(event_uid=_uid(f"st-{key}", raw, extra), source=f"cam:{key}", camera_id=camera_id, ts=ts,
                                  level="FAIL_SAFE", behavior=FAIL_EVENT[state], policy_rule=f"model status {state}"))
            cs.fail_at = clock
        elif state in ("online", "vlm_error") and prev not in ("online", "vlm_error"):
            # กลับมาปกติหลังขัดข้อง (หรือเพิ่งเริ่ม) → ปิดเรื่องระบบขัดข้องของกล้องนี้
            events.append(EventIn(event_uid=_uid(f"st-{key}", raw, extra), source=f"cam:{key}", camera_id=camera_id, ts=ts,
                                  level="NORMAL", behavior="camera_online", policy_rule=f"model status {state}"))
        return events, self.heartbeats(key)

    def heartbeats(self, key: str) -> list[HeartbeatIn]:
        cs = self.cams.get(key)
        if cs is None or cs.state is None:
            return []
        metrics = {"model_state": cs.state}
        hbs = [HeartbeatIn(component=f"cam:{key}", status=CAM_HB[cs.state], metrics=metrics)]
        if cs.state == "offline":
            hbs.append(HeartbeatIn(component="pipeline", status="down", metrics=metrics))
        else:
            hbs.append(HeartbeatIn(component="pipeline", status="ok", metrics=metrics))
            hbs.append(HeartbeatIn(component="vlm", status="down" if cs.state == "vlm_error" else "ok", metrics=metrics))
        return hbs

    def fail_due(self, clock: float, every: float = FAIL_REPEAT_S) -> list[EventIn]:
        """เหตุการณ์ระบบขัดข้องที่ต้องส่งซ้ำ (สถานะขัดข้องยังค้างอยู่ รวม offline)"""
        out = []
        for key, cs in self.cams.items():
            if cs.state in FAIL_EVENT and clock - cs.fail_at >= every:
                cs.fail_at = clock
                out.append(EventIn(event_uid=_uid(f"st-{key}", b"repeat", f"{cs.state}{clock:.3f}"), source=f"cam:{key}",
                                   camera_id=cs.camera_id, ts=datetime.now(timezone.utc).isoformat(), level="FAIL_SAFE",
                                   behavior=FAIL_EVENT[cs.state], policy_rule=f"model status {cs.state} (ยังไม่หาย)"))
        return out

    def due(self, clock: float, every: float = HEARTBEAT_EVERY_S) -> list[HeartbeatIn]:
        """heartbeat ที่ถึงเวลาส่งซ้ำ (ไม่ส่งซ้ำเมื่อ offline: ปล่อยให้เงียบแล้วหน้าเว็บขึ้นว่าล่มเอง)"""
        out = []
        for key, cs in self.cams.items():
            if cs.state and cs.state != "offline" and clock - cs.hb_at >= every:
                cs.hb_at = clock
                out += self.heartbeats(key)
        return out


async def process(db, topic: str, raw: bytes, prefix: str, cam_map: dict, tracker: StatusTracker, clock: float):
    """จัดการข้อความหนึ่งข้อความ (แยกออกมาให้ทดสอบกับฐานข้อมูลจริงได้)"""
    from sqlalchemy import select

    from .models import Camera
    from .pipeline_in import handle_event, handle_heartbeat, handle_vlm

    parts = topic.split("/")
    if len(parts) != len(prefix.split("/")) + 2:
        return
    cam, kind = parts[-2], parts[-1]
    if kind not in ("event", "status", "snapshot"):
        return
    key = cam_key(cam, cam_map)
    if key is None:
        log.warning("ชื่อกล้อง '%s' ใช้เป็น key ไม่ได้ ตั้ง MODEL_CAM_MAP", cam)
        return
    if kind == "snapshot":                  # JPEG ล้วน ไม่ใช่ JSON
        from .media import save_snapshot
        m = save_snapshot(db, db.scalar(select(Camera.id).where(Camera.key == key)), raw)
        if m is None:
            log.warning("ภาพจาก %s ไม่ได้เก็บ (ไม่ใช่ JPEG หรือไม่มีเหตุการณ์ล่าสุดของกล้องนี้)", cam)
        return
    d = json.loads(raw)
    if not isinstance(d, dict):
        raise ValueError("ข้อความไม่ใช่ JSON object")
    camera_id = db.scalar(select(Camera.id).where(Camera.key == key))
    if kind == "event":
        p, vlm = translate_event(d, raw, key, camera_id)
        r = await handle_event(db, p)
        if vlm is not None and not r.get("duplicate"):
            # start ที่ VLM ตัดสินแล้ว handle_event ใช้ผลเองตอนเริ่มรอ · update ระดับเดิมต้องส่งผลแยก
            await handle_vlm(db, p.event_uid, vlm)
    elif kind == "status":
        events, hbs = tracker.on_status(key, d, raw, clock, camera_id)
        for p in events:
            await handle_event(db, p)
        for hb in hbs:
            await handle_heartbeat(db, hb)


async def _step(cl, t_mode: str, connected: dict, sent_mode, mode_at: float, t: float):
    """ส่งโหมดบ้านให้ live.py ตอนเพิ่งต่อ broker และเมื่อโหมดเปลี่ยน (เช็กทุก 1 วินาที) คืน (โหมดที่ส่งแล้ว, เวลาเช็ก)"""
    from .db import SessionLocal
    from .services import current_mode
    if not connected["fresh"] and t - mode_at < 1:
        return sent_mode, mode_at
    with SessionLocal() as db:
        mode = current_mode(db).mode
        db.commit()
    if connected["fresh"] or mode != sent_mode:
        connected["fresh"] = False
        cl.publish(t_mode, mode, qos=1, retain=True)
        sent_mode = mode
    return sent_mode, t


async def run():
    """งานเบื้องหลังของ Backend (เริ่มใน main.lifespan เมื่อมี MQTT_URL และ MODEL_BRIDGE=1)"""
    from .config import settings
    from .db import SessionLocal
    from .esp32_link import _client
    from .pipeline_in import handle_event, handle_heartbeat

    prefix = settings.model_mqtt_prefix
    cam_map = parse_cam_map(settings.model_cam_map)
    t_mode = f"{prefix}/mode"
    loop = asyncio.get_running_loop()
    inbox: asyncio.Queue = asyncio.Queue()
    connected = {"fresh": False}
    cl, host, port = _client(settings.mqtt_url, name="bridge")

    def on_connect(client, userdata, flags, rc, props=None):
        if rc == 0:
            client.subscribe([(f"{prefix}/+/event", 1), (f"{prefix}/+/status", 1), (f"{prefix}/+/snapshot", 1)])
            connected["fresh"] = True     # ส่งโหมดใหม่ทุกครั้งที่ต่อได้
            log.info("ตัวแปลงโมเดล: MQTT เชื่อมต่อ %s:%s แล้ว (topic %s/+/...)", host, port, prefix)
        else:
            log.error("ตัวแปลงโมเดล: MQTT เชื่อมต่อไม่ได้ rc=%s", rc)

    cl.on_connect = on_connect
    cl.on_message = lambda client, userdata, msg: loop.call_soon_threadsafe(inbox.put_nowait, (msg.topic, msg.payload))
    cl.connect_async(host, port, keepalive=15)
    cl.loop_start()

    tracker = StatusTracker()
    sent_mode, mode_at = None, -1.0
    try:
        while True:
            t = time.monotonic()
            try:
                sent_mode, mode_at = await _step(cl, t_mode, connected, sent_mode, mode_at, t)
                while not inbox.empty():
                    topic, raw = inbox.get_nowait()
                    try:
                        with SessionLocal() as db:
                            await process(db, topic, raw, prefix, cam_map, tracker, t)
                    except (ValueError, ValidationError) as e:   # ข้อความผิดรูปแบบต้องไม่ทำให้ตัวแปลงหยุด
                        log.warning("ข้อความจากโมเดลใช้ไม่ได้ %s: %s", topic, str(e)[:300])
                hbs, fails = (tracker.due(t), tracker.fail_due(t)) if cl.is_connected() else ([], [])
                if hbs or fails:
                    with SessionLocal() as db:
                        for p in fails:
                            await handle_event(db, p)
                        for hb in hbs:
                            await handle_heartbeat(db, hb)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001  ข้อผิดพลาดใดก็ตามต้องไม่ทำให้ตัวแปลงหยุดถาวร (ไม่มีใครเริ่มใหม่ให้)
                log.exception("ตัวแปลงโมเดลทำงานผิดพลาด จะลองใหม่รอบถัดไป")
            await asyncio.sleep(0.1)
    finally:
        cl.loop_stop()
        cl.disconnect()
