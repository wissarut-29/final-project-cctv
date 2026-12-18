"""ตัวเชื่อม ESP32: ส่งคำสั่งตาม rt.siren, ส่งซ้ำเมื่อไม่ ack, เลิกส่งเมื่อครบ, แก้สถานะไม่ตรงจาก heartbeat"""
import json
from datetime import timedelta

import pytest

from app.esp32_link import T_CMD_SIREN, SirenSync
from app.runtime import Siren, rt
from app.timeutil import now


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture()
def env():
    sent, clock = [], Clock()
    s = SirenSync(lambda topic, payload, qos: sent.append((topic, json.loads(payload), qos)), clock=clock,
                  ack_timeout=2, max_retry=3)
    rt.siren = None
    yield s, sent, clock
    rt.siren = None


def siren(sec=180):
    t = now()
    rt.siren = Siren(incident_id=None, started_at=t, ends_at=t + timedelta(seconds=sec))


def test_idle_sends_nothing(env):
    s, sent, clock = env
    s.tick()
    assert sent == []


def test_on_then_ack(env):
    s, sent, clock = env
    siren(180)
    s.tick()
    assert len(sent) == 1
    topic, d, qos = sent[0]
    assert topic == T_CMD_SIREN and qos == 1 and d["action"] == "on" and 179 <= d["max_s"] <= 180 and d["ttl_s"] == 30
    s.on_ack({"cmd_id": d["cmd_id"], "ok": True, "siren": True})
    assert s.last_cmd_ms is not None and s.last_cmd_ms >= 0
    clock.t += 10
    s.tick()
    assert len(sent) == 1   # ตรงกันแล้ว ไม่ส่งซ้ำ


def test_retry_same_id_then_give_up(env):
    s, sent, clock = env
    siren()
    s.tick()
    first = sent[0][1]["cmd_id"]
    results = []
    for _ in range(4):
        clock.t += 2.1
        results.append(s.tick())
    assert [m[1]["cmd_id"] for m in sent] == [first, first, first]   # ส่งรวม 3 ครั้ง id เดิม
    assert results.count("noack") == 1 and s.failures == 1
    clock.t += 30
    assert s.tick() is None and len(sent) == 3   # ไม่มีหลักฐานใหม่ ไม่ส่งรัว


def test_off_after_on(env):
    s, sent, clock = env
    siren()
    s.tick()
    s.on_ack({"cmd_id": sent[0][1]["cmd_id"], "ok": True, "siren": True})
    rt.siren = None
    s.tick()
    assert sent[-1][1]["action"] == "off" and sent[-1][1]["cmd_id"] != sent[0][1]["cmd_id"]


def test_change_while_waiting_sends_new(env):
    s, sent, clock = env
    siren()
    s.tick()
    rt.siren = None        # ผู้ใช้ปิดก่อน ESP32 ตอบ
    s.tick()
    assert [m[1]["action"] for m in sent] == ["on", "off"]


def test_heartbeat_mismatch_resends(env):
    s, sent, clock = env
    siren()
    s.tick()
    s.on_ack({"cmd_id": sent[0][1]["cmd_id"], "ok": True, "siren": True})
    clock.t += 3
    s.on_heartbeat({"siren": False})   # ESP32 รีบูต ไซเรนหาย
    s.tick()
    assert len(sent) == 1               # ยังไม่ครบช่วงผ่อนผัน
    clock.t += 4
    s.on_heartbeat({"siren": False})
    s.tick()
    assert len(sent) == 2 and sent[1][1]["action"] == "on"


def test_backend_boot_turns_off_stray_siren(env):
    s, sent, clock = env
    s.on_heartbeat({"siren": True})    # Backend เพิ่งบูต แต่ ESP32 ยังดังจากรอบก่อน
    s.tick()
    assert sent and sent[0][1]["action"] == "off"


def test_ack_for_old_id_ignored(env):
    s, sent, clock = env
    siren()
    s.tick()
    s.on_ack({"cmd_id": "nope", "ok": True, "siren": True})
    assert s.cmd.done_at is None


def test_on_ack_triggers_sound_check_only_for_fresh_successful_on(env):
    """on_ack คืน True ครั้งเดียวเมื่อตู้ยืนยันเปิดไซเรนสำเร็จ → run() สั่งฟังเสียงไซเรนผ่านไมค์กล้อง"""
    s, sent, clock = env
    siren(180)
    s.tick()
    cid = sent[0][1]["cmd_id"]
    assert s.on_ack({"cmd_id": cid, "ok": True, "siren": True}) is True
    assert not s.on_ack({"cmd_id": cid, "ok": True, "siren": True})      # ack ซ้ำ ไม่ตรวจซ้ำ
    rt.siren = None
    s.tick()
    assert not s.on_ack({"cmd_id": sent[-1][1]["cmd_id"], "ok": True, "siren": False})   # ack ปิด ไม่ตรวจ


def test_volume_level_maps_to_pwm_and_is_sent_with_on(env, monkeypatch):
    """ระดับเสียง 1–10 (ไม่มี 0) → duty ในคำสั่ง on · 10 = ดังเต็ม 100% · คำสั่ง off ไม่มี duty"""
    from app import esp32_link
    from app.config import settings
    monkeypatch.setattr(settings, "siren_vol_min_duty", 50)
    assert [esp32_link.volume_duty(v) for v in (1, 5, 10)] == [50, 68, 100]
    assert esp32_link.volume_duty(0) == 50 and esp32_link.volume_duty(99) == 100   # กันค่าหลุดช่วง
    s, sent, clock = env
    s.volume = lambda: 3
    siren()
    s.tick()
    assert sent[0][1]["volume"] == 3 and sent[0][1]["duty"] == 58 and sent[0][1]["pwm_hz"] == settings.siren_pwm_hz and rt.siren_duty == 58
    s.on_ack({"cmd_id": sent[0][1]["cmd_id"], "ok": True, "siren": True})
    rt.siren = None
    s.tick()
    assert sent[-1][1]["action"] == "off" and "duty" not in sent[-1][1]
    rt.siren_duty = 100
