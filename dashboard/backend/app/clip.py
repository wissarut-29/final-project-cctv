"""คลิปวิดีโอเหตุการณ์: ก่อนเหตุ 10 วิ + หลังเหตุ 10 วิ (ตัดสิน 21 ต.ค. + 6 พ.ย. 69) → แนบ LINE + หน้าเหตุการณ์

ตัวอัด (run): ffmpeg ดึง RTSP กล้อง (CAMERA_RTSP_URL) แบบ stream copy ไม่เข้ารหัสใหม่ ตัดเป็นท่อนละ 2 วิ
ลงโฟลเดอร์ ring แล้วลบท่อนที่เก่ากว่า KEEP_S ทิ้งเรื่อย ๆ (ring buffer บนดิสก์)
เกิดเหตุ (record_incident): รอจนท่อนหลังเหตุครบ แล้วต่อท่อนที่คร่อมช่วง [เหตุ-10, เหตุ+10] เป็น mp4 + ภาพปก jpg
ไม่ตั้ง CAMERA_RTSP_URL = ไม่อัด (LINE ส่งข้อความ + ภาพตามเดิม ไม่รอวิดีโอ)

ffmpeg มาจากแพ็กเกจ imageio-ffmpeg (มีไบนารีในตัว ไม่ต้องลงระบบ) · ตัดเสียงทิ้ง (Tapo ส่งเสียง G.711 ใส่ mp4 แบบ copy ไม่ได้)
ยังไม่ได้ทดสอบกับกล้องจริง: ถ้ากล้องส่ง H.265 มือถือบางรุ่นเล่นไม่ได้ (ยังไม่ได้ตรวจว่า C320WS ส่งอะไร)
"""
import asyncio
import logging
import secrets
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import SessionLocal
from .models import Event, Media
from .runtime import rt
from .timeutil import now

log = logging.getLogger("clip")
SEG_S = 2
KEEP_S = 60
LINE_DEADLINE_S = 14.0     # LINE รอคลิปไม่เกินนี้นับจากรับเหตุ (เกณฑ์เล่ม LINE ≤ 15 วิ) ไม่ทันก็ส่งโดยไม่มีวิดีโอ
_busy: dict[int, asyncio.Task] = {}   # incident_id → งานต่อคลิปที่กำลังทำ (กันอัดซ้ำทุกเหตุย่อย)


def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def enabled() -> bool:
    return bool(settings.camera_rtsp_url)


def ring_dir() -> Path:
    return settings.media_dir / "ring"


def record_cmd(url: str, out: Path) -> list[str]:
    src = ["-rtsp_transport", "tcp", "-i", url] if url.startswith("rtsp") else ["-re", "-i", url]
    return [ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", *src, "-map", "0:v:0", "-an", "-c", "copy",
            "-f", "segment", "-segment_time", str(SEG_S), "-reset_timestamps", "1", "-strftime", "1",
            str(out / "%Y%m%d-%H%M%S.ts")]


def prune(d: Path, keep_s: float = KEEP_S) -> None:
    cut = time.time() - keep_s
    for p in d.glob("*.ts"):
        try:
            if p.stat().st_mtime < cut:
                p.unlink()
        except OSError:
            pass


