"""คลิปก่อน/หลังเหตุ: ตัดท่อน 2 วิ → เลือกท่อนคร่อมช่วงเหตุ → ต่อเป็น mp4 + ภาพปก (ใช้ ffmpeg จริงจาก imageio-ffmpeg)"""
import asyncio
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/clip.db")

ff = pytest.importorskip("imageio_ffmpeg").get_ffmpeg_exe()


def duration(p: Path) -> float:
    out = subprocess.run([ff, "-i", str(p)], capture_output=True, text=True).stderr
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out).groups()
    return int(h) * 3600 + int(m) * 60 + float(s)


def test_pick_and_build_clip(monkeypatch):
    from app import clip
    from app.config import settings
    root = Path(tempfile.mkdtemp())
    monkeypatch.setattr(settings, "media_dir", root)
    ring = clip.ring_dir()
    ring.mkdir(parents=True)
    # กล้องปลอม 40 วิ ตัดท่อนละ 2 วิ (keyframe ทุก 1 วิ เหมือนกล้องจริงที่ตั้ง GOP สั้น)
    subprocess.run([ff, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10", "-t", "40",
                    "-c:v", "libx264", "-g", "10", "-f", "segment", "-segment_time", "2", "-reset_timestamps", "1",
                    str(ring / "seg%03d.ts")], check=True)
    segs = sorted(ring.glob("*.ts"))
    assert len(segs) == 20
    t_end = time.time()
    for i, p in enumerate(segs):                       # ท่อนที่ i จบที่ t_end - (19-i)*2
        t = t_end - (len(segs) - 1 - i) * 2
        os.utime(p, (t, t))
    t0 = t_end - 15                                    # เหตุเกิดเมื่อ 15 วิก่อน → [t0-10, t0+10]
    chosen = clip.pick(ring, t0, 10, 10)
    assert 10 <= len(chosen) <= 11
    size = asyncio.run(clip.build(chosen, "a" * 32, thumb_at=10))
    mp4, jpg = root / ("a" * 32 + ".mp4"), root / ("a" * 32 + ".jpg")
    assert size and mp4.exists() and jpg.exists() and jpg.read_bytes()[:2] == b"\xff\xd8"
    assert 19 <= duration(mp4) <= 23
    assert mp4.read_bytes()[4:8] == b"ftyp" and b"moov" in mp4.read_bytes()[:4096]   # faststart: moov อยู่ต้นไฟล์
    clip.prune(ring, keep_s=10)                        # ring buffer ลบท่อนเก่า
    assert len(list(ring.glob("*.ts"))) <= 6


def test_record_cmd_uses_tcp_for_rtsp():
    from app import clip
    cmd = clip.record_cmd("rtsp://u:p@cam/stream1", Path("x"))
    assert cmd[cmd.index("-rtsp_transport") + 1] == "tcp" and "-an" in cmd and cmd[cmd.index("-c") + 1] == "copy"


def test_line_push_has_text_image_video(monkeypatch):
    from app import notify
    from app.config import settings
    sent = []

    class R:
        status_code, text = 200, ""

    class C:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, headers=None, json=None):
            sent.append(json)
            return R()
    monkeypatch.setattr(notify.httpx, "AsyncClient", C)
    monkeypatch.setattr(settings, "line_token", "t")
    monkeypatch.setattr(settings, "line_to", ["U1"])
    from app import models  # noqa: F401  (ลงทะเบียนตาราง)
    from app.db import Base, SessionLocal, engine
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        st, n, _ = asyncio.run(notify._send_line(db, "เหตุ", "https://b/s.jpg", "https://b/c.mp4", "https://b/c.jpg"))
    assert st == "sent" and len(sent) == 1        # push เดียว = 1 ข้อความในโควตา
    assert [m["type"] for m in sent[0]["messages"]] == ["text", "image", "video"]
    assert sent[0]["messages"][2] == {"type": "video", "originalContentUrl": "https://b/c.mp4", "previewImageUrl": "https://b/c.jpg"}
