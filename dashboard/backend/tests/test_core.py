"""เทสต์กฎสำคัญ: จัดกลุ่ม incident, idempotency, PIN, สิทธิ์, API key, ปิดอัตโนมัติ, fallback การแจ้งเตือน"""
import os
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone

_tmp = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{_tmp}/test.db", DEMO_MODE="1", INTERNAL_API_KEY="k",
                  DEMO_PASSWORD="pw-test-1234", DEMO_PIN="246810", FW_DIR=f"{_tmp}/fw", MEDIA_DIR=f"{_tmp}/media", OTA_BASE_URL="https://box.test", FW_OTA="1")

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


def wait(fn, sec=4.0):
    end = time.time() + sec
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    return fn()


def notes(c, inc_id):
    return c.get(f"/api/v1/incidents/{inc_id}").json()["notifications"]


def force_deadline(kind):
    from app.timeutil import now
    setattr(rt.pending, kind, now() - timedelta(seconds=1))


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
    a = c.post("/internal/events", json=ev("SUSPICIOUS", "loitering"), headers=K).json()
    b = c.post("/internal/events", json=ev("INTRUDER", "climbing", source="cam:side"), headers=K).json()
    assert a["incident_id"] == b["incident_id"] and b["escalated"] is True
    d = c.get(f"/api/v1/incidents/{a['incident_id']}").json()
    assert d["level"] == "INTRUDER" and d["event_count"] == 2


def test_home_mode_keeps_sources_apart(c):
    set_mode(c, "home")
    a = c.post("/internal/events", json=ev("INTRUDER", "fence_cross"), headers=K).json()
    b = c.post("/internal/events", json=ev("INTRUDER", "climbing", source="cam:side"), headers=K).json()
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
    assert c.put("/api/v1/mode", json={"mode": "away"}).status_code == 200
    assert c.put("/api/v1/mode", json={"mode": "night"}).status_code == 422  # ตัดโหมดกลางคืนตามเล่ม


def test_siren_waits_30s_then_silence_needs_pin(c):
    set_mode(c, "away")
    r = c.post("/internal/events", json=ev("INTRUDER", "fence_cross", actions=["siren_on"]), headers=K).json()
    st = c.get("/api/v1/status").json()
    assert st["siren"] is None and st["spotlight"] is True  # LED ทันที ไซเรนยังไม่ดัง
    left = (datetime.fromisoformat(st["pending"]["siren_deadline"].rstrip("Z")) - datetime.now(timezone.utc).replace(tzinfo=None)).total_seconds()
    assert 25 < left <= 30
    force_deadline("siren_deadline")
    st = wait(lambda: c.get("/api/v1/status").json()["siren"])
    assert st and st["incident_id"] == r["incident_id"]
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


def test_line_failure_is_logged_no_telegram(c):
    set_mode(c, "away")
    rt.force_line_fail = True
    try:
        r = c.post("/internal/events", json=ev("SUSPICIOUS", "loitering"), headers=K).json()
        n = wait(lambda: notes(c, r["incident_id"]))
        assert [x["channel"] for x in n] == ["line"] and n[0]["status"] == "failed"
    finally:
        rt.force_line_fail = False


def test_suspicious_away_notifies_and_lights_led(c):
    set_mode(c, "away")
    r = c.post("/internal/events", json=ev("SUSPICIOUS", "face_covered_in_zone"), headers=K).json()
    assert wait(lambda: notes(c, r["incident_id"]))[0]["channel"] == "line"
    assert c.get("/api/v1/status").json()["spotlight"] is True


def test_suspicious_home_records_only(c):
    set_mode(c, "home")
    r = c.post("/internal/events", json=ev("SUSPICIOUS", "loitering"), headers=K).json()
    time.sleep(0.5)
    assert notes(c, r["incident_id"]) == [] and c.get("/api/v1/status").json()["spotlight"] is False


def test_intruder_home_notifies_only(c):
    set_mode(c, "home")
    r = c.post("/internal/events", json=ev("INTRUDER", "climbing"), headers=K).json()
    st = c.get("/api/v1/status").json()
    assert st["pending"]["siren_deadline"] is None and st["spotlight"] is False   # บทที่ 1 ข้อ 1.3.2 (5)(3): แจ้งเตือนอย่างเดียว
    force_deadline("vlm_deadline")  # VLM ไม่ตอบ
    assert wait(lambda: notes(c, r["incident_id"]))
    assert c.get("/api/v1/status").json()["siren"] is None


def test_vlm_confirm_sends_line_before_siren(c):
    set_mode(c, "away")
    e = ev("INTRUDER", "climbing")
    r = c.post("/internal/events", json=e, headers=K).json()
    assert notes(c, r["incident_id"]) == []  # ยังรอ VLM
    c.post(f"/internal/events/{e['event_uid']}/vlm", json={"vlm_text": "ปีนรั้ว", "vlm_label": "climbing"}, headers=K)
    assert wait(lambda: notes(c, r["incident_id"]))
    st = c.get("/api/v1/status").json()
    assert st["pending"]["vlm_state"] == "confirmed" and st["pending"]["siren_deadline"] and st["siren"] is None


