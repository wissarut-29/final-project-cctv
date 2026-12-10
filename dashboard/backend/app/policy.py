"""การตอบสนองตามระดับ × โหมด (เล่มบทที่ 1 ข้อ 1.3.2 ข้อ 5–6)

| ระดับ       | ไม่อยู่บ้าน (away)                         | อยู่บ้าน (home)            |
|------------|--------------------------------------------|----------------------------|
| ปกติ        | บันทึกอย่างเดียว                              | บันทึกอย่างเดียว              |
| น่าสงสัย    | LINE + เปิด LED กล้อง                        | บันทึกอย่างเดียว              |
| ผู้บุกรุก    | LED ทันที + รอ VLM + LINE + ไซเรนหลังหน่วง 30 วิ | รอ VLM + LINE อย่างเดียว (ไม่เปิด LED/ไซเรน) |
| ระบบขัดข้อง | LINE                                       | LINE                       |

โหมดอยู่บ้าน + ผู้บุกรุก: ข้อ 1.3.2 (5)(3) เขียน "แจ้งเตือนผู้ใช้งานเพียงอย่างเดียว" จึงไม่เปิด LED
ข้อ (6) "เปิด LED ทันที ... และเปิดไซเรนหลังหน่วง 30 วิ" อธิบายลำดับเวลาของกรณีไม่อยู่บ้าน (ผู้ใช้สั่ง 10 ธ.ค. 69 ยึดบทที่ 1)
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Response:
    notify: bool = False      # ส่ง LINE
    led: bool = False         # เปิดไฟ LED ในตัวกล้อง
    wait_vlm: bool = False    # รอผล VLM ก่อนส่ง LINE (ไม่เกิน vlm_timeout_sec)
    siren: bool = False       # เริ่มนับถอยหลังไซเรน (siren_delay_sec) ยกเลิกได้


def respond(level: str, mode: str) -> Response:
    away = mode == "away"
    if level == "SUSPICIOUS":
        return Response(notify=away, led=away)
    if level == "INTRUDER":
        return Response(notify=True, led=away, wait_vlm=True, siren=away)
    if level == "FAIL_SAFE":
        return Response(notify=True)
    return Response()
