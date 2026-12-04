"""รับข้อมูลจาก pipeline / ESP32: event, ผล VLM, heartbeat
ทั้ง route /internal/* และฉากสาธิตเรียกฟังก์ชันชุดเดียวกันนี้ ข้อมูลจึงผ่านเส้นทางเดียวกับระบบจริง

ลำดับเหตุผู้บุกรุก (เล่ม 1.3.2 ข้อ 6 + ผู้ใช้ยืนยัน 15 พ.ย. 2569):
1. ตรวจพบปีน/ข้ามรั้ว → เปิด LED กล้องทันที → เริ่มนับถอยหลังไซเรน 30 วิ (เฉพาะไม่อยู่บ้าน)
2. ระหว่างนั้นรอ VLM ไม่เกิน vlm_timeout_sec (10 วิ)
3. VLM ตอบว่าไม่ใช่การบุกรุก → ยกเลิกไซเรน ลดเป็นน่าสงสัย · VLM ยืนยันหรือไม่ตอบ → ส่ง LINE ระดับผู้บุกรุก
4. ครบเวลาหน่วงและไม่มีใครยกเลิก → เปิดไซเรน (tick_pending)
"""
import asyncio
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .enums import VLM_INTRUSION_LABELS
from .grouping import ingest
from .models import AlarmLog, Event, Incident
from .notify import notify_incident
from .policy import respond
from .runtime import Pending, rt
from .schemas import EventIn, HeartbeatIn, VlmIn
from .services import build_status, current_mode, siren_off, siren_on, spotlight_on
from .timeutil import iso, now
from .ws import hub

_tasks: set = set()


def _spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def push_status(db: Session):
    await hub.broadcast("status", build_status(db))


def _timing(db: Session) -> tuple[int, int]:
    from .routes_config import detection
    d = detection(db)
    return int(d["siren_delay_sec"]), int(d["vlm_timeout_sec"])


def _start_pending(db: Session, inc: Incident, ev: Event, siren: bool):
    delay, vlm_wait = _timing(db)
    t = now()
    rt.pending = Pending(incident_id=inc.id, event_id=ev.id, vlm_deadline=t + timedelta(seconds=vlm_wait),
                         siren_deadline=t + timedelta(seconds=delay) if siren else None)
    if siren:
        db.add(AlarmLog(incident_id=inc.id, action="siren_pending", source="policy"))


async def handle_event(db: Session, p: EventIn) -> dict:
    mode = current_mode(db).mode
    res = ingest(db, p, mode)
    if res.duplicate:
        return {"ok": True, "duplicate": True, "incident_id": res.incident.id if res.incident else None}
    inc, ev = res.incident, res.event

    notify_now = False
    if inc is not None:
        if res.escalated:
            r = respond(inc.max_level, mode)
            if r.led:
                spotlight_on(db, inc.id)
            if r.wait_vlm:
                if not (rt.pending and rt.pending.incident_id == inc.id):
                    _start_pending(db, inc, ev, siren=r.siren)
                    if p.vlm_label:  # pipeline ส่งผล VLM มาพร้อม event แล้ว
                        _apply_vlm(db, inc, ev, p.vlm_label)
            else:
                notify_now = r.notify
        if res.closed:
            if rt.siren and rt.siren.incident_id == inc.id:
                siren_off(db, source="system")
            if rt.pending and rt.pending.incident_id == inc.id:
                rt.pending = None
    if p.bbox:
        rt.last_detection = {"bbox": p.bbox, "level": p.level, "confidence": p.confidence, "ts": iso(ev.ts), "source": p.source,
                             "ts_dt": now(), "incident_id": inc.id if inc else None}
    elif p.behavior == "person_left":
        rt.last_detection = None
    db.commit()

    if inc is not None:
        await hub.broadcast("incident", {"id": inc.id, "level": inc.max_level, "status": inc.status,
                                         "behavior": inc.behavior, "source": inc.source,
                                         "created": res.created, "escalated": res.escalated}, is_test=inc.is_test)
        if notify_now:
            _spawn(notify_incident(inc.id, ev.id))
        await _flush_pending(db)
    await push_status(db)
    return {"ok": True, "duplicate": False, "event_id": ev.id, "incident_id": inc.id if inc else None,
            "created": res.created, "escalated": res.escalated}


