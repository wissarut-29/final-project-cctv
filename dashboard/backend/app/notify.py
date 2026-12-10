"""ส่งแจ้งเตือนมือถือผ่าน LINE อย่างเดียว (ตัด Telegram ตามข้อตกลง 12 ต.ค. และเล่มบทที่ 1)

ถ้ายังไม่ได้ใส่ token ระบบจะบันทึกเป็น dry_run (จำลองการส่ง) เพื่อให้ทดสอบทั้งระบบได้โดยไม่ต้องมีบัญชีจริง
ยังส่งได้แค่ข้อความ · ภาพนิ่ง + วิดีโอหลักฐานรอทำพร้อม go2rtc และตาราง media
"""
import logging
from datetime import timedelta, timezone

import httpx
from sqlalchemy import func, select

from .config import settings
from .db import SessionLocal
from .enums import BEHAVIOR_TH, LEVEL_TH, SOURCE_TH
from .models import Event, Incident, NotificationLog
from .runtime import rt
from .services import get_setting, line_quota_used
from .timeutil import BKK, now
from .ws import hub

log = logging.getLogger("notify")


def compose(inc: Incident, ev: Event) -> str:
    t = ev.ts.replace(tzinfo=timezone.utc).astimezone(BKK).strftime("%H:%M:%S")
    text = f"[{LEVEL_TH[inc.max_level]}] {BEHAVIOR_TH.get(inc.behavior, inc.behavior)}\n{SOURCE_TH.get(inc.source, inc.source)} · {t} น."
    if inc.camera_id is None and inc.max_level != "FAIL_SAFE":
        text += " · ไม่มีภาพยืนยัน"
    p = rt.pending
    if p and p.incident_id == inc.id:
        if p.vlm_state == "confirmed":
            text += "\nVLM ยืนยันการบุกรุก"
        elif p.vlm_state == "timeout":
            text += "\nVLM ไม่ตอบในเวลาที่กำหนด ถือเป็นผู้บุกรุก"
        if p.siren_deadline:
            left = max(0, int((p.siren_deadline - now()).total_seconds()))
            text += f"\nไซเรนจะดังใน {left} วินาที ยกเลิกได้ที่แดชบอร์ด (ใส่ PIN)"
    if rt.siren and rt.siren.incident_id == inc.id:
        text += "\nไซเรนเปิดแล้ว"
    if settings.public_base_url:
        text += f"\nดูรายละเอียด: {settings.public_base_url}/#/incidents/{inc.id}"
    if inc.is_test:
        text += "\n(ฉากทดสอบ)"
    return text


async def _send_line(db, text: str, image_url: str | None = None, video_url: str | None = None,
                     video_preview: str | None = None) -> tuple[str, int, str | None]:
    """ข้อความ + ภาพ + วิดีโอ (ถ้ามี) ส่งใน push เดียว → นับโควตา 1 ข้อความต่อผู้รับ"""
    if rt.force_line_fail:
        return "failed", 0, "โควตา LINE หมด (ฉากสาธิต)"
    if line_quota_used(db) + max(1, len(settings.line_to)) > settings.line_monthly_quota:
        return "failed", 0, "โควตา LINE เดือนนี้หมดแล้ว"
    hour_ago = now() - timedelta(hours=1)
    sent_hour = db.scalar(select(func.count(NotificationLog.id)).where(
        NotificationLog.channel == "line", NotificationLog.status.in_(["sent", "dry_run"]), NotificationLog.sent_at >= hour_ago)) or 0
    if sent_hour >= settings.line_max_per_hour:
        return "failed", 0, f"เกินเพดาน {settings.line_max_per_hour} ข้อความต่อชั่วโมง"
    if not settings.line_token or not settings.line_to:
        return "dry_run", 2, "ยังไม่ได้ตั้งค่า LINE_CHANNEL_TOKEN / LINE_TO (จำลองการส่ง)"
    messages = [{"type": "text", "text": text}]
    if image_url:
        messages.append({"type": "image", "originalContentUrl": image_url, "previewImageUrl": image_url})
    if video_url and video_preview:
        messages.append({"type": "video", "originalContentUrl": video_url, "previewImageUrl": video_preview})
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            for to in settings.line_to:
                r = await c.post("https://api.line.me/v2/bot/message/push",
                                 headers={"Authorization": f"Bearer {settings.line_token}"},
                                 json={"to": to, "messages": messages})
                if r.status_code >= 300:
                    return "failed", 0, f"LINE ตอบ {r.status_code}: {r.text[:200]}"
        return "sent", len(settings.line_to), None
    except httpx.HTTPError as e:
        return "failed", 0, f"ต่อ LINE ไม่ได้: {e}"


async def notify_incident(incident_id: int, event_id: int):
    with SessionLocal() as db:
        inc, ev = db.get(Incident, incident_id), db.get(Event, event_id)
        if inc is None or ev is None:
            return
        text = compose(inc, ev)
        from .routes_settings import should_skip
        skip = should_skip(db, inc)
        if skip:
            st, n, err = "skipped", 0, skip
        elif not get_setting(db, "line_enabled"):
            st, n, err = "skipped", 0, "ปิดการส่ง LINE ไว้ (ไม่มีการแจ้งเตือนมือถือ)"
        else:
            from . import media
            from . import clip
            snap = await media.wait_snapshot(db, ev.id)          # ภาพจากโมเดลมาตามหลัง JSON ไม่กี่ ms
            vid = await clip.wait_clip(db, inc.id, ev)           # คลิปหลังเหตุ 10 วิ · ไม่ทันเกณฑ์ 15 วิ = ส่งโดยไม่มีวิดีโอ
            st, n, err = await _send_line(db, text, media.url(snap) if snap else None,
                                          media.url(vid, "mp4") if vid else None, media.url(vid) if vid else None)

        t = now()
        latency = int((t - (ev.t_detect or ev.ts)).total_seconds() * 1000)
        db.add(NotificationLog(incident_id=inc.id, channel="line", status=st, recipients=n, error=err,
                               latency_ms=latency if st in ("sent", "dry_run") else None, sent_at=t))
        ev.t_notified = t
        db.commit()
        await hub.broadcast("notify", {
            "incident_id": inc.id, "level": inc.max_level, "behavior": inc.behavior, "source": inc.source,
            "channel": "line", "status": st, "error": err, "text": text,
        }, is_test=inc.is_test)
        log.info("notify incident=%s %s %s", inc.id, st, err or "")


async def notify_system(text: str):
    """ข้อความระบบที่ไม่ผูกกับเหตุการณ์ เช่น เครื่องแม่ข่ายกลับมาทำงาน (เล่ม 1.3.2 ข้อ 7)."""
    with SessionLocal() as db:
        st, n, err = await _send_line(db, text) if get_setting(db, "line_enabled") else ("skipped", 0, "ปิดการส่ง LINE ไว้")
        db.add(NotificationLog(incident_id=None, channel="line", status=st, recipients=n, error=err, sent_at=now()))
        db.commit()
        await hub.broadcast("notify", {"incident_id": None, "level": "FAIL_SAFE", "behavior": "server_back",
                                       "source": "system", "channel": "line", "status": st, "error": err, "text": text})
        log.info("notify system %s %s", st, err or "")
