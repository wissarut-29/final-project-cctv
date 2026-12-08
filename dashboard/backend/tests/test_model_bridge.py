"""ตัวแปลงข้อความจากโมเดล src/live.py: แปลงพฤติกรรม/ระดับ, uid ไม่ซ้ำต่อข้อความ, ผล VLM, สถานะกล้อง, heartbeat"""
import asyncio
import json
import os
import tempfile

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")

import pytest  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.model_bridge import StatusTracker, cam_key, parse_cam_map, process, translate_event  # noqa: E402
from app.runtime import rt  # noqa: E402

PREFIX = "cctv"
MAP = {"tapo1": "front"}


def msg(state="start", level="intruder", behavior="fence_climbing", decided_by="rule", ts="2026-12-08T22:00:00+07:00",
        **kw):
    d = {"cam": "tapo1", "event_id": "tapo1-20261208-220000", "state": state, "level": level,
         "behavior": behavior, "decided_by": decided_by, "confidence": 0.9, "reason": "", "track_id": 3,
         "persons": 1, "objects": [], "mode": "away", "ts": ts}
    d.update(kw)
    return json.dumps(d, ensure_ascii=False).encode()


# ---------- ตรรกะล้วน ----------

def test_cam_map():
    assert parse_cam_map("tapo1:front, Tapo2:side") == {"tapo1": "front", "tapo2": "side"}
    assert parse_cam_map("") == {}
    with pytest.raises(ValueError):
        parse_cam_map("tapo1:Front-Door")
    assert cam_key("TAPO1", MAP) == "front"
    assert cam_key("side", MAP) == "side"
    assert cam_key("cam-1", MAP) is None


def test_translate_levels_and_behaviors():
    raw = msg()
    p, vlm = translate_event(json.loads(raw), raw, "front", 1)
    assert (p.level, p.behavior, p.source, p.camera_id) == ("INTRUDER", "climbing", "cam:front", 1)
    assert vlm is None and p.vlm_label is None
    raw = msg(level="suspicious", behavior="unknown")
    assert translate_event(json.loads(raw), raw, "front", 1)[0].behavior == "unclear"
    raw = msg(state="clear", level="normal", behavior="none")
    p, _ = translate_event(json.loads(raw), raw, "front", 1)
    assert (p.level, p.behavior) == ("NORMAL", "person_left")


def test_uid_unique_per_message_but_stable_for_redelivery():
    a, b = msg(ts="2026-12-08T22:00:00+07:00"), msg(state="update", ts="2026-12-08T22:01:00+07:00")
    ua = translate_event(json.loads(a), a, "front", 1)[0].event_uid
    ub = translate_event(json.loads(b), b, "front", 1)[0].event_uid
    assert ua != ub and ua.startswith("tapo1-20261208-220000-")
    assert translate_event(json.loads(a), a, "front", 1)[0].event_uid == ua
    assert 8 <= len(ua) <= 64


def test_vlm_label_uses_backend_vocabulary():
    raw = msg(state="update", decided_by="VLM", reason="ปีนข้ามรั้ว")
    p, vlm = translate_event(json.loads(raw), raw, "front", 1)
    assert vlm.vlm_label == "climbing" and p.vlm_label == "climbing" and vlm.vlm_text == "ปีนข้ามรั้ว"
    raw = msg(decided_by="VLM", behavior="unclear")
    assert translate_event(json.loads(raw), raw, "front", 1)[1] is None   # unclear ไม่นับเป็นคำตอบของ VLM


def test_confidence_clamped_and_bad_input_rejected():
    raw = msg(confidence=3.2)
    assert translate_event(json.loads(raw), raw, "front", 1)[0].confidence == 1.0
    for bad in (msg(state="weird"), msg(level="panic")):
        with pytest.raises(ValueError):
            translate_event(json.loads(bad), bad, "front", 1)


def test_status_tracker_events_and_heartbeats():
    t = StatusTracker()
    ev, hb = t.on_status("front", {"state": "online", "ts": "2026-12-08T22:00:00+07:00"}, b"1", 0)
    assert [e.behavior for e in ev] == ["camera_online"]
    assert {h.component: h.status for h in hb} == {"cam:front": "ok", "pipeline": "ok", "vlm": "ok"}
    ev, hb = t.on_status("front", {"state": "camera_blocked", "ts": "2026-12-08T22:00:05+07:00"}, b"2", 5)
    assert [(e.level, e.behavior) for e in ev] == [("FAIL_SAFE", "camera_blocked")]
    assert {h.component: h.status for h in hb}["cam:front"] == "degraded"
    ev, hb = t.on_status("front", {"state": "vlm_error", "ts": "2026-12-08T22:00:09+07:00"}, b"3", 9)
    assert [e.behavior for e in ev] == ["camera_online"]
    assert {h.component: h.status for h in hb}["vlm"] == "down"
    ev, _ = t.on_status("front", {"state": "online", "ts": "2026-12-08T22:00:10+07:00"}, b"4", 10)
    assert ev == []                                    # vlm_error → online ไม่ใช่การกลับจากกล้องขัดข้อง
    assert t.due(15) == [] and len(t.due(20)) == 3     # ส่งซ้ำทุก 10 วินาที
    ev, hb = t.on_status("front", {"state": "offline"}, b'{"state":"offline"}', 30)
    ev2, _ = t.on_status("front", {"state": "online", "ts": "2026-12-08T22:00:31+07:00"}, b"5", 31)
    _, _ = t.on_status("front", {"state": "offline"}, b'{"state":"offline"}', 40)
    assert ev[0].behavior == "pipeline_down" and {h.component: h.status for h in hb}["pipeline"] == "down"
    assert t.due(100) == []                            # offline แล้วไม่ส่ง heartbeat ปลอมต่อ
    # LWT ไม่มี ts ข้อความเหมือนเดิมทุกครั้ง แต่ต้องได้ uid ใหม่ ไม่งั้นครั้งที่สองถูกทิ้ง
    again, _ = StatusTracker().on_status("front", {"state": "offline"}, b'{"state":"offline"}', 41)
    assert again[0].event_uid != ev[0].event_uid


