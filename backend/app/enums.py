"""Enum ที่ pipeline / backend / frontend ต้องตรงกัน (สเปก §2.2) · ข้อความไทยใช้เฉพาะข้อความแจ้งเตือนมือถือ."""

LEVELS = ("NORMAL", "SUSPICIOUS", "INTRUDER", "FAIL_SAFE")
LEVEL_RANK = {"NORMAL": 0, "SUSPICIOUS": 1, "INTRUDER": 2}
MODES = ("home", "away", "night")
ARMED_MODES = ("away", "night")
ROLES = ("owner", "member", "viewer")

BEHAVIORS = {
    # ปกติ
    "person_passing", "pet", "vehicle_passing", "resident_disarmed", "camera_online", "person_left",
    # น่าสงสัย
    "loitering", "face_covered_in_zone", "night_entry", "peeking_window", "front_door_short", "entry_pending",
    # ผู้บุกรุก
    "fence_cross", "climbing", "door_open_with_person", "forced_entry", "door_open_motion",
    # ระบบขัดข้อง
    "camera_offline", "pipeline_down", "vlm_down", "device_offline", "disk_low", "sensor_wire_cut",
}
ACTIONS = {"siren_on", "spotlight_on"}

LEVEL_TH = {"NORMAL": "ปกติ", "SUSPICIOUS": "น่าสงสัย", "INTRUDER": "ผู้บุกรุก", "FAIL_SAFE": "ระบบขัดข้อง"}
BEHAVIOR_TH = {
    "night_entry": "บุคคลเข้าพื้นที่ช่วงกลางคืน",
    "loitering": "ยืนวนเวียนหน้าบ้าน",
    "face_covered_in_zone": "ปิดบังใบหน้าในพื้นที่เฝ้าระวัง",
    "peeking_window": "ส่องหน้าต่าง",
    "front_door_short": "บุคคลหน้าประตูช่วงสั้น",
    "entry_pending": "ประตูเปิดระหว่างนับถอยหลัง",
    "fence_cross": "ข้ามรั้วเสมือนหน้าบ้าน",
    "climbing": "ปีนรั้ว",
    "door_open_with_person": "ประตูเปิดพร้อมพบบุคคล",
    "forced_entry": "งัดประตูหรือหน้าต่าง",
    "door_open_motion": "ประตูเปิด + PIR ตรวจพบ",
    "camera_offline": "กล้องขาดการเชื่อมต่อ",
    "pipeline_down": "ตัวตรวจจับหยุดทำงาน",
    "vlm_down": "แบบจำลองภาษาภาพไม่ตอบ",
    "device_offline": "ตู้ควบคุมขาดการติดต่อ",
    "disk_low": "พื้นที่ดิสก์ใกล้เต็ม",
    "sensor_wire_cut": "สายเซ็นเซอร์ขาด",
}
SOURCE_TH = {"cam:front": "กล้องหน้าบ้าน", "door_back": "ประตูหลัง", "door_front": "ประตูหน้า", "system": "ระบบ"}

# ระดับที่ส่ง LINE (ประหยัดโควตา 300/เดือน) · ระดับอื่นที่ต้องแจ้งไป Telegram
LINE_LEVELS = ("INTRUDER", "FAIL_SAFE")
NOTIFY_LEVELS = ("SUSPICIOUS", "INTRUDER", "FAIL_SAFE")
