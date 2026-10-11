"""เทสต์กฎสำคัญ: จัดกลุ่ม incident, idempotency, PIN, สิทธิ์, API key, ปิดอัตโนมัติ, fallback การแจ้งเตือน"""
import os
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone

_tmp = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{_tmp}/test.db", DEMO_MODE="1", INTERNAL_API_KEY="k",
                  DEMO_PASSWORD="pw-test-1234", DEMO_PIN="246810")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.runtime import rt  # noqa: E402

K = {"X-Api-Key": "k"}


@pytest.fixture()
def c():
    from app.db import Base, SessionLocal, engine
    from app.models import User
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        for u in db.query(User).all():
            u.failed_pin_count, u.pin_locked_until, u.failed_login_count, u.locked_until = 0, None, 0, None
        db.commit()
    with TestClient(app) as client:
        client.post("/api/v1/auth/login", json={"username": "owner", "password": "pw-test-1234"})
        client.post("/api/v1/demo/reset")
        yield client


def ev(level, behavior, source="cam:front", **kw):
    t = datetime.now(timezone.utc)
    d = {"event_uid": uuid.uuid4().hex, "source": source, "camera_id": 1 if source.startswith("cam") else None,
         "ts": t.isoformat(), "level": level, "behavior": behavior}
    d.update(kw)
    return d


def set_mode(c, mode, pin="246810"):
    return c.put("/api/v1/mode", json={"mode": mode, "pin": pin})


def test_internal_requires_key(c):
    assert c.post("/internal/events", json=ev("SUSPICIOUS", "loitering")).status_code == 401
    assert c.post("/internal/events", json=ev("SUSPICIOUS", "loitering"), headers={"X-Api-Key": "x"}).status_code == 401


def test_idempotent_event(c):
    e = ev("SUSPICIOUS", "loitering")
    r1 = c.post("/internal/events", json=e, headers=K).json()
    r2 = c.post("/internal/events", json=e, headers=K).json()
    assert r1["incident_id"] == r2["incident_id"] and r2["duplicate"] is True


def test_normal_does_not_create_incident(c):
    r = c.post("/internal/events", json=ev("NORMAL", "person_passing"), headers=K).json()
    assert r["incident_id"] is None


def test_armed_mode_merges_sources_and_escalates(c):
    set_mode(c, "away")
    a = c.post("/internal/events", json=ev("SUSPICIOUS", "night_entry"), headers=K).json()
    b = c.post("/internal/events", json=ev("INTRUDER", "door_open_motion", source="door_back"), headers=K).json()
    assert a["incident_id"] == b["incident_id"] and b["escalated"] is True
    d = c.get(f"/api/v1/incidents/{a['incident_id']}").json()
    assert d["level"] == "INTRUDER" and d["event_count"] == 2


def test_home_mode_keeps_sources_apart(c):
    set_mode(c, "home")
    a = c.post("/internal/events", json=ev("INTRUDER", "fence_cross"), headers=K).json()
    b = c.post("/internal/events", json=ev("INTRUDER", "door_open_motion", source="door_back"), headers=K).json()
    assert a["incident_id"] != b["incident_id"]


def test_level_never_goes_down(c):
    a = c.post("/internal/events", json=ev("INTRUDER", "fence_cross"), headers=K).json()
    b = c.post("/internal/events", json=ev("SUSPICIOUS", "loitering"), headers=K).json()
    assert a["incident_id"] == b["incident_id"] and b["escalated"] is False
    assert c.get(f"/api/v1/incidents/{a['incident_id']}").json()["level"] == "INTRUDER"


def test_fail_safe_is_separate(c):
    a = c.post("/internal/events", json=ev("SUSPICIOUS", "loitering"), headers=K).json()
    b = c.post("/internal/events", json=ev("FAIL_SAFE", "camera_offline"), headers=K).json()
    assert a["incident_id"] != b["incident_id"]
    r = c.post("/internal/events", json=ev("NORMAL", "camera_online"), headers=K).json()
    assert r["incident_id"] == b["incident_id"]
    assert c.get(f"/api/v1/incidents/{b['incident_id']}").json()["status"] == "closed"


def test_bad_bbox_rejected(c):
    assert c.post("/internal/events", json=ev("SUSPICIOUS", "loitering", bbox=[0.5, 0.5, 0.2, 0.9]), headers=K).status_code == 422
    assert c.post("/internal/events", json=ev("SUSPICIOUS", "hacking"), headers=K).status_code == 422


