"""Enum ที่ pipeline / backend / frontend ต้องตรงกัน · ปรับตามเล่มบทที่ 1 ฉบับล่าสุด (15 พ.ย. 2569)
กล้องเป็นแหล่งข้อมูลเดียว (ไม่มีเซ็นเซอร์) · 2 โหมด · แจ้งเตือนผ่าน LINE อย่างเดียว
"""

LEVELS = ("NORMAL", "SUSPICIOUS", "INTRUDER", "FAIL_SAFE")
LEVEL_RANK = {"NORMAL": 0, "SUSPICIOUS": 1, "INTRUDER": 2}
MODES = ("home", "away")
ARMED_MODES = ("away",)
ROLES = ("owner", "member", "viewer")

# วัตถุที่ YOLO ตรวจจับ 5 ประเภท (เล่ม 1.3.2 ข้อ 3) · ส่งให้ pipeline ผ่าน /internal/config
OBJECT_CLASSES = {
    "person": "บุคคลทั่วไป",
    "helmet": "หมวกนิรภัย",
    "face_covered": "ใบหน้าที่มีสิ่งปิดบัง",
    "delivery_item": "กล่องพัสดุและถุงบรรจุอาหาร",
    "motorcycle": "รถจักรยานยนต์",
}

BEHAVIORS = {
    # ปกติ: บันทึกอย่างเดียว
    "delivery", "person_passing", "person_left", "camera_online",
    # น่าสงสัย
    "loitering", "face_covered_in_zone", "vlm_not_intrusion", "unclear",
    # ผู้บุกรุก
    "fence_cross", "climbing",
    # ระบบขัดข้อง
    "camera_offline", "camera_blocked", "pipeline_down", "vlm_down", "device_offline", "disk_low",
}
ACTIONS = {"siren_on", "spotlight_on"}  # รับไว้เพื่อเข้ากันได้กับ pipeline เดิม · Backend เป็นผู้ตัดสินการตอบสนองเอง (policy.py)

# ผล VLM ที่ถือว่า "ยืนยันการบุกรุก" · ป้ายอื่นที่ไม่ว่าง = VLM ตอบว่าไม่ใช่การบุกรุก
VLM_INTRUSION_LABELS = {"climbing", "fence_cross", "intrusion"}

LEVEL_TH = {"NORMAL": "ปกติ", "SUSPICIOUS": "น่าสงสัย", "INTRUDER": "ผู้บุกรุก", "FAIL_SAFE": "ระบบขัดข้อง"}
BEHAVIOR_TH = {
    "delivery": "พนักงานส่งพัสดุหรือส่งอาหาร",
    "person_passing": "บุคคลเดินผ่าน",
    "loitering": "บุคคลเดินวนเวียนหน้าบ้าน",
    "face_covered_in_zone": "บุคคลสวมหมวกนิรภัยหรือปิดบังใบหน้า",
    "unclear": "ไม่สามารถระบุพฤติกรรมได้ชัดเจน",
    "vlm_not_intrusion": "ข้ามแนวรั้ว แต่ VLM วิเคราะห์ว่าไม่ใช่การบุกรุก",
    "fence_cross": "บุคคลเดินข้ามแนวรั้วเข้ามาในบ้าน",
    "climbing": "บุคคลปีนรั้ว",
    "camera_offline": "กล้องขาดการเชื่อมต่อ",
    "camera_blocked": "มีสิ่งบดบังหน้ากล้อง",
    "pipeline_down": "ตัวตรวจจับหยุดทำงาน",
    "vlm_down": "แบบจำลองภาษาภาพไม่ตอบ",
    "device_offline": "ตู้ควบคุมขาดการติดต่อ",
    "disk_low": "พื้นที่ดิสก์ใกล้เต็ม",
}
SOURCE_TH = {"cam:front": "กล้องหน้าบ้าน", "system": "ระบบ"}