# ---------- ผ่านฐานข้อมูลและ handle_event จริง ----------

@pytest.fixture()
def db():
    from app.db import Base, SessionLocal, engine
    from app.demo import ensure_cameras
    from app.models import ModeLog
    Base.metadata.create_all(engine)
    rt.pending, rt.siren, rt.last_detection = None, None, None
    from app.models import Incident
    with SessionLocal() as s:
        ensure_cameras(s)
        for inc in s.scalars(select(Incident).where(Incident.status != "closed")):
            inc.status = "closed"     # แต่ละเทสต์เริ่มโดยไม่มีเรื่องค้าง (โหมด away รวมทุกเหตุใน 120 วินาทีเป็นเรื่องเดียว)
        s.add(ModeLog(mode="away", source="system"))
        s.commit()
        yield s
    rt.pending, rt.siren = None, None


def feed(db, topic, raw, tracker=None, clock=0.0):
    async def go():
        await process(db, topic, raw, PREFIX, MAP, tracker or StatusTracker(), clock)
        await asyncio.sleep(0)
    asyncio.run(go())


def events_of(db, uid_prefix):
    from app.models import Event
    return db.scalars(select(Event).where(Event.event_uid.like(f"{uid_prefix}%")).order_by(Event.id)).all()


def test_intruder_then_vlm_confirms(db):
    from app.models import Incident
    eid = "tapo1-confirm-001"
    feed(db, "cctv/tapo1/event", msg(event_id=eid))
    assert rt.pending is not None and rt.pending.vlm_state == "waiting" and rt.pending.siren_deadline is not None
    feed(db, "cctv/tapo1/event", msg(event_id=eid, state="update", decided_by="VLM", reason="ปีนรั้ว",
                                     ts="2026-12-08T22:00:04+07:00"))
    assert rt.pending.vlm_state == "confirmed" and rt.pending.siren_deadline is not None
    feed(db, "cctv/tapo1/event", msg(event_id=eid, state="clear", level="normal", behavior="none",
                                     ts="2026-12-08T22:00:20+07:00"))
    evs = events_of(db, eid)
    assert [e.behavior for e in evs] == ["climbing", "climbing", "person_left"]
    inc = db.get(Incident, evs[0].incident_id)
    assert inc.max_level == "INTRUDER" and inc.source == "cam:front" and evs[1].vlm_label == "climbing"


def test_vlm_says_not_intrusion_cancels_siren(db):
    from app.models import Incident
    eid = "tapo1-reject-001"
    feed(db, "cctv/tapo1/event", msg(event_id=eid))
    feed(db, "cctv/tapo1/event", msg(event_id=eid, state="update", decided_by="VLM", behavior="passing",
                                     reason="เดินผ่านหน้ารั้ว", ts="2026-12-08T22:00:04+07:00"))
    from app.models import AlarmLog
    inc = db.get(Incident, events_of(db, eid)[0].incident_id)
    assert (inc.max_level, inc.behavior) == ("SUSPICIOUS", "vlm_not_intrusion")
    # ยกเลิกไซเรนแล้ว (rt.pending ถูกเคลียร์เพราะไม่มีไซเรนต้องรอและส่ง LINE ไปแล้ว)
    assert rt.pending is None or rt.pending.siren_deadline is None
    actions = db.scalars(select(AlarmLog.action).where(AlarmLog.incident_id == inc.id)).all()
    assert "siren_cancel" in actions


def test_redelivered_message_is_not_stored_twice(db):
    raw = msg(event_id="tapo1-dup-001", level="suspicious", behavior="loitering")
    feed(db, "cctv/tapo1/event", raw)
    feed(db, "cctv/tapo1/event", raw)
    assert len(events_of(db, "tapo1-dup-001")) == 1


def test_camera_blocked_opens_and_online_closes_fail_safe(db):
    from app.models import Incident
    from app.services import build_status
    tr = StatusTracker()
    feed(db, "cctv/tapo1/status", json.dumps({"cam": "tapo1", "state": "online", "ts": "2026-12-08T22:10:00+07:00"}).encode(), tr, 0)
    feed(db, "cctv/tapo1/status", json.dumps({"cam": "tapo1", "state": "camera_blocked", "ts": "2026-12-08T22:10:05+07:00"}).encode(), tr, 5)
    q = select(Incident).where(Incident.behavior == "camera_blocked", Incident.status != "closed")
    assert db.scalars(q).first() is not None
    assert build_status(db)["status"] == "down"
    assert rt.heartbeats["cam:front"]["status"] == "degraded"
    feed(db, "cctv/tapo1/status", json.dumps({"cam": "tapo1", "state": "online", "ts": "2026-12-08T22:10:20+07:00"}).encode(), tr, 20)
    db.expire_all()
    assert db.scalars(q).first() is None
    assert rt.heartbeats["pipeline"]["status"] == "ok"


def test_unknown_topics_and_bad_cam_are_ignored(db):
    feed(db, "cctv/tapo1/snapshot", b"\xff\xd8jpeg")          # ภาพยังไม่รับ: ไม่ error
    feed(db, "cctv/Bad-Cam/event", msg(event_id="bad-cam-001"))
    feed(db, "other/tapo1/event/x", msg(event_id="bad-topic-001"))
    assert events_of(db, "bad-cam-001") == [] and events_of(db, "bad-topic-001") == []
