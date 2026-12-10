"""สั่งกล้อง Tapo ผ่านเครือข่ายด้วย pytapo (10 ธ.ค. 2569)

1. ไฟ LED ในตัวกล้อง: เปิดเมื่อ rt.spotlight_until ยังไม่หมดเวลา (policy เปิดตอนเกิดเหตุ, ปุ่มทดสอบในแดชบอร์ด)
2. ไซเรนกล้องสำรอง: เปิดเมื่อไซเรนควรดัง (rt.siren) แต่ตู้ ESP32 ไม่ตอบหลังส่งซ้ำครบ (rt.camera_siren)
   ไซเรนตู้ = หลัก · ไซเรนกล้อง = สำรอง (ข้อตกลง 21 ต.ค.)

ทำแบบเดียวกับ esp32_link: Backend ถือสถานะที่ต้องการ งานนี้ทำให้กล้องตรงตาม ทุก 1 วินาที · สั่งไม่สำเร็จ → ลองใหม่ทุก 10 วินาที
ไม่ตั้ง TAPO_HOST = จำลอง (บันทึก log เท่านั้น)

ยังไม่ได้ทดสอบกับกล้องจริง (10 ธ.ค.): ไม่รู้ว่า C320WS รับ force_wtl_state ไหม และสั่ง manual alarm ได้ไหมตอนปิดการแจ้งเตือนในตัวกล้อง
→ ไฟลองแบบ force white lamp ก่อน ไม่ได้ค่อยใช้ manual alarm แบบไฟอย่างเดียว · ตั้งค่า alarm แล้วคืนค่าเดิมเสมอ
"""
import asyncio
import logging
import time

from .config import settings
from .runtime import rt
from .timeutil import now

log = logging.getLogger("camera")
RETRY_S = 10


class TapoCtl:
    """เรียก pytapo (แบบ sync) · ใช้ใน thread เท่านั้น"""

    def __init__(self, factory=None):
        self.factory = factory or self._connect
        self.cam = None
        self.light_mode = None        # "whitelamp" / "alarm" (หาเองครั้งแรก)
        self.saved_alarm = None       # ค่า alarm เดิมของกล้อง คืนให้ตอนปิด
        self.alarm_on = False

    @staticmethod
    def _connect():
        from pytapo import Tapo
        return Tapo(settings.tapo_host, settings.tapo_user, settings.tapo_password,
                    cloudPassword=settings.tapo_password, printWarnInformation=False)

    def _c(self):
        if self.cam is None:
            self.cam = self.factory()
        return self.cam

    def _alarm(self, sound: bool, light: bool):
        c = self._c()
        if self.saved_alarm is None:
            self.saved_alarm = c.getAlarm()
        c.setAlarm(True, soundEnabled=sound, lightEnabled=light)
        c.startManualAlarm()
        self.alarm_on = True

    def _alarm_stop(self):
        c = self._c()
        c.stopManualAlarm()
        self.alarm_on = False
        if self.saved_alarm is not None:   # คืนค่าเดิม ไม่ให้กล้องดังเองทุกครั้งที่เห็นการเคลื่อนไหว
            a = self.saved_alarm
            modes = a.get("alarm_mode") or ["sound", "light"]
            c.setAlarm(a.get("enabled") == "on", soundEnabled="sound" in modes or "siren" in modes, lightEnabled="light" in modes)
            self.saved_alarm = None

    def apply(self, light: bool, siren: bool):
        """ตั้งกล้องให้ตรงสถานะ · โยน exception ถ้าสั่งไม่ได้ (ผู้เรียกลองใหม่)"""
        try:
            if siren:                                    # ไซเรนสำรอง: เสียง + ไฟ
                self._alarm(sound=True, light=True)
                return
            if self.alarm_on and (not light or self.light_mode != "alarm"):
                self._alarm_stop()
            if light:
                if self.light_mode in (None, "whitelamp"):
                    try:
                        self._c().setForceWhitelampState(True)
                        self.light_mode = "whitelamp"
                        return
                    except Exception as e:
                        if self.light_mode == "whitelamp":
                            raise
                        log.warning("กล้องไม่รับ force white lamp (%s) → ใช้ manual alarm แบบไฟอย่างเดียว", e)
                        self.light_mode = "alarm"
                self._alarm(sound=False, light=True)
            elif self.light_mode == "whitelamp":
                self._c().setForceWhitelampState(False)
        except Exception:
            self.cam = None                              # session หมดอายุ/กล้องรีบูต → ต่อใหม่รอบหน้า
            raise


def wanted() -> tuple[bool, bool]:
    """(ไฟ LED, ไซเรนกล้อง) ที่ควรเป็นตอนนี้"""
    light = bool(rt.spotlight_until and rt.spotlight_until > now())
    if rt.siren is None:
        rt.camera_siren = False
    return light, bool(rt.siren is not None and rt.camera_siren)


async def run(ctl: TapoCtl | None = None):
    """งานเบื้องหลัง (เริ่มใน main.lifespan เสมอ · ไม่มี TAPO_HOST = จำลอง)"""
    ctl = ctl or TapoCtl()
    have = (False, False)
    fail_at = 0.0
    while True:
        want = wanted()
        if want != have and (not fail_at or time.time() - fail_at >= RETRY_S):
            if not settings.tapo_host:
                log.info("กล้อง (จำลอง ไม่ได้ตั้ง TAPO_HOST): ไฟ=%s ไซเรนสำรอง=%s", *want)
                have = want
            else:
                try:
                    await asyncio.to_thread(ctl.apply, *want)
                    log.info("กล้อง: ไฟ=%s ไซเรนสำรอง=%s", *want)
                    have, fail_at = want, 0.0
                    rt.heartbeats["tapo"] = {"status": "ok", "metrics": {"light": want[0], "siren": want[1]}, "ts": now()}
                except Exception as e:
                    fail_at = time.time()
                    log.error("สั่งกล้องไม่สำเร็จ (ไฟ=%s ไซเรน=%s): %s · ลองใหม่ใน %d วิ", *want, e, RETRY_S)
                    rt.heartbeats["tapo"] = {"status": "down", "metrics": {"error": str(e)[:200]}, "ts": now()}
        await asyncio.sleep(1)
