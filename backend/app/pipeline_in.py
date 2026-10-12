"""รับข้อมูลจาก pipeline / ESP32: event, ผล VLM, heartbeat, เซ็นเซอร์
ทั้ง route /internal/* และฉากสาธิตเรียกฟังก์ชันชุดเดียวกันนี้ ข้อมูลจึงผ่านเส้นทางเดียวกับระบบจริง
"""
import asyncio

from sqlalchemy import select
from sqlalchemy.orm import Session

from .enums import NOTIFY_LEVELS
from .grouping import ingest
from .models import Event, Incident
from .notify import notify_incident
from .runtime import Entry, rt
from .schemas import EventIn, HeartbeatIn, SensorIn, VlmIn
from .services import build_status, current_mode, siren_off, siren_on, spotlight_on
from .timeutil import iso, now, to_utc_naive
from .ws import hub

_tasks: set = set()


def _spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


async def push_status(db: Session):
    await hub.broadcast("status", build_status(db))


async def handle_event(db: Session, p: EventIn) -> dict:
    mode = current_mode(db).mode
    res = ingest(db, p, mode)
    if res.duplicate:
        return {"ok": True, "duplicate": True, "incident_id": res.incident.id if res.incident else None}
    inc, ev = res.incident, res.event

    if inc is not None:
        if "siren_on" in p.actions:
            siren_on(db, inc.id)
        if "spotlight_on" in p.actions:
            spotlight_on(db, inc.id)
        if p.behavior == "entry_pending" and p.entry_deadline:
            rt.entry = Entry(incident_id=inc.id, deadline=to_utc_naive(p.entry_deadline), source=p.source)
        if rt.entry and rt.entry.incident_id == inc.id and (res.escalated and inc.max_level == "INTRUDER" or res.closed):
            rt.entry = None
        if res.closed and rt.siren and rt.siren.incident_id == inc.id:
            siren_off(db, source="system")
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
        if res.escalated and inc.max_level in NOTIFY_LEVELS:
            _spawn(notify_incident(inc.id, ev.id))
    await push_status(db)
    return {"ok": True, "duplicate": False, "event_id": ev.id, "incident_id": inc.id if inc else None,
            "created": res.created, "escalated": res.escalated}


async def handle_vlm(db: Session, uid: str, body: VlmIn) -> dict | None:
    ev = db.scalars(select(Event).where(Event.event_uid == uid)).first()
    if ev is None:
        return None
    ev.vlm_text, ev.vlm_label, ev.vlm_latency_ms = body.vlm_text, body.vlm_label, body.vlm_latency_ms
    db.commit()
    if ev.incident_id:
        inc = db.get(Incident, ev.incident_id)
        await hub.broadcast("incident", {"id": ev.incident_id, "vlm": True}, is_test=bool(inc and inc.is_test))
    return {"ok": True}


async def handle_heartbeat(db: Session, hb: HeartbeatIn):
    before = build_status(db)["status"]
    rt.heartbeats[hb.component] = {"status": hb.status, "metrics": hb.metrics, "ts": now()}
    after = build_status(db)
    if after["status"] != before:
        await hub.broadcast("status", after)


async def handle_sensor(db: Session, s: SensorIn):
    rt.sensors[s.name] = {"value": s.value, "ts": now()}
    await push_status(db)