async def run() -> None:
    """อัดค้างตลอด ffmpeg ตาย (กล้องหลุด) → เริ่มใหม่ใน 5 วิ"""
    if not enabled():
        log.info("ไม่ได้ตั้ง CAMERA_RTSP_URL → ไม่อัดคลิป")
        return
    d = ring_dir()
    d.mkdir(parents=True, exist_ok=True)
    while True:
        proc = await asyncio.create_subprocess_exec(*record_cmd(settings.camera_rtsp_url, d),
                                                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        try:
            while proc.returncode is None:
                prune(d)
                newest = max((p.stat().st_mtime for p in d.glob("*.ts")), default=0)
                live = time.time() - newest < SEG_S * 3
                rt.heartbeats["recorder"] = {"status": "ok" if live else "down", "metrics": {}, "ts": now()}
                try:
                    await asyncio.wait_for(proc.wait(), 2)
                except asyncio.TimeoutError:
                    pass
            err = (await proc.stderr.read()).decode(errors="replace").strip()[-300:]
            log.warning("ตัวอัดคลิปหยุด (code %s) %s → เริ่มใหม่ใน 5 วิ", proc.returncode, err)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        await asyncio.sleep(5)


def pick(d: Path, t0: float, pre: float, post: float) -> list[Path]:
    """ท่อนที่คร่อมช่วง [t0-pre, t0+post] · mtime = เวลาจบท่อน → ท่อนเริ่มประมาณ mtime-SEG_S"""
    out = []
    for p in d.glob("*.ts"):
        end = p.stat().st_mtime
        if end > t0 - pre and end - SEG_S < t0 + post:
            out.append((end, p))
    return [p for _, p in sorted(out)]


async def _run(*args: str) -> bool:
    proc = await asyncio.create_subprocess_exec(ffmpeg(), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args,
                                                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
    _, err = await proc.communicate()
    if proc.returncode:
        log.warning("ffmpeg ล้มเหลว: %s", err.decode(errors="replace").strip()[-300:])
    return proc.returncode == 0


async def build(segs: list[Path], token: str, thumb_at: float) -> int | None:
    """ต่อท่อนเป็น <token>.mp4 (copy, faststart ให้มือถือเล่นได้ก่อนโหลดจบ) + ภาพปก <token>.jpg · คืนขนาดไฟล์"""
    md = settings.media_dir
    lst = md / f"{token}.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in segs), encoding="utf-8")
    mp4, jpg = md / f"{token}.mp4", md / f"{token}.jpg"
    try:
        ok = await _run("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(mp4))
    finally:
        lst.unlink(missing_ok=True)
    if not ok or not mp4.exists():
        return None
    if not await _run("-ss", f"{max(thumb_at, 0):.1f}", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=640:-2", str(jpg)):
        await _run("-i", str(mp4), "-frames:v", "1", "-vf", "scale=640:-2", str(jpg))
    return mp4.stat().st_size


async def make_clip(incident_id: int, event_id: int) -> None:
    pre, post = settings.clip_pre_s, settings.clip_post_s
    with SessionLocal() as db:
        ev = db.get(Event, event_id)
        if ev is None:
            return
        t0 = time.time() - (now() - ev.created_at).total_seconds()     # เวลารับเหตุเป็น epoch (เทียบกับ mtime ท่อน)
    d = ring_dir()
    end_by = t0 + post + SEG_S * 2 + 2
    while time.time() < end_by:                    # รอจนมีท่อนที่จบหลัง t0+post (ท่อนสุดท้ายปิดแล้ว)
        if any(p.stat().st_mtime >= t0 + post for p in d.glob("*.ts")):
            break
        await asyncio.sleep(0.5)
    segs = pick(d, t0, pre, post)
    if not segs:
        log.warning("ไม่มีท่อนวิดีโอช่วงเหตุ incident=%s (ตัวอัดไม่ทำงาน?)", incident_id)
        return
    token = secrets.token_urlsafe(24)
    size = await build(segs, token, thumb_at=t0 - (segs[0].stat().st_mtime - SEG_S))
    if size is None:
        return
    with SessionLocal() as db:
        db.add(Media(incident_id=incident_id, event_id=event_id, kind="clip", token=token, bytes=size, created_at=now()))
        db.commit()
    log.info("คลิป incident=%s %d ท่อน %d KB", incident_id, len(segs), size // 1024)


def record_incident(incident_id: int, event_id: int) -> None:
    """เรียกเมื่อเหตุขึ้นเป็นน่าสงสัย/ผู้บุกรุก · หนึ่งคลิปต่อเหตุ (เหตุย่อยถัดไประหว่างทำ ไม่อัดซ้ำ)"""
    if not enabled():
        return
    t = _busy.get(incident_id)
    if t is not None and not t.done():
        return
    with SessionLocal() as db:
        if db.scalar(select(Media.id).where(Media.incident_id == incident_id, Media.kind == "clip").limit(1)):
            return
    _busy[incident_id] = asyncio.get_running_loop().create_task(make_clip(incident_id, event_id))
    for k in [k for k, v in _busy.items() if v.done()]:
        _busy.pop(k, None)


async def wait_clip(db: Session, incident_id: int, ev: Event) -> Media | None:
    """LINE รอคลิปไม่เกิน LINE_DEADLINE_S นับจากรับเหตุ"""
    if not enabled():
        return None
    deadline = ev.created_at
    while True:
        m = db.scalars(select(Media).where(Media.incident_id == incident_id, Media.kind == "clip").limit(1)).first()
        if m is not None or (now() - deadline).total_seconds() >= LINE_DEADLINE_S:
            return m
        await asyncio.sleep(0.5)
        db.expire_all()
