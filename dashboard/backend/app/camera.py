"""สั่งกล้อง Tapo ผ่านเครือข่ายด้วย pytapo (10 ธ.ค. 2569)

1. ไฟ LED ในตัวกล้อง: เปิดเมื่อ rt.spotlight_until ยังไม่หมดเวลา (policy เปิดตอนเกิดเหตุ, ปุ่มทดสอบในแดชบอร์ด)
2. ไซเรนกล้องสำรอง: เปิดเมื่อไซเรนควรดัง (rt.siren) แต่ตู้ ESP32 ไม่ตอบหลังส่งซ้ำครบ (rt.camera_siren)
   ไซเรนตู้ = หลัก · ไซเรนกล้อง = สำรอง (ข้อตกลง 21 ต.ค.)

ทำแบบเดียวกับ esp32_link: Backend ถือสถานะที่ต้องการ งานนี้ทำให้กล้องตรงตาม ทุก 1 วินาที · สั่งไม่สำเร็จ → ลองใหม่ทุก 10 วินาที
ไม่ตั้ง TAPO_HOST = จำลอง (บันทึก log เท่านั้น)

ทดสอบกล้องจริง C320WS fw 1.6.6 (11 ธ.ค.): ต้องใช้ user admin + รหัสบัญชี TP-Link (บัญชีกล้อง third-party ตั้งค่าไม่ได้)
- ไฟ: force_wtl_state ไม่รองรับ (สั่งแล้วไม่ error แต่ไฟไม่ติด) · ใช้ reverseWhitelampStatus ได้ ติด 30 วิแล้วดับเอง
  → อ่าน getWhitelampStatus แล้วสลับเมื่อไม่ตรง และสั่งซ้ำทุก REFRESH_S ระหว่างที่ต้องการไฟ
- ไซเรน: setAlarm (method "set" แบบเก่า) ได้ METHOD_DO_NOT_EXIST → ข้ามไปสั่ง manual alarm ตามค่าที่ตั้งในกล้อง (ยังไม่ได้ทดสอบเสียงจริง)
"""
import asyncio
import logging
import time

from .config import settings
from .runtime import rt
from .timeutil import now

log = logging.getLogger("camera")
RETRY_S = 10
REFRESH_S = 3                  # ไฟกล้องดับเองหลัง 30 วิ → เช็ค+สั่งซ้ำทุก 3 วิ (มืดไม่เกิน ~3 วิ ทุก 30 วิ)


class TapoCtl:
    """เรียก pytapo (แบบ sync) · ใช้ใน thread เท่านั้น"""

    def __init__(self, factory=None):
        self.factory = factory or self._connect
        self.cam = None
        self.saved_alarm = None       # ค่า alarm เดิมของกล้อง คืนให้ตอนปิด (เฉพาะเมื่อ setAlarm สำเร็จ)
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

    def _lamp(self, on: bool):
        c = self._c()
        if bool(c.getWhitelampStatus().get("status")) != on:
            c.reverseWhitelampStatus()

    def _alarm(self, sound: bool, light: bool):
        c = self._c()
        if not self.alarm_on:
            saved = c.getAlarm()
            try:
                c.setAlarm(True, soundEnabled=sound, lightEnabled=light)
                self.saved_alarm = saved
            except Exception as e:       # C320WS fw 1.6.6 ไม่มี method set แบบเก่า → ใช้ค่าที่ตั้งในกล้อง
                log.warning("กล้องไม่รับ setAlarm (%s) → สั่ง manual alarm ตามค่าในกล้อง", e)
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
        """ตั้งกล้องให้ตรงสถานะ · เรียกซ้ำได้ · โยน exception ถ้าสั่งไม่ได้ (ผู้เรียกลองใหม่)"""
        try:
            if siren:                                    # ไซเรนสำรอง: เสียง + ไฟ
                self._alarm(sound=True, light=True)
                return
            if self.alarm_on:
                self._alarm_stop()
            self._lamp(light)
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
    fail_at = ok_at = 0.0
    while True:
        want = wanted()
        refresh = want == (True, False) and settings.tapo_host and time.time() - ok_at >= REFRESH_S
        if (want != have or refresh) and (not fail_at or time.time() - fail_at >= RETRY_S):
            if not settings.tapo_host:
                log.info("กล้อง (จำลอง ไม่ได้ตั้ง TAPO_HOST): ไฟ=%s ไซเรนสำรอง=%s", *want)
                have = want
            else:
                try:
                    await asyncio.to_thread(ctl.apply, *want)
                    if want != have:
                        log.info("กล้อง: ไฟ=%s ไซเรนสำรอง=%s", *want)
                    have, fail_at, ok_at = want, 0.0, time.time()
                    rt.heartbeats["tapo"] = {"status": "ok", "metrics": {"light": want[0], "siren": want[1]}, "ts": now()}
                except Exception as e:
                    fail_at = time.time()
                    log.error("สั่งกล้องไม่สำเร็จ (ไฟ=%s ไซเรน=%s): %s · ลองใหม่ใน %d วิ", *want, e, RETRY_S)
                    rt.heartbeats["tapo"] = {"status": "down", "metrics": {"error": str(e)[:200]}, "ts": now()}
        await asyncio.sleep(1)
