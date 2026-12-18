"""ตัวเชื่อม MQTT กับตู้ควบคุม ESP32 (สเปก §14.1 · เฟิร์มแวร์ firmware/esp32/aiids_box)

Backend ถือสถานะที่ต้องการ (rt.siren) · ตัวเชื่อมนี้ทำให้ ESP32 ตรงกับ rt.siren:
- สถานะเปลี่ยน → ส่งคำสั่งใหม่ (cmd_id ใหม่) · ไม่ได้ ack ใน ESP32_ACK_TIMEOUT_SEC → ส่ง cmd_id เดิมซ้ำ (ESP32 ไม่ทำซ้ำ)
- ส่งครบ ESP32_MAX_RETRY แล้วยังเงียบ → บันทึก siren_noack + เปิดไซเรนกล้องสำรอง (camera.py) จนไซเรนรอบนี้จบ
- heartbeat บอกสถานะจริงไม่ตรง (ESP32 รีบูต, Backend เพิ่งบูต) → ส่งใหม่
- ส่ง aiids/backend/alive ทุก 5 วินาที (ESP32 ส่ง LINE เองถ้าเงียบเกิน 2 นาที)
- วัดเวลาตั้งแต่ Backend ตัดสินเปิดไซเรนถึงได้ ack (เกณฑ์เล่ม ≤ 2 วินาที) เก็บใน metrics `siren_cmd_ms`
ปิดอยู่ถ้าไม่ตั้ง MQTT_URL (โหมดสาธิตใช้ ESP32 จำลองใน demo.py)
"""
import asyncio
import json
import logging
import math
import time
import uuid
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from . import firmware, siren_check
from .config import settings
from .runtime import rt
from .timeutil import now

log = logging.getLogger("esp32")

T_CMD_SIREN = "aiids/cmd/siren"
T_ALIVE = "aiids/backend/alive"
T_HB = "aiids/esp32/heartbeat"
T_STATUS = "aiids/esp32/status"
T_ACK = "aiids/esp32/ack"
T_EVENT = "aiids/esp32/event"
CMD_TTL_S = 30
MISMATCH_GRACE_S = 6


def volume_duty(level: int) -> int:
    """ระดับเสียง 1–10 → PWM % (10 = 100 ดังเต็ม · 1 = SIREN_VOL_MIN_DUTY) · ไม่มีระดับ 0
    หูได้ยินเป็นสัดส่วน ไม่ใช่เส้นตรง → แต่ละระดับคูณเท่ากัน (18 ธ.ค. · แบบเส้นตรงฟังแทบไม่ต่างกัน)"""
    level = min(10, max(1, int(level)))
    lo = min(100, max(1, settings.siren_vol_min_duty))
    return round(lo * (100 / lo) ** ((level - 1) / 9))


_volume = 10   # ระดับเสียงล่าสุดที่อ่านได้


def saved_volume() -> int:
    """ฐานข้อมูลล่ม = ใช้ค่าล่าสุดที่รู้ (ยังไม่เคยอ่าน = ดังเต็ม) · ห้ามทำให้คำสั่งเปิดไซเรนส่งไม่ออก"""
    global _volume
    from .db import SessionLocal
    from .services import get_setting
    try:
        with SessionLocal() as db:
            _volume = int((get_setting(db, "esp32") or {}).get("siren_volume", 10))
    except Exception as e:  # noqa: BLE001
        log.error("อ่านระดับเสียงไซเรนไม่ได้ ใช้ระดับ %d: %s", _volume, type(e).__name__)
    return _volume


@dataclass
class Cmd:
    cmd_id: str
    action: str          # on / off
    issued_at: float     # epoch วินาที (ESP32 ทิ้งคำสั่ง on ที่เก่ากว่า ttl)
    max_s: int
    sent_at: float
    attempts: int = 1
    done_at: float | None = None   # ได้ ack หรือเลิกส่งแล้ว
    acked: bool = False


