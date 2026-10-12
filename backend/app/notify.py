"""ส่งแจ้งเตือนมือถือ: LINE เป็นหลัก · Telegram สำรอง · ฉากทดสอบใช้ Telegram (สเปก §13.5, §13.7)

ถ้ายังไม่ได้ใส่ token ระบบจะบันทึกเป็น dry_run (จำลองการส่ง) เพื่อให้ทดสอบทั้งระบบได้โดยไม่ต้องมีบัญชีจริง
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
    if rt.siren and rt.siren.incident_id == inc.id:
        text += "\nไซเรนเปิดแล้ว"
    if settings.public_base_url:
        text += f"\nดูรายละเอียด: {settings.public_base_url}/#/incidents/{inc.id}"
    if inc.is_test:
        text += "\n(ฉากทดสอบ)"
    return text


async def _send_line(db, text: str) -> tuple[str, int, str | None]:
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
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            for to in settings.line_to:
                r = await c.post("https://api.line.me/v2/bot/message/push",
                                 headers={"Authorization": f"Bearer {settings.line_token}"},
                                 json={"to": to, "messages": [{"type": "text", "text": text}]})
                if r.status_code >= 300:
                    return "failed", 0, f"LINE ตอบ {r.status_code}: {r.text[:200]}"
        return "sent", len(settings.line_to), None
    except httpx.HTTPError as e:
        return "failed", 0, f"ต่อ LINE ไม่ได้: {e}"


async def _send_telegram(text: str) -> tuple[str, int, str | None]:
    if not settings.telegram_token or not settings.telegram_chat:
        return "dry_run", 1, "ยังไม่ได้ตั้งค่า TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID (จำลองการส่ง)"
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            for chat in settings.telegram_chat:
                r = await c.post(f"https://api.telegram.org/bot{settings.telegram_token}/sendMessage",
                                 json={"chat_id": chat, "text": text})
                if r.status_code >= 300:
                    return "failed", 0, f"Telegram ตอบ {r.status_code}"
        return "sent", len(settings.telegram_chat), None
    except httpx.HTTPError as e:
        return "failed", 0, f"ต่อ Telegram ไม่ได้: {e}"


def choose_channel(db, inc: Incident) -> str:
    """ใช้ LINE ทุกระดับ (รวมฉากทดสอบ) จนโควตาเดือนนี้เต็มหรือส่งไม่สำเร็จ แล้ว _send_line จะสลับไป Telegram เอง
    (ผู้ใช้ตัดสิน 12 ต.ค. 2569 แทนกฎเดิมที่ส่ง LINE เฉพาะผู้บุกรุก/ระบบขัดข้อง) · ปิดสวิตช์ "ส่งเข้า LINE" = ใช้ Telegram อย่างเดียว"""
    return "line" if get_setting(db, "line_enabled") else "telegram"


async def notify_incident(incident_id: int, event_id: int):
    with SessionLocal() as db:
        inc, ev = db.get(Incident, incident_id), db.get(Event, event_id)
        if inc is None or ev is None:
            return
        text = compose(inc, ev)
        channel = choose_channel(db, inc)
        attempts = []
        from .routes_settings import should_skip
        skip = should_skip(db, inc)
        if skip:
            attempts.append((channel, "skipped", 0, skip))
        elif channel == "line":
            st, n, err = await _send_line(db, text)
            attempts.append(("line", st, n, err))
            if st == "failed":
                attempts.append(("telegram", *await _send_telegram(text + "\n(ส่งทาง Telegram เพราะ LINE ส่งไม่สำเร็จ)")))
        else:
            attempts.append(("telegram", *await _send_telegram(text)))

        t = now()
        latency = int((t - (ev.t_detect or ev.ts)).total_seconds() * 1000)
        for ch, st, n, err in attempts:
            db.add(NotificationLog(incident_id=inc.id, channel=ch, status=st, recipients=n, error=err,
                                   latency_ms=latency if st in ("sent", "dry_run") else None, sent_at=t))
        ev.t_notified = t
        db.commit()
        final = attempts[-1]
        await hub.broadcast("notify", {
            "incident_id": inc.id, "level": inc.max_level, "behavior": inc.behavior, "source": inc.source,
            "channel": final[0], "status": final[1], "error": final[3], "fallback": len(attempts) > 1,
            "first_error": attempts[0][3] if len(attempts) > 1 else None, "text": text,
        }, is_test=inc.is_test)
        log.info("notify incident=%s %s", inc.id, attempts)
