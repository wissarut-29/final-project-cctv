"""ตรวจเสียงไซเรนตู้ผ่านไมค์กล้อง: ใช้ไฟล์เสียงจำลองแทนกล้อง (ffmpeg จริง)
ไซเรนดัง = โทน 1–2 kHz แรง · ไซเรนพัง = เสียงรบกวนเบา ๆ · กล้องไม่มีเสียง = วิดีโอล้วน"""
import asyncio
import os
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path

import pytest

_t = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_t}/siren.db")
ff = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()
D = Path(_t)


def make(name: str, *args: str) -> str:
    p = D / name
    if not p.exists():
        subprocess.run([ff, "-loglevel", "error", "-y", *args, "-t", "4", str(p)], check=True)
    return str(p)


def loud():      # ไซเรนกวาดความถี่ ดังเกือบเต็มสเกล (ไมค์อยู่ใกล้ไซเรน 110 dB)
    return make("siren.mp4", "-f", "lavfi", "-i", "aevalsrc=0.9*sin(2*PI*(1000+500*sin(2*PI*2*t))*t):s=8000",
                "-c:a", "aac")


def quiet():     # เสียงรอบบ้านเบา ๆ ไม่มีไซเรน
    return make("ambient.mp4", "-f", "lavfi", "-i", "anoisesrc=a=0.005:c=pink:r=8000", "-c:a", "aac")


def no_audio():  # กล้องไม่ส่งเสียง
    return make("video.mp4", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=5", "-c:v", "libx264")


@pytest.fixture
def setup(monkeypatch):
    from app import models  # noqa: F401
    from app.config import settings
    from app.db import Base, engine
    from app.runtime import Siren, rt
    from app.timeutil import now
    Base.metadata.create_all(engine)
    monkeypatch.setattr(settings, "siren_audio_check", True)
    monkeypatch.setattr(settings, "siren_audio_min_db", -25.0)
    monkeypatch.setattr(settings, "siren_check_sec", 2.0)
    sent = []

    async def fake_notify(text):
        sent.append(text)
    import app.notify
    monkeypatch.setattr(app.notify, "notify_system", fake_notify)
    t = now()
    rt.siren, rt.camera_siren, rt.siren_sound = Siren(incident_id=None, started_at=t, ends_at=t + timedelta(seconds=30)), False, None
    yield settings, rt, sent
    rt.siren, rt.camera_siren, rt.siren_sound = None, False, None


def run_check(settings, rt, monkeypatch, url):
    from app import siren_check
    monkeypatch.setattr(settings, "camera_rtsp_url", url)
    return asyncio.run(siren_check.verify(rt.siren))


def actions():
    from sqlalchemy import select
    from app.db import SessionLocal
    from app.models import AlarmLog
    with SessionLocal() as db:
        return [a.action for a in db.scalars(select(AlarmLog).order_by(AlarmLog.id.desc()).limit(2))][::-1]


def test_siren_heard_is_ok(setup, monkeypatch):
    settings, rt, sent = setup
    assert run_check(settings, rt, monkeypatch, loud()) == "ok"
    assert rt.siren_sound["mean_db"] > -25 and rt.camera_siren is False and sent == []
    assert actions()[-1] == "siren_sound_ok"


def test_silent_siren_switches_to_camera_siren_and_alerts(setup, monkeypatch):
    settings, rt, sent = setup
    assert run_check(settings, rt, monkeypatch, quiet()) == "quiet"
    assert rt.siren_sound["mean_db"] < -25 and rt.camera_siren is True
    assert len(sent) == 1 and "ไซเรนตู้ควบคุมไม่มีเสียง" in sent[0]
    assert actions() == ["siren_no_sound", "camera_siren_on"]


def test_camera_without_audio_does_nothing(setup, monkeypatch):
    settings, rt, sent = setup
    assert run_check(settings, rt, monkeypatch, no_audio()) == "unknown"
    assert rt.camera_siren is False and sent == [] and actions()[-1] == "siren_sound_na"


def test_unreachable_camera_is_unknown(setup, monkeypatch):
    settings, rt, sent = setup
    assert run_check(settings, rt, monkeypatch, str(D / "missing.mp4")) == "unknown"
    assert rt.camera_siren is False


def test_siren_cancelled_while_listening_is_ignored(setup, monkeypatch):
    from app import siren_check
    settings, rt, sent = setup
    monkeypatch.setattr(settings, "camera_rtsp_url", quiet())
    siren = rt.siren

    async def go():
        task = asyncio.create_task(siren_check.verify(siren))
        await asyncio.sleep(0.1)
        rt.siren = None                       # ผู้ใช้กดยกเลิกระหว่างฟัง
        return await task
    assert asyncio.run(go()) is None and rt.camera_siren is False


def test_disabled_without_camera_url(setup, monkeypatch):
    from app import siren_check
    settings, rt, _ = setup
    monkeypatch.setattr(settings, "camera_rtsp_url", "")
    assert siren_check.enabled() is False and asyncio.run(siren_check.verify(rt.siren)) is None


@pytest.mark.parametrize("ma,result,acts,lines", [
    (310.0, "ok", ["siren_current_ok"], 0),
    (2.0, "none", ["siren_no_current", "camera_siren_on"], 1),        # รีเลย์คลิกแต่ไซเรนเงียบ (เจอจริง 10 ธ.ค.)
    (1900.0, "over", ["siren_overcurrent", "camera_siren_on"], 1),
])
def test_ina219_current_decides_backup_siren(setup, ma, result, acts, lines):
    from app import siren_check
    settings, rt, sent = setup
    d = {"type": "siren_current", "ina": True, "ma": ma, "bus_v": 11.9, "duty": 100, "siren": True}
    assert asyncio.run(siren_check.on_current(d)) == result
    assert rt.siren_current["ma"] == ma and len(sent) == lines and rt.camera_siren is (lines == 1)
    assert actions()[-len(acts):] == acts


def test_current_without_ina_or_after_siren_off_does_nothing(setup):
    from app import siren_check
    settings, rt, sent = setup
    assert asyncio.run(siren_check.on_current({"type": "siren_current", "ina": False, "siren": True})) == "unknown"
    assert asyncio.run(siren_check.on_current({"type": "siren_current", "ina": True, "ma": 0, "siren": False})) is None
    assert rt.camera_siren is False and sent == []


def test_second_failure_same_round_sends_one_line(setup):
    from app import siren_check
    settings, rt, sent = setup
    d = {"type": "siren_current", "ina": True, "ma": 0.0, "duty": 100, "siren": True}
    asyncio.run(siren_check.on_current(d))
    asyncio.run(siren_check.on_current(d))
    assert len(sent) == 1


def test_mic_quiet_at_low_volume_is_not_a_failure(setup, monkeypatch):
    settings, rt, sent = setup
    monkeypatch.setattr(rt, "siren_duty", 60)
    assert run_check(settings, rt, monkeypatch, quiet()) == "unknown"
    assert rt.camera_siren is False and sent == []


def test_current_threshold_scales_with_volume(monkeypatch):
    """เสียงเบา กระแสเฉลี่ยน้อยลงตาม PWM ต้องไม่ฟ้องว่าไซเรนเสีย"""
    from app import siren_check
    from app.config import settings
    monkeypatch.setattr(settings, "siren_min_ma", 40)
    assert siren_check.judge_current(28, 10) == "ok"
    assert siren_check.judge_current(28, 100) == "none"
    assert siren_check.judge_current(-0.1, 10) == "none"