def _apply_vlm(db: Session, inc: Incident, ev: Event, label: str | None):
    """ผล VLM ของเหตุที่กำลังรอ · ป้ายในกลุ่มบุกรุก = ยืนยัน, ป้ายอื่น = ไม่ใช่การบุกรุก."""
    p = rt.pending
    if not p or p.incident_id != inc.id or p.vlm_state != "waiting" or not label:
        return
    if label in VLM_INTRUSION_LABELS:
        p.vlm_state = "confirmed"
        return
    p.vlm_state, p.siren_deadline = "rejected", None
    db.add(AlarmLog(incident_id=inc.id, action="siren_cancel", source="vlm"))
    # VLM ตอบว่าไม่ใช่การบุกรุก → ลดเป็นน่าสงสัย (ตัดสิน 6 พ.ย. + 15 พ.ย.)
    inc.max_level, inc.behavior = "SUSPICIOUS", "vlm_not_intrusion"


async def _flush_pending(db: Session):
    """ส่ง LINE ของเหตุที่รออยู่ เมื่อ VLM ตอบแล้วหรือหมดเวลารอ."""
    p = rt.pending
    if not p or p.notified or p.vlm_state == "waiting":
        return
    p.notified = True
    inc = db.get(Incident, p.incident_id)
    if inc is None:
        rt.pending = None
        return
    send = inc.max_level == "INTRUDER" or respond(inc.max_level, current_mode(db).mode).notify
    if send:
        _spawn(notify_incident(inc.id, p.event_id))
    if p.siren_deadline is None:
        rt.pending = None


async def tick_pending(db: Session) -> bool:
    """เรียกจาก ticker ทุก 1 วินาที · คืน True ถ้าสถานะเปลี่ยน."""
    p = rt.pending
    if not p:
        return False
    t, changed = now(), False
    if p.vlm_state == "waiting" and t >= p.vlm_deadline:
        p.vlm_state, changed = "timeout", True
        inc = db.get(Incident, p.incident_id)
        if inc:
            db.add(AlarmLog(incident_id=inc.id, action="vlm_timeout", source="system"))
    if p.siren_deadline and t >= p.siren_deadline:
        inc = db.get(Incident, p.incident_id)
        if inc and inc.status != "closed" and current_mode(db).mode == "away":
            siren_on(db, inc.id)
        p.siren_deadline, changed = None, True
    db.commit()
    if changed:
        await _flush_pending(db)
        if rt.pending is p and p.notified and p.siren_deadline is None:
            rt.pending = None
    return changed


def cancel_siren(db: Session, source="user", user_id=None) -> bool:
    """ยกเลิกไซเรนที่กำลังนับถอยหลัง (ผู้ใช้ใส่ PIN หรือเปลี่ยนเป็นโหมดอยู่บ้าน) · VLM และ LINE ยังทำงานต่อ."""
    p = rt.pending
    if not p or p.siren_deadline is None:
        return False
    db.add(AlarmLog(incident_id=p.incident_id, action="siren_cancel", source=source, user_id=user_id))
    p.siren_deadline = None
    if p.notified:
        rt.pending = None
    return True


async def handle_vlm(db: Session, uid: str, body: VlmIn) -> dict | None:
    ev = db.scalars(select(Event).where(Event.event_uid == uid)).first()
    if ev is None:
        return None
    ev.vlm_text, ev.vlm_label, ev.vlm_latency_ms = body.vlm_text, body.vlm_label, body.vlm_latency_ms
    inc = db.get(Incident, ev.incident_id) if ev.incident_id else None
    if inc is not None:
        _apply_vlm(db, inc, ev, body.vlm_label)
    db.commit()
    if inc is not None:
        await hub.broadcast("incident", {"id": inc.id, "vlm": True, "level": inc.max_level}, is_test=inc.is_test)
        await _flush_pending(db)
        await push_status(db)
    return {"ok": True}


async def handle_heartbeat(db: Session, hb: HeartbeatIn):
    before = build_status(db)["status"]
    rt.heartbeats[hb.component] = {"status": hb.status, "metrics": hb.metrics, "ts": now()}
    after = build_status(db)
    if after["status"] != before:
        await hub.broadcast("status", after)
    # ส่งทุกครั้งให้หน้าเว็บเต้นตามจังหวะจริง (หน้าสุขภาพ/แดชบอร์ด) · ข้อความเล็ก ไม่มีข้อมูล incident
    await hub.broadcast("heartbeat", {"component": hb.component, "status": hb.status, "metrics": hb.metrics,
                                      "seen": iso(rt.heartbeats[hb.component]["ts"])})
