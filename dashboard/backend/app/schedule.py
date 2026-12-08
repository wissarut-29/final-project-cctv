"""ตารางเปลี่ยนโหมดแบบเทอร์โมสตัท: เปลี่ยนเฉพาะตอนถึงเวลาเริ่มของกฎ ผู้ใช้เปลี่ยนเองแล้วอยู่จนถึงรอบถัดไป (§19.2)"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import ModeLog, ModeSchedule
from .timeutil import BKK, now


def _local(dt: datetime | None = None) -> datetime:
    return (dt or now()).replace(tzinfo=timezone.utc).astimezone(BKK)


def due_rule(db: Session, at: datetime | None = None) -> ModeSchedule | None:
    """กฎที่ถึงเวลาเริ่มในนาทีนี้ (เวลาไทย)."""
    t = _local(at)
    hm, wd = t.strftime("%H:%M"), t.weekday()
    for r in db.scalars(select(ModeSchedule).where(ModeSchedule.enabled.is_(True))):
        if r.start == hm and wd in r.days:
            return r
    return None


def apply_due(db: Session, at: datetime | None = None) -> str | None:
    """เรียกทุกนาที · คืนโหมดใหม่ถ้ามีการเปลี่ยน."""
    r = due_rule(db, at)
    if r is None:
        return None
    cur = db.scalars(select(ModeLog).order_by(ModeLog.id.desc()).limit(1)).first()
    if cur and cur.mode == r.mode:
        return None
    db.add(ModeLog(mode=r.mode, source="schedule"))
    return r.mode


def next_change(db: Session, at: datetime | None = None) -> dict | None:
    """รอบเปลี่ยนโหมดถัดไปภายใน 7 วัน."""
    t = _local(at)
    rules = db.scalars(select(ModeSchedule).where(ModeSchedule.enabled.is_(True))).all()
    best = None
    for r in rules:
        h, m = map(int, r.start.split(":"))
        for add in range(8):
            d = t + timedelta(days=add)
            cand = d.replace(hour=h, minute=m, second=0, microsecond=0)
            if cand > t and cand.weekday() in r.days:
                if best is None or cand < best[0]:
                    best = (cand, r.mode)
                break
    if best is None:
        return None
    return {"at": best[0].astimezone(timezone.utc).replace(tzinfo=None).isoformat() + "Z", "mode": best[1]}
