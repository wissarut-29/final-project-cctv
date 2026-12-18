"""ฐานข้อมูลสะดุดชั่วคราว: งานเบื้องหลังต้องไม่หยุดถาวร และยังสั่งไซเรนตู้ได้ (เจอจริง 18 ธ.ค. 69 ตอนรีสตาร์ท Docker)"""
import asyncio
import json
import os
import tempfile
import time
from datetime import timedelta

import pytest

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/outage.db")

from app import demo, esp32_link, main   # noqa: E402
from app.runtime import Siren, rt        # noqa: E402
from app.timeutil import now             # noqa: E402


class Down:
    """SessionLocal ที่ต่อฐานข้อมูลไม่ได้"""

    def __init__(self):
        self.calls = 0

    def __call__(self):
        self.calls += 1
        raise ConnectionError("db down")


class FakeMqtt:
    def __init__(self):
        self.sent = []

    def publish(self, topic, payload, qos=0):
        self.sent.append((topic, json.loads(payload)))

    def connect_async(self, *a, **k): pass
    def loop_start(self): pass
    def loop_stop(self): pass
    def disconnect(self): pass


async def until(cond, task, sec=5):
    t = time.monotonic()
    while not cond():
        assert not task.done(), "งานเบื้องหลังหยุดทำงาน"
        assert time.monotonic() - t < sec, "รอนานเกินไป"
        await asyncio.sleep(0.02)


async def stop(task):
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    rt.siren, rt.pending, rt.camera_siren = None, None, False
    yield
    rt.siren, rt.pending, rt.camera_siren = None, None, False


def test_ticker_survives_db_outage(monkeypatch):
    down = Down()
    monkeypatch.setattr(main, "SessionLocal", down)

    async def go():
        t = asyncio.create_task(main.ticker())
        await until(lambda: down.calls >= 2, t)
        await stop(t)
    asyncio.run(go())


def test_schedule_is_retried_after_db_outage(monkeypatch):
    """ฐานข้อมูลล่มตรงนาทีที่ต้องเปลี่ยนโหมด → กลับมาแล้วต้องทำรอบนั้น ไม่ข้าม"""
    main.Base.metadata.create_all(main.engine)
    calls = []

    def due(db):
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("db down")
    monkeypatch.setattr(main, "apply_due", due)
    monkeypatch.setattr(main, "now", lambda t=now(): t)   # นาทีเดิมตลอด

    async def go():
        t = asyncio.create_task(main.ticker())
        await until(lambda: len(calls) >= 2, t)
        await stop(t)
    asyncio.run(go())


def test_virtual_devices_survive_db_outage(monkeypatch):
    down = Down()
    monkeypatch.setattr(demo, "SessionLocal", down)

    async def go():
        t = asyncio.create_task(demo.virtual_devices())
        await until(lambda: down.calls >= 1, t)
        await asyncio.sleep(0.05)
        assert not t.done()
        await stop(t)
    asyncio.run(go())


def test_esp32_link_survives_and_still_commands_siren(monkeypatch):
    import app.db
    down, mq = Down(), FakeMqtt()
    monkeypatch.setattr(app.db, "SessionLocal", down)
    monkeypatch.setattr(esp32_link, "_client", lambda url: (mq, "x", 1))
    monkeypatch.setattr(esp32_link, "_volume", 10)

    async def go():
        t = asyncio.create_task(esp32_link.run())
        await until(lambda: mq.sent, t)
        mq.on_message(None, None, type("M", (), {"topic": esp32_link.T_HB, "payload": b'{"siren": false}'}))
        await until(lambda: down.calls >= 1, t)
        rt.siren = Siren(incident_id=None, started_at=now(), ends_at=now() + timedelta(seconds=30))
        await until(lambda: any(x == esp32_link.T_CMD_SIREN for x, _ in mq.sent), t)
        await stop(t)
    asyncio.run(go())
    cmd = next(d for x, d in mq.sent if x == esp32_link.T_CMD_SIREN)
    assert cmd["action"] == "on" and cmd["duty"] == 100   # อ่านระดับเสียงไม่ได้ = ดังเต็ม


def test_saved_volume_uses_last_known_level(monkeypatch):
    import app.db
    monkeypatch.setattr(app.db, "SessionLocal", Down())
    monkeypatch.setattr(esp32_link, "_volume", 4)
    assert esp32_link.saved_volume() == 4


def test_expired_siren_is_cleared_while_db_down(monkeypatch):
    """ฐานข้อมูลล่มแล้วไซเรนหมดเวลา → rt.siren ต้องว่าง ไม่งั้นตัวเชื่อมตู้จะสั่งเปิดซ้ำเรื่อย ๆ"""
    down = Down()
    monkeypatch.setattr(main, "SessionLocal", down)
    rt.siren = Siren(incident_id=None, started_at=now() - timedelta(seconds=180), ends_at=now() - timedelta(seconds=1))

    async def go():
        t = asyncio.create_task(main.ticker())
        await until(lambda: down.calls >= 2, t)
        await stop(t)
    asyncio.run(go())
    assert rt.siren is None


def test_expired_siren_is_cleared_and_logged_when_minute_job_fails(monkeypatch):
    """งานประจำนาทีพลาดทุกรอบ → ไซเรนยังต้องดับตามเวลา และบันทึกได้ถ้าฐานข้อมูลเขียนได้"""
    from app.models import AlarmLog
    main.Base.metadata.create_all(main.engine)

    def due(db):
        raise ConnectionError("db down")
    monkeypatch.setattr(main, "apply_due", due)

    def offs():
        with main.SessionLocal() as db:
            return db.query(AlarmLog).filter_by(action="siren_off", source="system").count()
    before = offs()
    rt.siren = Siren(incident_id=None, started_at=now() - timedelta(seconds=180), ends_at=now() - timedelta(seconds=1))

    async def go():
        t = asyncio.create_task(main.ticker())
        await until(lambda: rt.siren is None, t, sec=3)
        await stop(t)
    asyncio.run(go())
    assert offs() == before + 1