class SirenSync:
    """ตรรกะล้วน ไม่แตะเครือข่าย (ทดสอบได้) · publish(topic, payload_str, qos) ถูกฉีดเข้ามา"""

    def __init__(self, publish, clock=time.time, ack_timeout=2.0, max_retry=3, volume=lambda: 10):
        self.publish, self.clock, self.volume = publish, clock, volume
        self.ack_timeout, self.max_retry = ack_timeout, max_retry
        self.cmd: Cmd | None = None
        self.reported: bool | None = None     # สถานะไซเรนจริงล่าสุดจาก ESP32
        self.reported_at = 0.0
        self.last_cmd_ms: int | None = None   # Backend ตัดสิน → ESP32 ตอบรับ
        self.failures = 0

    def _want(self):
        """(ต้องการเปิดไหม, วินาทีที่เหลือ) จาก rt.siren"""
        if rt.siren is None:
            return False, 0
        left = (rt.siren.ends_at - now()).total_seconds()
        return True, max(1, math.ceil(left))

    def _send(self, c: Cmd):
        d = {"cmd_id": c.cmd_id, "action": c.action, "issued_at": c.issued_at, "ttl_s": CMD_TTL_S, "max_s": c.max_s,
             "source": "backend"}
        if c.action == "on":
            d["volume"] = level = self.volume()
            d["duty"] = rt.siren_duty = volume_duty(level)
            d["pwm_hz"] = settings.siren_pwm_hz
        self.publish(T_CMD_SIREN, json.dumps(d), 1)

    def tick(self) -> str | None:
        """เรียกถี่ ๆ (ทุก ~0.1 วินาที) · คืน 'noack' ครั้งเดียวเมื่อส่งครบแล้ว ESP32 ไม่ตอบ"""
        t = self.clock()
        want, left = self._want()
        action = "on" if want else "off"
        c = self.cmd
        if c and c.done_at is None:                      # มีคำสั่งรอ ack
            if c.action == action and t - c.sent_at < self.ack_timeout:
                return None
            if c.action == action:
                if c.attempts < self.max_retry:
                    c.attempts += 1
                    c.sent_at = t
                    self._send(c)
                    log.warning("esp32 ไม่ ack %s ส่งซ้ำครั้งที่ %d", c.cmd_id, c.attempts)
                    return None
                c.done_at = t
                self.failures += 1
                log.error("esp32 ไม่ตอบคำสั่ง %s %s หลังส่ง %d ครั้ง", c.action, c.cmd_id, c.attempts)
                return "noack"
            # สถานะที่ต้องการเปลี่ยนระหว่างรอ → ส่งคำสั่งใหม่ทันที
        if c is None or c.done_at is not None:
            if c is None:
                need = want or self.reported is True
            else:
                fresh = self.reported is not None and self.reported_at > c.done_at
                need = c.action != action or (fresh and self.reported != want and t - c.done_at >= MISMATCH_GRACE_S)
            if not need:
                return None
        self.cmd = Cmd(cmd_id=uuid.uuid4().hex[:12], action=action, issued_at=round(time.time(), 3),
                       max_s=left if want else 0, sent_at=t)
        self._send(self.cmd)
        log.info("esp32 สั่งไซเรน %s (%s)", action, self.cmd.cmd_id)
        return None

    def on_ack(self, d: dict):
        c = self.cmd
        if "siren" in d:
            self.reported, self.reported_at = bool(d["siren"]), self.clock()
        if not c or d.get("cmd_id") != c.cmd_id or c.done_at is not None:
            return
        c.done_at, c.acked = self.clock(), bool(d.get("ok"))
        if c.action == "on" and rt.siren is not None:
            self.last_cmd_ms = int((now() - rt.siren.started_at).total_seconds() * 1000)
        log.info("esp32 ack %s ok=%s reason=%s · ตัดสิน→ack %s ms", c.cmd_id, d.get("ok"), d.get("reason"),
                 self.last_cmd_ms if c.action == "on" else "-")
        return c.action == "on" and c.acked

    def on_heartbeat(self, d: dict):
        if "siren" in d:
            self.reported, self.reported_at = bool(d["siren"]), self.clock()


def _client(url: str, name: str = "backend"):
    """name แยก client_id ของแต่ละงาน (ESP32 = backend, ตัวแปลงโมเดล = bridge) ไม่ให้ broker เตะกันเอง"""
    import paho.mqtt.client as mqtt
    u = urlparse(url)
    cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"aiids-{name}-{uuid.uuid4().hex[:6]}")
    if u.username:
        cl.username_pw_set(unquote(u.username), unquote(u.password or ""))
    if u.scheme == "mqtts":
        cl.tls_set()
    cl.reconnect_delay_set(1, 10)
    return cl, u.hostname or "localhost", u.port or (8883 if u.scheme == "mqtts" else 1883)


