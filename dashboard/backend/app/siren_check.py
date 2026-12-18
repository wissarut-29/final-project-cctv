"""ตรวจว่าไซเรนตู้ดังจริง: ไมโครโฟนของกล้อง (10 ธ.ค. 69) + วัดกระแสด้วย INA219 ในตู้ (11 ธ.ค. 69)

ปัญหา: ack จาก ESP32 บอกแค่ว่าบอร์ดสั่งรีเลย์แล้ว ถ้าไซเรนเสีย สายขาด ฟิวส์ขาด หรือรีเลย์ไหม้ ระบบไม่รู้
เล่มบทที่ 1 ข้อ 1.3.1 (4)(3): ไซเรนในตัวกล้องใช้ "ในกรณีที่ช่องทางแจ้งเตือนหลักไม่สามารถใช้งานได้"

วิธี: ตู้ ack เปิดไซเรนแล้ว → ฟังเสียงจาก RTSP ของกล้อง SIREN_CHECK_SEC วินาที → วัดความดังเฉลี่ย (dBFS)
- ดังถึง SIREN_AUDIO_MIN_DB → ไซเรนดังจริง (บันทึก siren_sound_ok)
- เงียบกว่านั้น → ไซเรนตู้ใช้งานไม่ได้ → เปิดไซเรนกล้องสำรอง + แจ้ง LINE (siren_no_sound)
- ไม่มีเสียงจากกล้อง / กล้องหลุด → ตัดสินไม่ได้ ไม่ทำอะไรเพิ่ม (siren_sound_na) · กล้องหลุดมีแจ้งเตือนของมันเองอยู่แล้ว

ใช้ CAMERA_RTSP_URL เดียวกับตัวอัดคลิป · ไม่ตั้ง = ไม่ตรวจ
เกณฑ์ -25 dBFS เป็นค่าตั้งต้นที่ยังไม่ได้วัดกับกล้องจริง ต้องปรับหลังติดตั้ง (ดูค่าที่วัดได้ใน log / หน้าสุขภาพ)
"""
import asyncio
import logging
import re

from .config import settings
from .db import SessionLocal
from .models import AlarmLog
from .runtime import rt
from .timeutil import iso, now

log = logging.getLogger("siren_check")
SETTLE_S = 0.3      # รอให้ไซเรนดังเต็มที่หลัง ack


def enabled() -> bool:
    return bool(settings.camera_rtsp_url) and settings.siren_audio_check


def _cmd(url: str, secs: float) -> list[str]:
    from .clip import ffmpeg
    src = ["-rtsp_transport", "tcp", "-i", url] if url.startswith("rtsp") else ["-i", url]
    return [ffmpeg(), "-hide_banner", "-nostdin", *src, "-vn", "-t", f"{secs:.1f}", "-af", "volumedetect", "-f", "null", "-"]


async def measure(url: str, secs: float) -> tuple[float | None, float | None]:
    """คืน (ความดังเฉลี่ย, ความดังสูงสุด) หน่วย dBFS · None = ไม่มีเสียง/เปิดไม่ได้"""
    try:
        proc = await asyncio.create_subprocess_exec(*_cmd(url, secs), stdout=asyncio.subprocess.DEVNULL,
                                                    stderr=asyncio.subprocess.PIPE)
        _, err = await asyncio.wait_for(proc.communicate(), secs + 10)
    except (asyncio.TimeoutError, OSError) as e:
        log.warning("ฟังเสียงจากกล้องไม่ได้: %s", e)
        return None, None
    text = err.decode(errors="replace")
    mean = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", text)
    peak = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", text)
    if not mean:
        return None, None
    f = lambda m: -120.0 if m.group(1) == "-inf" else float(m.group(1))   # noqa: E731
    return f(mean), f(peak) if peak else None


def judge(mean: float | None) -> str:
    if mean is None:
        return "unknown"
    return "ok" if mean >= settings.siren_audio_min_db else "quiet"


async def _record(siren, action: str, fail_text: str | None = None):
    """บันทึกผลตรวจ · fail_text = ไซเรนตู้ใช้ไม่ได้ → เปิดไซเรนกล้องสำรอง + LINE (ครั้งเดียวต่อรอบไซเรน)"""
    inc = siren.incident_id if siren else None
    switched = False
    with SessionLocal() as db:
        db.add(AlarmLog(incident_id=inc, action=action, source="system"))
        if fail_text and siren is not None and not rt.camera_siren:
            rt.camera_siren = switched = True          # camera.py เปิดไซเรนกล้องจนไซเรนรอบนี้จบ
            db.add(AlarmLog(incident_id=inc, action="camera_siren_on", source="system"))
        db.commit()
    if switched:
        from .notify import notify_system
        await notify_system(fail_text)


