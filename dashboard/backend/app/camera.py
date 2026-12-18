"""สั่งกล้อง Tapo ผ่านเครือข่ายด้วย pytapo (10 ธ.ค. 2569)

1. ไฟ LED ในตัวกล้อง: เปิดเมื่อ rt.spotlight_until ยังไม่หมดเวลา (policy เปิดตอนเกิดเหตุ, ปุ่มทดสอบในแดชบอร์ด)
2. ไซเรนกล้องสำรอง: เปิดเมื่อไซเรนควรดัง (rt.siren) แต่ตู้ ESP32 ไม่ตอบหลังส่งซ้ำครบ (rt.camera_siren)
   ไซเรนตู้ = หลัก · ไซเรนกล้อง = สำรอง (ข้อตกลง 21 ต.ค.)

ทำแบบเดียวกับ esp32_link: Backend ถือสถานะที่ต้องการ งานนี้ทำให้กล้องตรงตาม ทุก 1 วินาที · สั่งไม่สำเร็จ → ลองใหม่ทุก 10 วินาที
ไม่ตั้ง TAPO_HOST = จำลอง (บันทึก log เท่านั้น)

ทดสอบกล้องจริง C320WS fw 1.6.6 (11 ธ.ค.): ต้องใช้ user admin + รหัสบัญชี TP-Link (บัญชีกล้อง third-party ตั้งค่าไม่ได้)
- ไฟ: force_wtl_state ไม่รองรับ (สั่งแล้วไม่ error แต่ไฟไม่ติด) · ใช้ reverseWhitelampStatus ได้ ติด 30 วิแล้วดับเอง
  → อ่าน getWhitelampStatus แล้วสลับเมื่อไม่ตรง และสั่งซ้ำทุก REFRESH_S ระหว่างที่ต้องการไฟ
- ไซเรน (ทดสอบ 18 ธ.ค.): ไม่มีคำสั่งให้ดังทันที (startManualAlarm, setSirenStatus, testUsrDefAudio ไม่รองรับ)
  → เปิดเสียงเตือนในตัวกล้อง (setAlertConfig) + ตรวจจับความเคลื่อนไหว แล้วกล้องดังเองเมื่อมีอะไรขยับ
  วัดจริง: ดังครั้งแรก ~3 วิหลังเปิด ครั้งละ ~2-3 วิ เป็นช่วงๆ ไม่ต่อเนื่อง · AI ของเราเป็นคนเปิด/ปิด
  เปิดค้าง = กล้องดังเองทุกครั้งที่มีคนผ่าน → ปิดเมื่อไซเรนจบ ตอน Backend หยุด และตอน Backend เริ่มทำงาน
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
        self.armed = False            # เปิดเสียงเตือนในกล้องสำเร็จแล้ว
        self.dirty = True             # อาจมีเสียงเตือนเปิดค้างในกล้อง (เริ่มโปรแกรม = ไม่รู้) → ต้องสั่งปิด
        self.saved_motion = None      # ค่าตรวจจับความเคลื่อนไหวเดิม คืนให้ตอนปิด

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
        # 0 = ดับ, 1 = ติด, 2 = กล้องกะพริบไฟเตือนเอง (ห้ามสลับ ไม่งั้นไฟค้างหลังเตือนจบ)
        if int(c.getWhitelampStatus().get("status") or 0) == (0 if on else 1):
            c.reverseWhitelampStatus()

    def _alert(self, on: bool):
        c = self._c()
        info = {**c.getAlarm(), "enabled": "on" if on else "off"}
        if on:
            info.update(alarm_mode=["light", "sound"], sound_alarm_enabled="on", light_alarm_enabled="on")
        c.executeFunction("setAlertConfig", {"msg_alarm": {"chn1_msg_alarm_info": info}})

    def _arm(self):
        c = self._c()
        if self.saved_motion is None:
            self.saved_motion = c.getMotionDetection().get("enabled") == "on"
        self.dirty = True                      # ตั้งก่อนสั่ง: สำเร็จแค่ครึ่งเดียวก็ต้องตามปิด
        self._alert(True)
        c.setMotionDetection(True)
        self.armed = True

    def _disarm(self):
        self.armed = False
        self._alert(False)
        if self.saved_motion is not None:
            self._c().setMotionDetection(self.saved_motion)
        self.saved_motion, self.dirty = None, False

    def apply(self, light: bool, siren: bool):
        """ตั้งกล้องให้ตรงสถานะ · เรียกซ้ำได้ · โยน exception ถ้าสั่งไม่ได้ (ผู้เรียกลองใหม่)"""
        err = None
        try:
            if siren and not self.armed:
                self._arm()
            elif not siren and self.dirty:
                self._disarm()
        except Exception as e:                           # ไซเรนสั่งไม่ได้ ไฟต้องทำงานต่อ
            err, self.cam = e, None
        try:
            if light or not siren:
                self._lamp(light)
        except Exception as e:
            self.cam = None                              # session หมดอายุ/กล้องรีบูต → ต่อใหม่รอบหน้า
            err = err or e
        if err:
            raise err


def wanted() -> tuple[bool, bool]:
    """(ไฟ LED, ไซเรนกล้อง) ที่ควรเป็นตอนนี้"""
    light = bool(rt.spotlight_until and rt.spotlight_until > now())
    if rt.siren is None:
        rt.camera_siren = False
    return light, bool(rt.siren is not None and rt.camera_siren)


async def run(ctl: TapoCtl | None = None):
    """งานเบื้องหลัง (เริ่มใน main.lifespan เสมอ · ไม่มี TAPO_HOST = จำลอง)"""
    ctl = ctl or TapoCtl()
    have = None                    # ยังไม่รู้สถานะกล้อง → รอบแรกสั่งปิดทุกอย่างเสมอ (กันเสียงเตือนค้างจากรอบก่อน)
    fail_at = ok_at = 0.0
    try:
        while True:
            want = wanted()
            refresh = want[0] and settings.tapo_host and time.time() - ok_at >= REFRESH_S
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
    finally:
        if settings.tapo_host and ctl.armed:             # Backend หยุดระหว่างไซเรนดัง → อย่าทิ้งเสียงเตือนเปิดค้าง
            try:
                ctl.apply(False, False)
            except Exception as e:
                log.error("ปิดเสียงเตือนกล้องตอนหยุดทำงานไม่สำเร็จ: %s · จะปิดตอนเริ่มใหม่", e)
