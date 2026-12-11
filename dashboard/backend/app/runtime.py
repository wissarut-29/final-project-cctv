"""สถานะที่อยู่ในหน่วยความจำ: heartbeat, ไซเรน, ไฟ LED กล้อง, การรอ VLM + นับถอยหลังไซเรน
(ในระบบจริงสถานะไซเรนจริงมาจาก ESP32 ผ่าน MQTT ack/heartbeat · สเปก §14.1)."""
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Siren:
    incident_id: int | None
    started_at: datetime
    ends_at: datetime


@dataclass
class Pending:
    """เหตุผู้บุกรุกที่กำลังรอ VLM และ/หรือรอครบเวลาหน่วงไซเรน (เล่ม 1.3.2 ข้อ 6 + ผู้ใช้ยืนยัน 15 พ.ย.)"""
    incident_id: int
    event_id: int
    vlm_deadline: datetime
    siren_deadline: datetime | None      # None = ไม่เปิดไซเรน (โหมดอยู่บ้าน) หรือยกเลิกแล้ว
    vlm_state: str = "waiting"           # waiting / confirmed / rejected / timeout
    notified: bool = False


@dataclass
class Runtime:
    heartbeats: dict = field(default_factory=dict)   # component -> {"status", "metrics", "ts"}
    siren: Siren | None = None
    spotlight_until: datetime | None = None          # ไฟ LED ในตัวกล้อง (ชื่อเดิม spotlight คงไว้เพื่อไม่ให้ API เปลี่ยน)
    camera_siren: bool = False                       # ตู้ ESP32 ไม่ตอบ/ไซเรนตู้ไม่มีเสียง → ใช้ไซเรนกล้องสำรองจนไซเรนรอบนี้จบ (camera.py)
    siren_sound: dict | None = None                  # ผลฟังเสียงไซเรนครั้งล่าสุดจากไมค์กล้อง (siren_check.py)
    siren_current: dict | None = None                # ผลวัดกระแสไซเรนครั้งล่าสุดจาก INA219 ในตู้ (siren_check.py)
    siren_duty: int = 100                            # PWM ที่สั่งไซเรนรอบล่าสุด (100 = ดังเต็ม)
    pending: Pending | None = None
    last_detection: dict | None = None               # {"bbox","level","confidence","ts","incident_id"}
    force_line_fail: bool = False                    # ใช้ในฉากสาธิต "LINE ส่งไม่ได้"
    demo_camera_down: bool = False


rt = Runtime()