def test_vlm_reject_cancels_siren_and_downgrades(c):
    set_mode(c, "away")
    e = ev("INTRUDER", "fence_cross")
    r = c.post("/internal/events", json=e, headers=K).json()
    c.post(f"/internal/events/{e['event_uid']}/vlm", json={"vlm_text": "ยืนพิงรั้ว", "vlm_label": "leaning_on_fence"}, headers=K)
    d = c.get(f"/api/v1/incidents/{r['incident_id']}").json()
    assert d["level"] == "SUSPICIOUS" and d["behavior"] == "vlm_not_intrusion"
    assert wait(lambda: notes(c, r["incident_id"]))  # ไม่อยู่บ้าน → ส่ง LINE ระดับน่าสงสัย
    assert c.get("/api/v1/status").json()["pending"] is None
    assert any(a["action"] == "siren_cancel" for a in c.get(f"/api/v1/incidents/{r['incident_id']}").json()["alarms"])


def test_cancel_pending_siren_needs_pin(c):
    set_mode(c, "away")
    c.post("/internal/events", json=ev("INTRUDER", "climbing"), headers=K)
    assert c.post("/api/v1/alarm/cancel", json={}).status_code == 403
    assert c.post("/api/v1/alarm/cancel", json={"pin": "246810"}).status_code == 200
    assert (c.get("/api/v1/status").json()["pending"] or {}).get("siren_deadline") is None
    assert c.post("/api/v1/alarm/cancel", json={"pin": "246810"}).status_code == 409


def test_switch_to_home_cancels_pending_siren(c):
    set_mode(c, "away")
    c.post("/internal/events", json=ev("INTRUDER", "climbing"), headers=K)
    set_mode(c, "home")
    assert (c.get("/api/v1/status").json()["pending"] or {}).get("siren_deadline") is None


def test_camera_blocked_is_fail_safe_and_closes(c):
    set_mode(c, "away")
    b = c.post("/internal/events", json=ev("FAIL_SAFE", "camera_blocked"), headers=K).json()
    assert wait(lambda: notes(c, b["incident_id"]))
    assert c.get("/api/v1/status").json()["status"] == "down"  # กล้องถูกบัง = ไม่ได้เฝ้า
    c.post("/internal/events", json=ev("NORMAL", "camera_online"), headers=K)
    assert c.get(f"/api/v1/incidents/{b['incident_id']}").json()["status"] == "closed"


def test_sensor_route_removed(c):
    assert c.post("/internal/sensor", json={"name": "pir_front", "value": "motion"}, headers=K).status_code in (404, 405)
    assert c.post("/internal/events", json=ev("INTRUDER", "door_open_motion", source="door_back"), headers=K).status_code == 422


def test_server_downtime_message():
    from app.db import SessionLocal
    from app.main import downtime_message
    from app.services import set_setting
    from app.timeutil import iso, now
    with SessionLocal() as db:
        set_setting(db, "last_alive", iso(now() - timedelta(minutes=7)))
        db.commit()
        assert "7 นาที" in downtime_message(db)
        set_setting(db, "last_alive", iso(now()))
        db.commit()
        assert downtime_message(db) is None


