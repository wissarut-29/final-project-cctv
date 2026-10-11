"""จัดกลุ่ม Event → Incident (สเปก §2.3 + ข้อตกลงใน CLAUDE.md)

1. โหมด away/night: รวมทุกแหล่ง (กล้อง + เซ็นเซอร์) ภายใน incident_gap_sec เป็นเรื่องเดียว
   โหมด home: รวมเฉพาะแหล่งเดียวกัน
2. FAIL_SAFE แยกเรื่องของตัวเอง ต่อแหล่ง
3. max_level ขึ้นได้อย่างเดียว · แจ้งเตือนใหม่เฉพาะตอนระดับขยับขึ้น
4. NORMAL ไม่สร้าง incident (incident_id = NULL) แต่ผูกเข้า incident ที่เปิดอยู่ได้
5. idempotent ด้วย event_uid
6. ทุกการเขียนอยู่ใน transaction เดียว (ผู้เรียก commit)
"""
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .enums import ARMED_MODES, LEVEL_RANK
from .models import Event, Incident
from .schemas import EventIn
from .timeutil import to_utc_naive


@dataclass
class IngestResult:
    event: Event
    incident: Incident | None
    duplicate: bool = False
    created: bool = False
    escalated: bool = False
    closed: bool = False


def _find_open(db: Session, p: EventIn, mode: str, ts):
    since = ts - timedelta(seconds=settings.incident_gap_sec)
    q = select(Incident).where(Incident.status != "closed", Incident.last_event_at >= since)
    if p.behavior == "resident_disarmed":
        # ผูกกับเรื่องที่กำลังนับถอยหลังจากแหล่งเดียวกัน ไม่ว่าโหมดตอนนี้จะเป็นอะไร (ผู้ใช้เพิ่งเปลี่ยนเป็น home)
        q = q.where(Incident.id.in_(select(Event.incident_id).where(Event.behavior == "entry_pending", Event.source == p.source)))
    elif p.level == "FAIL_SAFE" or p.behavior == "camera_online":
        q = q.where(Incident.max_level == "FAIL_SAFE", Incident.source == p.source)
    else:
        q = q.where(Incident.max_level != "FAIL_SAFE")
        if mode not in ARMED_MODES:
            q = q.where(Incident.source == p.source)
    return db.scalars(q.order_by(Incident.last_event_at.desc()).limit(1)).first()


def ingest(db: Session, p: EventIn, mode: str) -> IngestResult:
    dup = db.scalars(select(Event).where(Event.event_uid == p.event_uid)).first()
    if dup:
        return IngestResult(event=dup, incident=db.get(Incident, dup.incident_id) if dup.incident_id else None, duplicate=True)

    ts = to_utc_naive(p.ts)
    inc = _find_open(db, p, mode, ts)
    res = IngestResult(event=None, incident=inc)  # type: ignore[arg-type]

    if inc is None and p.level != "NORMAL":
        inc = Incident(source=p.source, camera_id=p.camera_id, mode=mode, max_level=p.level, behavior=p.behavior,
                       started_at=ts, last_event_at=ts, is_test=p.is_test, status="open")
        db.add(inc)
        db.flush()
        res.incident, res.created, res.escalated = inc, True, True
    elif inc is not None:
        if p.level in LEVEL_RANK and inc.max_level in LEVEL_RANK and LEVEL_RANK[p.level] > LEVEL_RANK[inc.max_level]:
            inc.max_level, inc.behavior, res.escalated = p.level, p.behavior, True
            if inc.status == "acked":
                inc.status = "open"  # ระดับขึ้นหลังรับทราบแล้ว ต้องให้เจ้าของบ้านเห็นใหม่
        if inc.camera_id is None and p.camera_id is not None:
            inc.camera_id = p.camera_id
        inc.last_event_at = max(inc.last_event_at, ts)
        inc.is_test = inc.is_test or p.is_test
        if p.behavior == "resident_disarmed":
            inc.status, inc.resolution, inc.ended_at, res.closed = "closed", "known_person", ts, True
        if p.behavior == "camera_online" and inc.max_level == "FAIL_SAFE":
            inc.status, inc.ended_at, res.closed = "closed", ts, True

    ev = Event(event_uid=p.event_uid, incident_id=inc.id if inc else None, source=p.source, camera_id=p.camera_id,
               ts=ts, mode=mode, level=p.level, behavior=p.behavior, track_id=p.track_id, confidence=p.confidence,
               bbox=p.bbox, sensor_ctx=p.sensor_ctx, actions=p.actions or None, policy_rule=p.policy_rule,
               vlm_text=p.vlm_text, vlm_label=p.vlm_label, vlm_latency_ms=p.vlm_latency_ms,
               t_detect=to_utc_naive(p.t_detect) if p.t_detect else ts,
               t_decided=to_utc_naive(p.t_decided) if p.t_decided else None, is_test=p.is_test)
    db.add(ev)
    db.flush()
    res.event = ev
    return res


def auto_close(db: Session, now_ts) -> list[int]:
    """ปิด incident ที่ไม่มี event ใหม่เกิน incident_gap_sec (ผู้ใช้ตัดสินให้คงกฎนี้ไว้ทุกระดับ)."""
    since = now_ts - timedelta(seconds=settings.incident_gap_sec)
    rows = db.scalars(select(Incident).where(Incident.status != "closed", Incident.last_event_at < since)).all()
    for inc in rows:
        inc.status, inc.ended_at = "closed", now_ts
    return [r.id for r in rows]
