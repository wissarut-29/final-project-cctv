"""สถานะที่อยู่ในหน่วยความจำ: heartbeat, เซ็นเซอร์ล่าสุด, ไซเรน, การนับถอยหลัง
(ในระบบจริงสถานะไซเรนจริงมาจาก ESP32 ผ่าน MQTT ack/heartbeat · สเปก §14.1)."""
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Siren:
    incident_id: int
    started_at: datetime
    ends_at: datetime


@dataclass
class Entry:
    incident_id: int
    deadline: datetime
    source: str


@dataclass
class Runtime:
    heartbeats: dict = field(default_factory=dict)   # component -> {"status", "metrics", "ts"}
    sensors: dict = field(default_factory=lambda: {
        "pir_front": {"value": "clear", "ts": None}, "door_front": {"value": "closed", "ts": None},
        "door_back": {"value": "closed", "ts": None}, "pir_back": {"value": "clear", "ts": None},
    })
    siren: Siren | None = None
    spotlight_until: datetime | None = None
    entry: Entry | None = None
    last_detection: dict | None = None               # {"bbox","level","confidence","ts","incident_id"}
    force_line_fail: bool = False                    # ใช้ในฉากสาธิต "LINE ส่งไม่ได้"
    demo_camera_down: bool = False


rt = Runtime()