def test_mode_home_needs_pin_and_locks_after_5(c):
    set_mode(c, "away")
    assert c.put("/api/v1/mode", json={"mode": "home"}).status_code == 403  # ไม่ใส่ PIN นับเป็นผิดครั้งที่ 1
    for _ in range(4):  # ผิดครั้งที่ 2–5 → ครั้งที่ 5 ล็อก
        assert set_mode(c, "home", pin="111222").status_code == 403
    assert set_mode(c, "home").status_code == 423  # PIN ถูกก็ยังใช้ไม่ได้ระหว่างล็อก
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).filter_by(username="owner").one()
        u.pin_locked_until = None
        db.commit()
    assert set_mode(c, "home").status_code == 200


def test_arm_without_pin(c):
    set_mode(c, "home")
    assert c.put("/api/v1/mode", json={"mode": "night"}).status_code == 200


def test_siren_and_silence_needs_pin(c):
    r = c.post("/internal/events", json=ev("INTRUDER", "fence_cross", actions=["siren_on"]), headers=K).json()
    assert c.get("/api/v1/status").json()["siren"]["incident_id"] == r["incident_id"]
    assert c.post("/api/v1/alarm/silence", json={}).status_code == 403
    assert c.post("/api/v1/alarm/silence", json={"pin": "246810"}).status_code == 200
    assert c.get("/api/v1/status").json()["siren"] is None


def test_requires_login(c):
    c.post("/api/v1/auth/logout")
    assert c.get("/api/v1/status").status_code == 401
    assert c.post("/api/v1/auth/login", json={"username": "owner", "password": "nope"}).status_code == 401


def test_viewer_cannot_change_mode(c):
    from app.db import SessionLocal
    from app.models import User
    from app.security import hash_secret
    with SessionLocal() as db:
        if not db.query(User).filter_by(username="viewer1").first():
            db.add(User(username="viewer1", display_name="v", role="viewer", password_hash=hash_secret("pw-view-1234")))
            db.commit()
    c.post("/api/v1/auth/logout")
    c.post("/api/v1/auth/login", json={"username": "viewer1", "password": "pw-view-1234"})
    assert c.put("/api/v1/mode", json={"mode": "home", "pin": "246810"}).status_code == 403
    items = c.get("/api/v1/incidents").json()["items"]
    assert all(i["is_test"] for i in items)


def test_notification_fallback_to_telegram(c):
    rt.force_line_fail = True
    try:
        r = c.post("/internal/events", json=ev("INTRUDER", "fence_cross"), headers=K).json()
        for _ in range(30):
            n = c.get(f"/api/v1/incidents/{r['incident_id']}").json()["notifications"]
            if len(n) >= 2:
                break
            time.sleep(0.1)
        assert [x["channel"] for x in n] == ["line", "telegram"] and n[0]["status"] == "failed"
    finally:
        rt.force_line_fail = False


def test_test_scene_goes_to_telegram(c):
    r = c.post("/internal/events", json=ev("INTRUDER", "fence_cross", is_test=True), headers=K).json()
    for _ in range(30):
        n = c.get(f"/api/v1/incidents/{r['incident_id']}").json()["notifications"]
        if n:
            break
        time.sleep(0.1)
    assert n[0]["channel"] == "telegram"


def test_auto_close():
    from app.db import SessionLocal
    from app.grouping import auto_close
    from app.models import Incident
    from app.timeutil import now
    with SessionLocal() as db:
        inc = Incident(source="cam:front", mode="night", max_level="INTRUDER", behavior="fence_cross",
                       started_at=now() - timedelta(minutes=5), last_event_at=now() - timedelta(minutes=5))
        db.add(inc)
        db.commit()
        assert inc.id in auto_close(db, now())
        db.commit()
        assert db.get(Incident, inc.id).status == "closed"


def test_weak_pin():
    from app.security import weak_pin
    assert weak_pin("123456") and weak_pin("000000") and weak_pin("12345") and weak_pin("654321")
    assert weak_pin("246810") is None


def test_resident_disarm_closes_entry_incident(c):
    set_mode(c, "away")
    a = c.post("/internal/events", json=ev("SUSPICIOUS", "loitering"), headers=K).json()  # เรื่องจากกล้อง
    b = c.post("/internal/events", json=ev("SUSPICIOUS", "entry_pending", source="door_back"), headers=K).json()
    assert a["incident_id"] == b["incident_id"]  # away รวมทุกแหล่ง
    set_mode(c, "home")
    r = c.post("/internal/events", json=ev("NORMAL", "resident_disarmed", source="door_back"), headers=K).json()
    assert r["incident_id"] == b["incident_id"]
    d = c.get(f"/api/v1/incidents/{b['incident_id']}").json()
    assert d["status"] == "closed" and d["resolution"] == "known_person"
