"""ฉากสาธิตตามพฤติกรรม 4 แบบในเล่มบทที่ 1 + กรณีกล้องขัดข้อง · ส่งข้อมูลแบบเดียวกับ pipeline จริง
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


async def s1_climb(bus):
    """ปีนรั้วขณะไม่อยู่บ้าน: LED ทันที → VLM ยืนยัน → LINE → ไซเรนหลังหน่วง 30 วินาที (ยกเลิกได้)."""
    await bus.set_mode("away")
    uid = await bus.event(ev("INTRUDER", "climbing", bbox=[.40, .30, .53, .86], confidence=.91, track_id=23,
                             policy_rule="person crosses fence_line(direction=in) && pose=climbing\n→ INTRUDER"))
    await asyncio.sleep(2)
    await bus.vlm(uid, "ชายสวมเสื้อแขนยาวสีเข้ม ปีนข้ามรั้วด้านซ้ายของประตู มือข้างหนึ่งจับขอบรั้ว ไม่พบพัสดุหรือสิ่งของที่นำมาส่ง",
                  "climbing", 1600)


async def s2_vlm_reject(bus):
    """ข้ามแนวรั้วแต่ VLM วิเคราะห์ว่าไม่ใช่การบุกรุก → ยกเลิกไซเรน ลดเป็นน่าสงสัย."""
    await bus.set_mode("away")
    uid = await bus.event(ev("INTRUDER", "fence_cross", bbox=[.44, .34, .55, .88], confidence=.74, track_id=27,
                             policy_rule="person crosses fence_line(direction=in)\n→ INTRUDER (รอ VLM ยืนยัน)"))
    await asyncio.sleep(2.5)
    await bus.vlm(uid, "บุคคลยืนพิงรั้วเพื่อรับของจากในบ้าน ไม่ได้ปีนหรือข้ามเข้ามา", "leaning_on_fence", 1500)


async def s3_delivery(bus):
    """พนักงานส่งพัสดุ/อาหาร: ปกติ บันทึกอย่างเดียว ไม่แจ้งเตือน."""
    await bus.set_mode("away")
    await bus.event(ev("NORMAL", "delivery", bbox=[.62, .40, .71, .92], confidence=.90, track_id=31,
                       policy_rule="person + delivery_item && dwell<60s\n→ NORMAL (บันทึกอย่างเดียว)"))
    await asyncio.sleep(5)
    await bus.event(ev("NORMAL", "person_left"))


async def s4_loitering(bus):
    """เดินวนเวียนหน้าบ้านเกิน 60 วินาทีขณะไม่อยู่บ้าน: น่าสงสัย → LINE + LED กล้อง."""
    await bus.set_mode("away")
    await bus.event(ev("NORMAL", "person_passing", bbox=[.20, .36, .29, .88], confidence=.88, track_id=41))
    await asyncio.sleep(2)
    await bus.event(ev("SUSPICIOUS", "loitering", bbox=[.30, .36, .39, .88], confidence=.88, track_id=41,
                       policy_rule="same track in zone=gate_front > dwell_sec(60)\n→ SUSPICIOUS"))
    await asyncio.sleep(5)
    await bus.event(ev("NORMAL", "person_left"))


async def s5_face_covered(bus):
    """สวมหมวกนิรภัย/ปิดหน้า ไม่มีสิ่งของที่นำมาส่ง ขณะไม่อยู่บ้าน: น่าสงสัย → LINE + LED กล้อง."""
    await bus.set_mode("away")
    await bus.event(ev("SUSPICIOUS", "face_covered_in_zone", bbox=[.36, .30, .47, .86], confidence=.83, track_id=52,
                       policy_rule="person + (helmet | face_covered) in zone && !delivery_item\n→ SUSPICIOUS"))
    await asyncio.sleep(5)
    await bus.event(ev("NORMAL", "person_left"))


async def s6_camera_blocked(bus, blocked_for=10):
    """มีสิ่งบดบังหน้ากล้อง → แจ้ง LINE → นำสิ่งบดบังออกแล้วปิดเรื่องเอง."""
    await bus.set_mode("away")
    await bus.event(ev("FAIL_SAFE", "camera_blocked", policy_rule="ภาพมืด/ความแปรปรวนต่ำผิดปกติ > 10s\n→ FAIL_SAFE (camera_blocked)"))
    await asyncio.sleep(blocked_for)
    await bus.event(ev("NORMAL", "camera_online"))


async def s7_camera_down(bus, down_for=11):
    """กล้องขาดการเชื่อมต่อ → ไม่ได้เฝ้า + แจ้ง LINE → กลับมาเอง."""
    await bus.set_mode("away")
    await bus.camera_down(True)
    await bus.event(ev("FAIL_SAFE", "camera_offline", policy_rule="camera.last_frame > 30s\n→ FAIL_SAFE (camera_offline)"))
    await asyncio.sleep(down_for)
    await bus.camera_down(False)
    await bus.event(ev("NORMAL", "camera_online"))


SCENES = {
    1: ("ปีนรั้วขณะไม่อยู่บ้าน (ไซเรนหลัง 30 วิ)", s1_climb),
    2: ("ข้ามรั้วแต่ VLM บอกว่าไม่ใช่การบุกรุก", s2_vlm_reject),
    3: ("พนักงานส่งพัสดุหรืออาหาร", s3_delivery),
    4: ("เดินวนเวียนหน้าบ้าน", s4_loitering),
    5: ("สวมหมวกนิรภัยหรือปิดหน้า", s5_face_covered),
    6: ("มีสิ่งบดบังหน้ากล้อง", s6_camera_blocked),
    7: ("กล้องขาดการเชื่อมต่อ", s7_camera_down),
}