def test_auto_close():
    from app.db import SessionLocal
    from app.grouping import auto_close
    from app.models import Incident
    from app.timeutil import now
    with SessionLocal() as db:
        inc = Incident(source="cam:front", mode="away", max_level="INTRUDER", behavior="fence_cross",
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


# ---------- กล้อง / พื้นที่ / ค่าการตรวจจับ / ตารางโหมด / ผู้ใช้ ----------
def _front(c):
    return next(x for x in c.get("/api/v1/config").json()["cameras"] if x["key"] == "front")


def test_zones_save_needs_pin_and_bumps_version(c):
    cam = _front(c)
    v0 = c.get("/api/v1/config").json()["version"]
    zones = [{"name": "รั้วใหม่", "kind": "fence_line", "points": [[0.1, 0.7], [0.9, 0.65]], "direction": "both"},
             {"name": "หน้าประตู", "kind": "watch", "points": [[0.5, 0.6], [0.9, 0.6], [0.9, 0.95]], "dwell_sec": 60}]
    assert c.put(f"/api/v1/cameras/{cam['id']}/zones", json={"zones": zones}).status_code == 403
    r = c.put(f"/api/v1/cameras/{cam['id']}/zones", json={"zones": zones, "pin": "246810"})
    assert r.status_code == 200 and r.json()["version"] == v0 + 1
    cfg = c.get("/internal/config", headers=K).json()
    front = next(x for x in cfg["cameras"] if x["key"] == "front")
    assert [z["name"] for z in front["zones"]] == ["รั้วใหม่", "หน้าประตู"] and cfg["version"] == v0 + 1


def test_zone_shape_validation(c):
    cam = _front(c)
    bad = [{"name": "พื้นที่", "kind": "watch", "points": [[0.1, 0.1], [0.2, 0.2]]}]
    assert c.put(f"/api/v1/cameras/{cam['id']}/zones", json={"zones": bad, "pin": "246810"}).status_code == 422
    out = [{"name": "x", "kind": "fence_line", "points": [[0.1, 0.1], [1.2, 0.2]]}]
    assert c.put(f"/api/v1/cameras/{cam['id']}/zones", json={"zones": out, "pin": "246810"}).status_code == 422


def test_camera_add_and_disable_needs_pin(c):
    r = c.post("/api/v1/cameras", json={"name": "Back Yard", "source_type": "demo"}).json()
    assert r["key"].startswith("back")
    body = {"name": "Back Yard", "source_type": "demo", "enabled": False}
    assert c.put(f"/api/v1/cameras/{r['id']}", json=body).status_code == 403
    assert c.put(f"/api/v1/cameras/{r['id']}", json={**body, "pin": "246810"}).json()["enabled"] is False
    url = f"/api/v1/cameras/{r['id']}"
    assert c.request("DELETE", url, params={"pin": "246810"}).status_code == 422  # PIN ใน query ไม่รับแล้ว
    assert c.request("DELETE", url, headers={"X-Pin": "246810"}).status_code == 422
    assert c.request("DELETE", url, json={"pin": "246810"}).status_code == 200


def test_detection_settings(c):
    body = {"dwell_sec_default": 60, "siren_delay_sec": 45, "vlm_timeout_sec": 10, "min_confidence": 0.6, "confirm_frames": 3,
            "siren_max_sec": 120}
    assert c.put("/api/v1/settings/detection", json=body).status_code == 403
    bad = {**body, "vlm_timeout_sec": 20, "siren_delay_sec": 15, "pin": "246810"}  # VLM ต้องตอบก่อนไซเรน
    assert c.put("/api/v1/settings/detection", json=bad).status_code == 422
    assert c.put("/api/v1/settings/detection", json={**body, "pin": "246810"}).json()["siren_delay_sec"] == 45
    set_mode(c, "away")
    c.post("/internal/events", json=ev("INTRUDER", "fence_cross"), headers=K)
    force_deadline("siren_deadline")
    st = wait(lambda: c.get("/api/v1/status").json()["siren"])
    left = (datetime.fromisoformat(st["ends_at"].rstrip("Z")) - datetime.now(timezone.utc).replace(tzinfo=None)).total_seconds()
    assert 100 < left <= 121
    c.post("/api/v1/alarm/silence", json={"pin": "246810"})
    c.put("/api/v1/settings/detection", json={**body, "siren_delay_sec": 30, "siren_max_sec": 180, "pin": "246810"})


def test_schedule_thermostat():
    from app.db import SessionLocal
    from app.models import ModeLog, ModeSchedule
    from app.schedule import apply_due, next_change
    with SessionLocal() as db:
        db.query(ModeSchedule).delete()
        db.add(ModeSchedule(mode="away", days=list(range(7)), start="08:00"))
        db.commit()
        at = datetime(2026, 10, 12, 1, 0, 30)  # 08:00:30 เวลาไทย
        db.add(ModeLog(mode="home", source="user"))
        db.commit()
        assert apply_due(db, at) == "away"
        db.commit()
        assert apply_due(db, at) is None  # โหมดตรงแล้ว ไม่เปลี่ยนซ้ำ
        assert apply_due(db, at + timedelta(minutes=5)) is None  # ไม่บังคับนอกเวลาเริ่ม
        nxt = next_change(db, at)
        assert nxt["mode"] == "away" and nxt["at"].startswith("2026-10-13T01:00")


def test_users_create_member_needs_strong_pin(c):
    body = {"username": "mom", "display_name": "แม่", "role": "member", "password": "pw-mom-12345", "new_pin": "123456", "pin": "246810"}
    assert c.post("/api/v1/users", json=body).status_code == 422
    r = c.post("/api/v1/users", json={**body, "new_pin": "730195"})
    assert r.status_code in (200, 409)


def test_change_password(c):
    assert c.post("/api/v1/auth/password", json={"current": "wrong-pass-1", "new": "new-pass-12345"}).status_code == 403
    assert c.post("/api/v1/auth/password", json={"current": "pw-test-1234", "new": "short"}).status_code == 422
    assert c.post("/api/v1/auth/password", json={"current": "pw-test-1234", "new": "new-pass-12345"}).status_code == 200
    assert c.get("/api/v1/me").status_code == 200  # เครื่องนี้ยังล็อกอินอยู่
    c.post("/api/v1/auth/logout")
    assert c.post("/api/v1/auth/login", json={"username": "owner", "password": "new-pass-12345"}).status_code == 200
    c.post("/api/v1/auth/password", json={"current": "new-pass-12345", "new": "pw-test-1234"})  # คืนค่าให้เทสต์อื่น


def test_no_report_export(c):
    """เล่มกำหนดว่าไม่มีส่งออกรายงาน (PDF/CSV)"""
    assert c.get("/api/v1/reports/export.csv?days=7").status_code == 404


def test_change_pin(c):
    url = "/api/v1/auth/pin"
    assert c.post(url, json={"current": "111111", "new": "730195"}).status_code == 403  # PIN เดิมผิด
    assert c.post(url, json={"current": "246810", "new": "123456"}).status_code == 422  # เรียงต่อกัน
    assert c.post(url, json={"current": "246810", "new": "999999"}).status_code == 422  # ซ้ำกันทั้งหมด
    assert c.post(url, json={"current": "246810", "new": "246810"}).status_code == 422  # ซ้ำ PIN เดิม
    assert c.post(url, json={"current": "246810", "new": "730195"}).status_code == 200
    set_mode(c, "away")
    assert set_mode(c, "home", pin="246810").status_code == 403  # PIN เดิมใช้ไม่ได้แล้ว
    assert set_mode(c, "home", pin="730195").status_code == 200
    # ลืม PIN: ตั้งใหม่ด้วยรหัสผ่านเข้าระบบ
    assert c.post(url, json={"password": "wrong-pass", "new": "514273"}).status_code == 403
    assert c.post(url, json={"password": "pw-test-1234", "new": "123456"}).status_code == 422  # PIN ง่ายยังห้าม
    assert c.post(url, json={"password": "pw-test-1234", "new": "246810"}).status_code == 200  # คืนค่าให้เทสต์อื่น
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:  # ล้างตัวนับ PIN ผิดที่เกิดในเทสต์นี้
        u = db.query(User).filter_by(username="owner").one()
        u.failed_pin_count, u.pin_locked_until = 0, None
        db.commit()


class _FakeWS:
    def __init__(self):
        self.sent, self.closed = [], None

    async def send_text(self, m):
        import json
        self.sent.append(json.loads(m))

    async def close(self, code=1000):
        self.closed = code


def test_ws_viewer_sees_only_test_incidents():
    import asyncio
    from app.ws import Hub
    h, owner, viewer = Hub(), _FakeWS(), _FakeWS()

    async def run():
        await h.add(owner, "owner", "s1")
        await h.add(viewer, "viewer", "s2")
        await h.broadcast("incident", {"id": 1}, is_test=False)
        await h.broadcast("notify", {"incident_id": 1, "text": "x"}, is_test=False)
        await h.broadcast("incident", {"id": 2}, is_test=True)
        await h.broadcast("incident", {"auto_closed": True})
        await h.broadcast("status", {"siren": {"incident_id": 1, "ends_at": "t"}, "pending": None,
                                     "last_detection": {"incident_id": 1}})
    asyncio.run(run())
    assert [m["type"] for m in owner.sent] == ["incident", "notify", "incident", "incident", "status"]
    assert [m["data"].get("id") for m in viewer.sent[:2]] == [2, None]
    st = viewer.sent[-1]["data"]
    assert st["siren"]["incident_id"] is None and st["last_detection"] is None
    assert owner.sent[-1]["data"]["siren"]["incident_id"] == 1


def test_ws_closes_revoked_session(c):
    import asyncio
    from app.db import SessionLocal
    from app.models import AuthSession
    from app.timeutil import now
    from app.ws import Hub
    with SessionLocal() as db:
        s = db.query(AuthSession).filter(AuthSession.revoked_at.is_(None)).first()
        h, ws = Hub(), _FakeWS()
        asyncio.run(h.add(ws, "owner", s.id))
        asyncio.run(h.revalidate(db))
        assert ws in h.clients and ws.closed is None
        s.revoked_at = now()
        db.commit()
        asyncio.run(h.revalidate(db))
        assert ws not in h.clients and ws.closed == 4401


def test_viewer_status_hides_incident_links(c):
    test_viewer_cannot_change_mode(c)  # ล็อกอินเป็น viewer1
    st = c.get("/api/v1/status").json()
    assert st["last_detection"] is None


def test_camera_url_sources_validation(c):
    base = {"name": "URL Cam", "enabled": True}
    ok = c.post("/api/v1/cameras", json={**base, "source_type": "image_url", "source_ref": "http://192.168.1.20/snap.jpg"})
    assert ok.status_code == 200 and ok.json()["opts"]["stale_sec"] == 30
    assert ok.json()["source_type"] == "url"  # ชนิดเดิม image_url ถูกรวมเป็น url
    for bad in ["rtsp://192.168.1.20/stream1", "http://admin:pw@192.168.1.20/snap.jpg", "javascript:alert(1)", ""]:
        assert c.post("/api/v1/cameras", json={**base, "source_type": "url", "source_ref": bad}).status_code == 422
    hls = c.post("/api/v1/cameras", json={**base, "source_type": "url", "source_ref": "https://example.com/live/index.m3u8"})
    assert hls.status_code == 200
    c.request("DELETE", f"/api/v1/cameras/{hls.json()['id']}", json={"pin": "246810"})
    assert c.post("/api/v1/cameras", json={**base, "source_type": "go2rtc", "source_ref": "http://x/y"}).status_code == 422
    c.request("DELETE", f"/api/v1/cameras/{ok.json()['id']}", json={"pin": "246810"})


def test_cameras_bulk_save_one_pin(c):
    cams = c.get("/api/v1/config").json()["cameras"]
    items = [{"id": x["id"], "name": x["name"], "location": x["location"], "source_type": x["source_type"],
              "source_ref": x["source_ref"], "enabled": x["enabled"], "opts": x["opts"]} for x in cams]
    items[0]["opts"] = {**items[0]["opts"], "infer_fps": 8}
    new = {"id": None, "name": "Porch", "source_type": "video_url", "source_ref": "https://example.com/a.mp4", "enabled": True}
    r = c.put("/api/v1/cameras", json={"cameras": items + [new]})
    assert r.status_code == 200
    got = r.json()["cameras"]
    assert got[0]["opts"]["infer_fps"] == 8 and any(x["name"] == "Porch" for x in got)
    # ปิดกล้องในชุดต้องใส่ PIN
    porch = next(x for x in got if x["name"] == "Porch")
    off = [{**{k: porch[k] for k in ("id", "name", "source_type", "source_ref")}, "enabled": False}]
    assert c.put("/api/v1/cameras", json={"cameras": off}).status_code == 403
    assert c.put("/api/v1/cameras", json={"cameras": off, "pin": "246810"}).status_code == 200
    c.request("DELETE", f"/api/v1/cameras/{porch['id']}", json={"pin": "246810"})


def test_watchdog_auto_restart_and_limit(c):
    from datetime import timedelta as td
    from app import watchdog as wd
    from app.db import SessionLocal
    from app.models import WatchdogLog
    from app.timeutil import now
    with SessionLocal() as db:
        db.query(WatchdogLog).delete(); db.commit()
        wd._bad_since.clear()
        rt.heartbeats["esp32"] = {"status": "ok", "metrics": {}, "ts": now() - td(seconds=500)}  # เงียบมา 500 วินาที
        made = wd.tick(db); db.commit()
        assert [m.component for m in made] == ["esp32"] and made[0].status == "simulated"
        for _ in range(5):  # ยังเงียบต่อ → รีสตาร์ทซ้ำได้ไม่เกิน max_per_hour (3) แล้วบันทึกว่าหยุด 1 ครั้ง
            wd._bad_since["esp32"] = now() - td(seconds=500)
            wd.tick(db); db.commit()
        rows = db.query(WatchdogLog).filter_by(component="esp32").all()
        assert sum(r.status == "simulated" for r in rows) == 3 and sum(r.status == "skipped_limit" for r in rows) == 1
        rt.heartbeats.pop("esp32", None)


def test_watchdog_api_pin_rules(c):
    cfg = c.get("/api/v1/watchdog").json()["config"]
    body = {k: cfg[k] for k in ("enabled", "after_sec", "max_per_hour", "targets")}
    assert c.put("/api/v1/watchdog", json={**body, "after_sec": 180}).status_code == 200  # ไม่ได้ลดการป้องกัน ไม่ต้องใส่ PIN
    assert c.put("/api/v1/watchdog", json={**body, "enabled": False}).status_code == 403
    assert c.put("/api/v1/watchdog", json={**body, "enabled": False, "pin": "246810"}).json()["config"]["enabled"] is False
    c.put("/api/v1/watchdog", json={**body, "pin": "246810"})
    assert c.post("/api/v1/watchdog/restart", json={"component": "pipeline"}).status_code == 403
    assert c.post("/api/v1/watchdog/restart", json={"component": "nope", "pin": "246810"}).status_code == 404
    r = c.post("/api/v1/watchdog/restart", json={"component": "pipeline", "pin": "246810"}).json()
    assert r["kind"] == "manual" and r["status"] == "simulated"
    a = c.get("/api/v1/audit?group=watchdog").json()["items"]
    assert a[0]["action"] == "watchdog.restart" and a[0]["user"]


def test_audit_owner_only_and_paging(c):
    first = c.get("/api/v1/audit?limit=2").json()
    assert len(first["items"]) <= 2
    if first["has_more"]:
        nxt = c.get(f"/api/v1/audit?limit=2&before={first['items'][-1]['id']}").json()
        assert all(i["id"] < first["items"][-1]["id"] for i in nxt["items"])
    test_viewer_cannot_change_mode(c)  # ล็อกอินเป็น viewer
    assert c.get("/api/v1/audit").status_code == 403 and c.get("/api/v1/watchdog").status_code == 403


def test_sample_filename_rules(c):
    base = {"name": "Sample Cam", "source_type": "sample", "enabled": True}
    ok = c.post("/api/v1/cameras", json={**base, "source_ref": "5-จิต4.jpeg"})
    assert ok.status_code == 200
    for bad in ["../app/main.py", "a/b.mp4", ".env", "a\b.mp4"]:
        assert c.post("/api/v1/cameras", json={**base, "source_ref": bad}).status_code == 422
    c.request("DELETE", f"/api/v1/cameras/{ok.json()['id']}", json={"pin": "246810"})


def test_demo_reset_to_zero_persists(c):
    r = c.post("/api/v1/demo/reset?seed=false").json()
    assert r["seed"] is False and c.get("/api/v1/status").json()["today"]["incidents"] == 0
    from app.db import SessionLocal
    from app.demo import seed_history
    with SessionLocal() as db:
        seed_history(db)  # จำลองรีสตาร์ท: ต้องไม่ใส่ข้อมูลตัวอย่างกลับมา
    assert c.get("/api/v1/status").json()["today"]["incidents"] == 0
    assert c.get("/api/v1/demo/scenes").json()["seed"] is False
    assert c.post("/api/v1/demo/reset?seed=true").json()["seed"] is True
    assert c.get("/api/v1/status").json()["today"]["incidents"] > 0


def test_demo_accounts_hidden_unless_asked(c):
    from app.config import settings
    anon = TestClient(app)
    assert anon.get("/api/v1/demo/accounts").json()["items"] == []  # ค่าเริ่มต้น DEMO_SHOW_ACCOUNTS=0 → ไม่เปิดเผย
    settings.demo_show_accounts = True
    try:
        assert anon.get("/api/v1/demo/accounts").json()["items"][0]["username"] == "owner"
    finally:
        settings.demo_show_accounts = False


def test_demo_secrets_random_when_unset(tmp_path):
    """repo เป็น public: ไม่ตั้ง DEMO_PASSWORD/DEMO_PIN = สุ่มใหม่ ไม่ใช้รหัสตั้งต้น"""
    from app.config import settings
    from app.demo import demo_secrets
    from app.security import weak_pin
    old = settings.demo_password, settings.demo_pin, settings.fw_dir
    settings.demo_password, settings.demo_pin, settings.fw_dir = "", "", tmp_path / "fw"
    try:
        pw, pin = demo_secrets()
        assert len(pw) >= 12 and weak_pin(pin) is None and pw != "demo1234"
        assert pin in (tmp_path / "demo_accounts.txt").read_text(encoding="utf-8")
    finally:
        settings.demo_password, settings.demo_pin, settings.fw_dir = old


def test_esp32_commands_and_settings(c):
    s = c.get("/api/v1/esp32").json()
    assert s["config"]["siren_test_sec"] == 3
    assert c.post("/api/v1/esp32/test", json={"target": "siren"}).status_code == 403  # ไม่มี PIN
    r = c.post("/api/v1/esp32/test", json={"target": "siren", "pin": "246810"}).json()
    assert r["siren"]["test"] is True and c.get("/api/v1/status").json()["siren"] is not None
    assert c.post("/api/v1/esp32/test", json={"target": "all_off"}).json()["siren"] is None
    r = c.put("/api/v1/settings/esp32", json={**s["config"], "spotlight_on_sec": 60}).json()
    assert r["config"]["spotlight_on_sec"] == 60
    assert c.put("/api/v1/settings/esp32", json={**s["config"], "mqtt_broker": "http://x"}).status_code == 422


def test_notify_test_and_prefs(c):
    r = c.post("/api/v1/settings/notify/test", json={"channel": "line"}).json()
    assert r["status"] == "dry_run"
    p = c.put("/api/v1/settings/notify_prefs", json={"cooldown_sec": 120, "quiet_test": False}).json()
    assert p["cooldown_sec"] == 120


def test_retention_and_purge(c):
    st = c.get("/api/v1/data/stats").json()
    r = st["retention"]
    assert c.put("/api/v1/settings/retention", json={**r, "incidents_days": 30}).status_code == 403  # ลดระยะเก็บต้องใส่ PIN
    assert c.put("/api/v1/settings/retention", json={**r, "incidents_days": 30, "pin": "246810"}).status_code == 200
    c.put("/api/v1/settings/retention", json={**r, "pin": "246810"})
    assert c.post("/api/v1/data/purge", json={"scope": "test"}).status_code == 403
    out = c.post("/api/v1/data/purge", json={"scope": "test", "pin": "246810"}).json()
    assert out["stats"]["counts"]["test_incidents"] == 0
    c.post("/api/v1/demo/reset?seed=true")


def test_detection_extended_fields(c):
    d = c.get("/api/v1/settings/detection").json()
    assert d["model"] == "yolo11m"
    assert d["classes"] == ["person", "helmet", "face_covered", "delivery_item", "motorcycle"]  # 5 ประเภทตามเล่ม
    r = c.put("/api/v1/settings/detection", json={**d, "iou": 0.5, "classes": ["person", "helmet"], "pin": "246810"}).json()
    assert r["iou"] == 0.5 and r["classes"] == ["person", "helmet"]
    assert c.put("/api/v1/settings/detection", json={**d, "classes": ["helmet"], "pin": "246810"}).status_code == 422
    assert c.get("/internal/config", headers=K).json()["object_classes"]["motorcycle"] == "รถจักรยานยนต์"
    c.put("/api/v1/settings/detection", json={**d, "pin": "246810"})


def test_esp32_firmware_pull_ota(c):
    """อัปโหลด .bin (ตรวจเครื่องหมาย) → สั่งติดตั้งทาง MQTT → ลิงก์ใช้ครั้งเดียว → ตู้รายงานผล"""
    import hashlib
    import json as js
    from app import firmware
    from app.timeutil import now
    bad = bytes([0xE9]) + b"\x00" * 100                          # ESP32 แต่ไม่ใช่เฟิร์มแวร์ตู้
    good = bytes([0xE9]) + b"\x00" * 100 + b"AIIDS_FW=1.3.0\x00" + b"\x01" * 50
    up = lambda data, pin="246810": c.post("/api/v1/esp32/firmware", content=data,
                                           headers={"Content-Type": "application/octet-stream", "X-PIN": pin})
    assert up(good, pin="000000").status_code == 403
    assert up(b"hello").status_code == 400
    assert up(bad).status_code == 400
    r = up(good).json()
    assert r["stored"]["version"] == "1.3.0" and r["stored"]["sha256"] == hashlib.sha256(good).hexdigest()

    sent = []
    firmware.publish = lambda t, p, q: sent.append((t, js.loads(p)))
    rt.heartbeats["esp32"] = {"status": "ok", "metrics": {"fw": "1.2.1"}, "ts": now()}
    try:
        assert c.post("/api/v1/esp32/firmware/install", json={"pin": "000000"}).status_code == 403
        j = c.post("/api/v1/esp32/firmware/install", json={"pin": "246810"}).json()["job"]
        assert j["state"] == "sent" and j["version"] == "1.3.0"
        topic, cmd = sent[-1]
        assert topic == "aiids/cmd/ota" and cmd["sha256"] == hashlib.sha256(good).hexdigest() and cmd["size"] == len(good)
        assert cmd["url"].startswith("https://box.test/fw/")
        assert c.post("/api/v1/esp32/firmware/install", json={"pin": "246810"}).status_code == 409   # กำลังอัปเดต
        path = cmd["url"][len("https://box.test"):]
        assert c.get("/fw/wrong.bin").status_code == 404
        assert c.get(path).content == good
        assert c.get(path).status_code == 404                                   # ใช้ได้ครั้งเดียว
        firmware.on_report({"cmd_id": "other", "state": "fail"})                # cmd_id ไม่ตรง ไม่สน
        firmware.on_report({"cmd_id": cmd["cmd_id"], "state": "downloading", "pct": 40})
        assert c.get("/api/v1/esp32/firmware").json()["job"]["pct"] == 40
        firmware.on_report({"cmd_id": cmd["cmd_id"], "state": "fail", "reason": "sha256"})
        assert c.get("/api/v1/esp32/firmware").json()["job"]["state"] == "fail"
        # ไซเรนดังอยู่ → ห้ามสั่งอัปเดต
        c.post("/api/v1/esp32/test", json={"target": "siren", "pin": "246810"})
        assert c.post("/api/v1/esp32/firmware/install", json={"pin": "246810"}).json()["error"]["code"] == "SIREN_ACTIVE"
    finally:
        firmware.publish = None
        c.post("/api/v1/esp32/test", json={"target": "all_off"})


def test_camera_light_and_backup_siren():
    """camera.py: ไฟ LED ตาม rt.spotlight_until · ไซเรนกล้องสำรองเฉพาะตอนตู้ไม่ตอบ · คืนค่า alarm เดิมของกล้อง"""
    from datetime import timedelta as td
    from app import camera
    from app.runtime import Siren
    from app.timeutil import now

    class Fake:                                              # ตามกล้องจริง C320WS fw 1.6.6
        def __init__(self, alarm="off", motion="off"):
            self.alarm, self.motion, self.lamp, self.fail, self.toggles = alarm, motion, 0, False, 0
        def getAlarm(self):
            return {"enabled": self.alarm, "alarm_mode": ["light", "sound"], "alarm_type": "0"}
        def executeFunction(self, method, params):
            if self.fail:
                raise RuntimeError("UNSUPPORTED_METHOD")
            assert method == "setAlertConfig"
            self.alarm = params["msg_alarm"]["chn1_msg_alarm_info"]["enabled"]
        def getMotionDetection(self):
            return {"enabled": self.motion}
        def setMotionDetection(self, on):
            self.motion = "on" if on else "off"
        def getWhitelampStatus(self):
            return {"status": self.lamp, "rest_time": 30 if self.lamp else 0}
        def reverseWhitelampStatus(self):
            self.lamp = 0 if self.lamp == 1 else 1
            self.toggles += 1

    rt.siren, rt.spotlight_until, rt.camera_siren = None, None, False
    assert camera.wanted() == (False, False)
    rt.spotlight_until = now() + td(seconds=60)
    assert camera.wanted() == (True, False)
    rt.camera_siren = True                                   # ไม่มีไซเรน → ล้างธงสำรองเอง
    assert camera.wanted() == (True, False) and rt.camera_siren is False
    rt.siren, rt.camera_siren = Siren(incident_id=None, started_at=now(), ends_at=now() + td(seconds=30)), True
    assert camera.wanted() == (True, True)
    rt.siren, rt.spotlight_until, rt.camera_siren = None, None, False

    f = Fake(alarm="on")                                     # เสียงเตือนค้างจากรอบก่อน → คำสั่งแรกต้องปิด
    ctl = camera.TapoCtl(factory=lambda: f)
    ctl.apply(True, False)
    assert (f.alarm, f.lamp, f.toggles) == ("off", 1, 1)
    ctl.apply(True, False)                                   # ไฟยังติด → ไม่สลับซ้ำ
    assert f.toggles == 1
    f.lamp = 0                                               # กล้องดับเองหลัง 30 วิ → สั่งซ้ำแล้วติดใหม่
    ctl.apply(True, False)
    assert f.lamp == 1
    ctl.apply(True, True)                                    # ไซเรนสำรอง: เสียงเตือนในกล้อง + ตรวจจับความเคลื่อนไหว
    assert (f.alarm, f.motion, f.lamp) == ("on", "on", 1)
    f.lamp = 2                                               # กล้องกะพริบไฟเตือนเอง → ห้ามสลับไฟ
    n = f.toggles
    ctl.apply(True, True)
    ctl.apply(False, False)                                  # หยุด + คืนค่าเดิม
    assert (f.alarm, f.motion, f.toggles) == ("off", "off", n)

    g = Fake(motion="on")                                    # ผู้ใช้เปิดตรวจจับไว้เอง → คืนเป็นเปิด
    ctl2 = camera.TapoCtl(factory=lambda: g)
    g.fail = True                                            # สั่งไซเรนไม่ได้ → แจ้ง error แต่ไฟต้องติด
    with pytest.raises(RuntimeError):
        ctl2.apply(True, True)
    assert g.lamp == 1 and not ctl2.armed
    g.fail = False                                           # รอบถัดไปลองใหม่แล้วสำเร็จ
    ctl2.apply(True, True)
    assert g.alarm == "on"
    ctl2.apply(False, False)
    assert (g.alarm, g.motion, g.lamp) == ("off", "on", 0)


def test_camera_alarm_never_left_on(monkeypatch):
    """เริ่มโปรแกรม = ปิดเสียงเตือนที่ค้างในกล้อง · หยุดโปรแกรมระหว่างไซเรนดัง = ปิดก่อนออก"""
    import asyncio
    from datetime import timedelta as td
    from app import camera
    from app.config import settings
    from app.runtime import Siren
    from app.timeutil import now

    calls = []

    class Ctl:
        armed = False
        def apply(self, light, siren):
            self.armed = siren
            calls.append((light, siren))

    async def go():
        ev = asyncio.create_task(camera.run(Ctl()))
        while not calls:
            await asyncio.sleep(0.01)
        rt.siren, rt.camera_siren = Siren(incident_id=None, started_at=now(), ends_at=now() + td(seconds=30)), True
        while len(calls) < 2:
            await asyncio.sleep(0.01)
        ev.cancel()
        with pytest.raises(asyncio.CancelledError):
            await ev

    monkeypatch.setattr(settings, "tapo_host", "cam.test")
    rt.siren, rt.spotlight_until, rt.camera_siren = None, None, False
    try:
        asyncio.run(asyncio.wait_for(go(), 10))
    finally:
        rt.siren, rt.camera_siren = None, False
        rt.heartbeats.pop("tapo", None)
    assert calls == [(False, False), (False, True), (False, False)]


def test_internal_fw_upload_needs_api_key(c):
    """ผู้ดูแลส่งเฟิร์มแวร์ผ่าน /internal ด้วย API key (ใช้เฉพาะช่วงทดสอบ)"""
    good = bytes([0xE9]) + b"\x00" * 100 + b"AIIDS_FW=1.4.1\x00" + b"\x01" * 50
    hdr = {"Content-Type": "application/octet-stream"}
    assert c.post("/internal/esp32/firmware", content=good, headers=hdr).status_code == 401
    r = c.post("/internal/esp32/firmware", content=good, headers={**hdr, **K})
    assert r.status_code == 200 and r.json()["stored"]["version"] == "1.4.1"
    assert c.get("/internal/esp32/firmware", headers=K).json()["stored"]["version"] == "1.4.1"


def test_fw_ota_off_hides_all_firmware_routes(c):
    """FW_OTA=0 (ค่าเริ่มต้น · ติดตั้งจริง) = ปิดอัปเดตเฟิร์มแวร์จากแดชบอร์ดและ /internal ทั้งชุด"""
    from app.config import settings
    settings.fw_ota = False
    try:
        assert c.get("/api/v1/esp32/firmware").status_code == 404
        assert c.post("/api/v1/esp32/firmware/install", json={"pin": "246810"}).status_code == 404
        assert c.get("/internal/esp32/firmware", headers=K).status_code == 404
        assert c.get("/fw/abc.bin").status_code == 404
    finally:
        settings.fw_ota = True