async def verify(siren) -> str | None:
    """เรียกหลังตู้ ack เปิดไซเรน · siren = rt.siren ตอนสั่ง (ไซเรนรอบใหม่/ดับไปแล้ว = ไม่ตัดสิน)"""
    if not enabled():
        return None
    await asyncio.sleep(SETTLE_S)
    mean, peak = await measure(settings.camera_rtsp_url, settings.siren_check_sec)
    if rt.siren is not siren:                 # ไซเรนดับก่อนฟังจบ (เช่นผู้ใช้กดยกเลิก) → ผลไม่น่าเชื่อ
        return None
    result = judge(mean)
    if result == "quiet" and rt.siren_duty < 100:
        result = "unknown"                    # ตั้งเสียงเบาไว้ เกณฑ์ไมค์ใช้ไม่ได้ ให้ INA219 ตัดสินแทน
    rt.siren_sound = {"result": result, "mean_db": mean, "max_db": peak, "min_db": settings.siren_audio_min_db,
                      "at": iso(now())}
    action = {"ok": "siren_sound_ok", "quiet": "siren_no_sound", "unknown": "siren_sound_na"}[result]
    log.info("ตรวจเสียงไซเรน: %s (เฉลี่ย %s dB สูงสุด %s dB เกณฑ์ %s dB)", result, mean, peak, settings.siren_audio_min_db)
    await _record(siren, action, None if result != "quiet" else
                  f"⚠️ ไซเรนตู้ควบคุมไม่มีเสียง (ไมค์กล้องวัดได้ {mean:.0f} dB) ระบบเปิดไซเรนกล้องแทนแล้ว\n"
                  "ตรวจไซเรน สายไซเรน ฟิวส์ และรีเลย์ในตู้")
    return result


def judge_current(ma: float, duty: float = 100) -> str:
    if ma < settings.siren_min_ma * min(100, max(1, duty)) / 100:   # หรี่เสียง = กระแสเฉลี่ยลดตาม PWM
        return "none"
    return "over" if ma > settings.siren_max_ma else "ok"


async def on_current(d: dict) -> str | None:
    """event `siren_current` จากตู้ (fw ≥ 1.5.0 · INA219 วัด ~0.8 วิหลังเปิดไซเรน)
    ไม่มีกระแส = สายขาด/ฟิวส์ขาด/ไซเรนเสีย/รีเลย์หรือ MOSFET ไม่ต่อ · กระแสเกิน = สายช็อต → ไซเรนกล้องสำรอง + LINE"""
    siren = rt.siren
    if siren is None or not d.get("siren"):
        return None                           # ไซเรนดับไปแล้ว ผลไม่เกี่ยวกับรอบนี้
    if not d.get("ina"):
        rt.siren_current = {"result": "unknown", "at": iso(now())}
        await _record(siren, "siren_current_na")
        return "unknown"
    ma = float(d.get("ma") or 0)
    result = judge_current(ma, float(d.get("duty") or 100))
    rt.siren_current = {"result": result, "ma": ma, "bus_v": d.get("bus_v"), "duty": d.get("duty"),
                        "min_ma": settings.siren_min_ma, "at": iso(now())}
    log.info("กระแสไซเรน: %s %.1f mA (duty %s%% · %s Hz · %s V)", result, ma, d.get("duty"), d.get("pwm_hz"), d.get("bus_v"))
    text = {"none": f"⚠️ ไซเรนตู้ควบคุมไม่มีกระแสไหล ({ma:.0f} mA) ไซเรนไม่ดัง ระบบเปิดไซเรนกล้องแทนแล้ว\n"
                    "ตรวจสายไซเรน ฟิวส์ 2A รีเลย์ และ MOSFET ในตู้",
            "over": f"⚠️ กระแสไซเรนตู้สูงผิดปกติ ({ma:.0f} mA) อาจมีสายช็อต ระบบเปิดไซเรนกล้องแทนแล้ว\n"
                    "ปิดเบรกเกอร์แล้วตรวจสายไซเรน"}.get(result)
    await _record(siren, {"ok": "siren_current_ok", "none": "siren_no_current", "over": "siren_overcurrent"}[result], text)
    return result
