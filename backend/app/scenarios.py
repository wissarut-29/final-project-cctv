"""ฉากสาธิตตามตารางที่ 3.21 · ส่งข้อมูลแบบเดียวกับ pipeline/ESP32 จริง
ใช้ได้ 2 ทาง: ปุ่มในหน้าเว็บ (LocalBus ในโปรเซสเดียวกัน) และ simulator/simulate.py (ผ่าน HTTP /internal/*)
"""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone


def _now():
    return datetime.now(timezone.utc)


def ev(level, behavior, source="cam:front", camera_id=1, **kw) -> dict:
    t = _now()
    d = {"event_uid": uuid.uuid4().hex, "source": source, "camera_id": camera_id if source.startswith("cam:") else None,
         "ts": t.isoformat(), "level": level, "behavior": behavior, "t_detect": t.isoformat(),
         "t_decided": (t + timedelta(milliseconds=170)).isoformat(), "is_test": True}
    d.update(kw)
    return d


async def s1_intruder(bus):
    """ผู้บุกรุกข้ามรั้วตอนกลางคืน (PIR ยืนยัน → ไซเรน)."""
    await bus.set_mode("night")
    await bus.event(ev("SUSPICIOUS", "night_entry", bbox=[.30, .30, .42, .86], confidence=.86, track_id=23,
                       policy_rule="person in zone=gate_front && mode=night\n→ SUSPICIOUS"))
    await asyncio.sleep(3)
    await bus.sensor("pir_front", "motion")
    uid = await bus.event(ev("INTRUDER", "fence_cross", bbox=[.40, .30, .53, .86], confidence=.91, track_id=23,
                             sensor_ctx={"pir_front": "motion", "door_front": "closed"}, actions=["siren_on", "spotlight_on"],
                             policy_rule="fence_cross(direction=in) && mode=night\n&& pir_front=motion  → INTRUDER"))
    await asyncio.sleep(2)
    await bus.vlm(uid, "ชายสวมเสื้อแขนยาวสีเข้ม ปีนข้ามรั้วด้านซ้ายของประตู มือข้างหนึ่งจับขอบรั้ว ไม่พบพัสดุหรือเครื่องแบบบริษัทขนส่ง",
                  "climbing", 1600)
    await asyncio.sleep(6)
    await bus.sensor("pir_front", "clear")


async def s2_back_door(bus, delay=15):
    """ประตูหลังเปิดขณะไม่อยู่บ้าน + Entry Delay · ปลดโหมดทัน = ปกติ, ไม่ทัน = ผู้บุกรุก."""
    await bus.set_mode("away")
    await bus.sensor("door_back", "open")
    deadline = _now() + timedelta(seconds=delay)
    await bus.event(ev("SUSPICIOUS", "entry_pending", source="door_back", entry_deadline=deadline.isoformat(),
                       sensor_ctx={"door_back": "open"},
                       policy_rule=f"door_back=open && mode=away\n→ นับถอยหลัง {delay} วินาที (entry_delay) ก่อน INTRUDER"))
    await asyncio.sleep(2)
    await bus.sensor("pir_back", "motion")
    while _now() < deadline:
        if await bus.mode() == "home":
            await bus.event(ev("NORMAL", "resident_disarmed", source="door_back",
                               policy_rule="ปลดโหมดก่อนหมดเวลานับถอยหลัง → NORMAL"))
            break
        await asyncio.sleep(0.5)
    else:
        await bus.event(ev("INTRUDER", "door_open_motion", source="door_back", actions=["siren_on"],
                           sensor_ctx={"door_back": "open", "pir_back": "motion"},
                           policy_rule="door_back=open && pir_back=motion && mode=away\n&& entry_delay หมดเวลา  → INTRUDER"))
    await asyncio.sleep(4)
    await bus.sensor("door_back", "closed")
    await bus.sensor("pir_back", "clear")


async def s3_delivery(bus):
    """คนส่งพัสดุหน้าประตู: น่าสงสัยระดับเบา ไม่เปิดไซเรน."""
    await bus.set_mode("away")
    uid = await bus.event(ev("SUSPICIOUS", "front_door_short", bbox=[.62, .40, .71, .92], confidence=.90, track_id=31,
                             actions=["spotlight_on"],
                             policy_rule="zone=front_door && dwell<30s && mode=away\n→ SUSPICIOUS (ระดับเบา ไม่เปิดไซเรน)"))
    await asyncio.sleep(2.5)
    await bus.vlm(uid, "บุคคลถือกล่องพัสดุ สวมเสื้อโปโลสีเดียวกับบริษัทขนส่ง วางกล่องที่หน้าประตูแล้วถ่ายรูป", "delivery", 1400)
    await asyncio.sleep(4.5)
    await bus.event(ev("NORMAL", "person_left"))


async def s4_camera_down(bus, down_for=11):
    """กล้องขาดการเชื่อมต่อ → เฝ้าบางส่วน → กลับมาเอง."""
    await bus.set_mode("night")
    await bus.camera_down(True)
    await bus.event(ev("FAIL_SAFE", "camera_offline", policy_rule="camera.last_frame > 30s\n→ FAIL_SAFE (camera_offline)"))
    await asyncio.sleep(down_for)
    await bus.camera_down(False)
    await bus.event(ev("NORMAL", "camera_online"))


async def s5_line_fail(bus):
    """เหมือนฉาก 1 แต่ LINE ส่งไม่สำเร็จ → ระบบส่งทาง Telegram แทน."""
    bus.line_fail(True)
    try:
        await s1_intruder(bus)
    finally:
        bus.line_fail(False)


SCENES = {
    1: ("ผู้บุกรุกข้ามรั้วตอนกลางคืน", s1_intruder),
    2: ("ประตูหลังเปิดขณะไม่อยู่บ้าน", s2_back_door),
    3: ("คนส่งพัสดุที่หน้าประตู", s3_delivery),
    4: ("กล้องขาดการเชื่อมต่อ", s4_camera_down),
    5: ("LINE ส่งไม่ได้ → Telegram", s5_line_fail),
}