async def run():
    """งานเบื้องหลังของ Backend (เริ่มใน main.lifespan เมื่อมี MQTT_URL)"""
    from .db import SessionLocal
    from .models import AlarmLog
    from .pipeline_in import handle_heartbeat, push_status
    from .schemas import HeartbeatIn
    from .services import audit, siren_off

    loop = asyncio.get_running_loop()
    inbox: asyncio.Queue = asyncio.Queue()
    cl, host, port = _client(settings.mqtt_url)

    def on_connect(client, userdata, flags, rc, props=None):
        if rc == 0:
            client.subscribe([(T_HB, 0), (T_STATUS, 1), (T_ACK, 1), (T_EVENT, 1), (firmware.T_OTA, 1)])
            firmware.publish = lambda topic, payload, qos: client.publish(topic, payload, qos=qos)
            log.info("MQTT เชื่อมต่อ %s:%s แล้ว", host, port)
        else:
            log.error("MQTT เชื่อมต่อไม่ได้ rc=%s", rc)

    cl.on_connect = on_connect
    cl.on_message = lambda client, userdata, msg: loop.call_soon_threadsafe(inbox.put_nowait, (msg.topic, msg.payload))
    cl.connect_async(host, port, keepalive=15)
    cl.loop_start()

    checks: set[asyncio.Task] = set()   # งานฟังเสียงไซเรนที่กำลังทำ (กัน GC เก็บทิ้งกลางทาง)
    sync = SirenSync(lambda topic, payload, qos: cl.publish(topic, payload, qos=qos), volume=saved_volume,
                     ack_timeout=settings.esp32_ack_timeout_sec, max_retry=settings.esp32_max_retry)
    last_alive = 0.0
    try:
        while True:
            if time.time() - last_alive >= 5:
                last_alive = time.time()
                cl.publish(T_ALIVE, json.dumps({"ts": round(last_alive, 3)}), qos=0)
            try:
                while not inbox.empty():
                    topic, raw = inbox.get_nowait()
                    if topic == T_STATUS:
                        if raw == b"offline":
                            with SessionLocal() as db:
                                await handle_heartbeat(db, HeartbeatIn(component="esp32", status="down", metrics={"lwt": True}))
                        continue
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        log.warning("ข้อความจาก ESP32 อ่านไม่ได้ %s", topic)
                        continue
                    if topic == T_ACK:
                        if sync.on_ack(d) and rt.siren is not None and siren_check.enabled():
                            checks.add(asyncio.create_task(siren_check.verify(rt.siren)))   # ไซเรนตู้ดังจริงไหม (ไมค์กล้อง)
                            checks = {t for t in checks if not t.done()}
                    elif topic == T_HB:
                        sync.on_heartbeat(d)
                        d.update(siren_cmd_ms=sync.last_cmd_ms, siren_noack=sync.failures, firmware=d.get("fw"), siren_sound=rt.siren_sound,
                                 siren_current=rt.siren_current)
                        with SessionLocal() as db:
                            await handle_heartbeat(db, HeartbeatIn(component="esp32", status="ok", metrics=d))
                    elif topic == firmware.T_OTA:
                        firmware.on_report(d)
                    elif topic == T_EVENT and d.get("type") == "siren_current":
                        await siren_check.on_current(d)       # INA219: มีกระแสไหลผ่านไซเรนจริงไหม
                    elif topic == T_EVENT and d.get("type") == "local_silence":
                        with SessionLocal() as db:   # กดปุ่มในตู้ (แบบ B) → ปิดไซเรนรอบนี้ ไม่เปลี่ยนโหมด
                            siren_off(db, source="local")
                            audit(db, None, "device.local_silence")
                            db.commit()
                            await push_status(db)
                if sync.tick() == "noack":
                    with SessionLocal() as db:
                        inc = rt.siren.incident_id if rt.siren else None
                        db.add(AlarmLog(incident_id=inc, action="siren_noack", source="system"))
                        if rt.siren is not None and not rt.camera_siren:   # ตู้เงียบตอนไซเรนควรดัง → ไซเรนกล้องสำรอง
                            rt.camera_siren = True
                            db.add(AlarmLog(incident_id=inc, action="camera_siren_on", source="system"))
                            log.warning("ตู้ไม่ตอบ → เปิดไซเรนกล้องสำรอง")
                        db.commit()
            except Exception:  # noqa: BLE001  ฐานข้อมูลสะดุดต้องไม่ทำให้ตู้ขาดการติดต่อถาวร
                log.exception("ตัวเชื่อมตู้ทำงานผิดพลาด จะลองใหม่รอบถัดไป")
            await asyncio.sleep(0.1)
    finally:
        firmware.publish = None
        cl.loop_stop()
        cl.disconnect()
