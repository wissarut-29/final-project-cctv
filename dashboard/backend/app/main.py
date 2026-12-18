"""จุดเริ่มต้นของ Backend: API + WebSocket + ส่งหน้าเว็บจาก origin เดียวกัน (สเปก §1.1)."""
import asyncio
import contextlib
from datetime import timezone
import logging
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import models  # noqa: F401  ลงทะเบียนตาราง
from .auth import COOKIE, user_from_token
from .config import settings
from .db import Base, SessionLocal, engine
from .demo import ensure_cameras, ensure_users, router as demo_router, seed_history, virtual_devices
from .routes_config import router as config_router
from .schedule import apply_due
from .grouping import auto_close
from .pipeline_in import push_status, tick_pending
from .routes_api import router as api_router
from .routes_line import router as line_router
from .firmware import internal_router as firmware_internal_router
from .firmware import router as firmware_router
from .media import router as media_router
from .routes_go2rtc import router as go2rtc_router
from .routes_internal import router as internal_router
from .runtime import rt
from .services import build_status, get_setting, set_setting
from .timeutil import iso, now
from .security import token_id
from . import watchdog
from .routes_settings import purge as purge_data, cfg as settings_cfg, router as settings_router
from .timeutil import BKK
from .ws import hub, viewer_status

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("main")


def expire_siren() -> bool:
    """ไซเรนครบเวลา → ล้างสถานะก่อน แล้วค่อยบันทึก · ฐานข้อมูลล่มก็ต้องล้าง ไม่งั้น esp32_link จะสั่งเปิดซ้ำ"""
    s = rt.siren
    if s is None or s.ends_at > now():
        return False
    rt.siren = None
    try:
        with SessionLocal() as db:
            db.add(models.AlarmLog(incident_id=s.incident_id, action="siren_off", source="system"))
            db.commit()
    except Exception:  # noqa: BLE001
        log.exception("ไซเรนดับตามเวลาแล้ว แต่บันทึกลงฐานข้อมูลไม่ได้")
    return True


async def ticker():
    """ทุก 1 วินาที: ไซเรนดับเองครบเวลา · ทุก 5 วินาที: ส่ง status.tick · ทุก 15 วินาที: ปิด incident ที่เงียบ."""
    n, last_minute = 0, None
    while True:
        await asyncio.sleep(1)
        n += 1
        changed = expire_siren()  # ต้องมาก่อนงานที่ใช้ฐานข้อมูล
        try:
            with SessionLocal() as db:
                minute = now().strftime("%Y%m%d%H%M")
                if minute != last_minute:
                    last_minute = minute
                    local = now().replace(tzinfo=timezone.utc).astimezone(BKK)
                    if local.hour == 3 and local.minute == 0 and settings_cfg(db, "retention")["auto_purge"]:
                        purge_data(db)  # ล้างข้อมูลเกินระยะเก็บวันละครั้ง
                    if apply_due(db):  # ถึงเวลาตามตารางโหมด
                        changed = True
                    set_setting(db, "last_alive", iso(now()))  # ใช้คำนวณว่าเครื่องแม่ข่ายหยุดไปนานเท่าไรตอนบูตครั้งถัดไป
                if await tick_pending(db):  # รอ VLM / นับถอยหลังไซเรน 30 วินาที
                    changed = True
                if n % 15 == 0 and watchdog.tick(db):
                    db.commit()
                    await hub.broadcast("watchdog", {"auto": True})
                if n % 15 == 0 and auto_close(db, now()):
                    changed = True
                    await hub.broadcast("incident", {"auto_closed": True})
                db.commit()
                if n % 5 == 0:
                    await hub.revalidate(db)
                if changed or n % 5 == 0:
                    await push_status(db)
        except Exception:  # noqa: BLE001  ฐานข้อมูลสะดุดต้องไม่ทำให้ลูปนี้หยุดถาวร (ไซเรนนับถอยหลัง/ดับเองอยู่ที่นี่)
            log.exception("ticker ทำงานผิดพลาด จะลองใหม่รอบถัดไป")
            last_minute = None   # งานประจำนาที (ตารางเปลี่ยนโหมด) ต้องลองซ้ำ ไม่ข้ามรอบ


def migrate_book_ch1(db):
    """ข้อมูลเก่าก่อนปรับตามเล่มบทที่ 1: โหมดกลางคืน → ไม่อยู่บ้าน (ตาราง, พื้นที่)."""
    from sqlalchemy import select
    from .models import ModeSchedule, Zone
    for r in db.scalars(select(ModeSchedule).where(ModeSchedule.mode == "night")):
        r.mode = "away"
    for z in db.scalars(select(Zone)):
        if "night" in (z.active_modes or []):
            z.active_modes = sorted({"away" if m == "night" else m for m in z.active_modes})
    db.commit()


def downtime_message(db) -> str | None:
    """เล่ม 1.3.2 ข้อ 7: แจ้งเมื่อเครื่องแม่ข่ายกลับมาทำงาน พร้อมบอกว่าหยุดไปนานเท่าไร."""
    from datetime import datetime
    last = get_setting(db, "last_alive")
    if not last:
        return None
    gap = (now() - datetime.fromisoformat(last.rstrip("Z"))).total_seconds()
    if gap < settings.server_down_alert_sec:
        return None
    return (f"[ระบบขัดข้อง] เครื่องแม่ข่ายกลับมาทำงานแล้ว · หยุดไปประมาณ {max(1, round(gap / 60))} นาที"
            " ระหว่างนั้นไม่มีการตรวจจับ")


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        migrate_book_ch1(db)
        ensure_cameras(db)
        if settings.demo_mode:
            ensure_users(db)
            seed_history(db)
        back = downtime_message(db)
    from . import camera, clip
    tasks = [asyncio.create_task(ticker()), asyncio.create_task(camera.run()), asyncio.create_task(clip.run())]
    if back:
        from .notify import notify_system
        tasks.append(asyncio.create_task(notify_system(back)))
    if settings.demo_mode:
        tasks.append(asyncio.create_task(virtual_devices()))
    if settings.mqtt_url:
        from . import esp32_link
        tasks.append(asyncio.create_task(esp32_link.run()))
        if settings.model_bridge:
            from . import model_bridge
            tasks.append(asyncio.create_task(model_bridge.run()))
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="AI-IDS API", version="0.1.0", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "ERROR", "message": str(exc.detail)}
    return JSONResponse({"error": detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    msg = "; ".join(f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors())
    return JSONResponse({"error": {"code": "VALIDATION", "message": msg}}, status_code=422)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Content-Security-Policy",
                            "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                            "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob: http: https:; media-src 'self' blob: http: https:; script-src 'self' 'unsafe-inline'; "
                            "connect-src 'self' ws: wss: http: https:; frame-ancestors 'none'")
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    else:  # ไฟล์หน้าเว็บ: ให้เบราว์เซอร์ถามเซิร์ฟเวอร์ทุกครั้ง (ใช้ ETag) จะได้ไม่ค้างไฟล์ JS เก่าหลังแก้โค้ด
        resp.headers.setdefault("Cache-Control", "no-cache")
    return resp


app.include_router(api_router)
app.include_router(config_router)
app.include_router(internal_router)
app.include_router(demo_router)
app.include_router(settings_router)
app.include_router(line_router)
app.include_router(firmware_router)
app.include_router(firmware_internal_router)
app.include_router(media_router)
app.include_router(go2rtc_router)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    origin, host = ws.headers.get("origin"), ws.headers.get("host")
    if origin and urlparse(origin).netloc != host:
        await ws.close(code=4403)
        return
    with SessionLocal() as db:
        user = user_from_token(db, ws.cookies.get(COOKIE))
        db.commit()
        if user is None:
            await ws.close(code=4401)
            return
        await ws.accept()
        await hub.add(ws, user.role, token_id(ws.cookies.get(COOKIE)))
        st = build_status(db)
        await ws.send_json({"type": "status", "seq": hub.seq, "data": viewer_status(st) if user.role == "viewer" else st})
    try:
        while True:
            await ws.receive_text()  # ping จากหน้าเว็บ
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(ws)


# ต้องลงทะเบียนท้ายสุด: path อื่นที่ไม่ใช่ /api, /internal, /ws ส่งหน้าเว็บ
if (settings.web_dir / "samples").exists():
    app.mount("/samples", StaticFiles(directory=settings.web_dir / "samples"), name="samples")  # ไฟล์ตัวอย่างใช้ทั้งสองหน้าเว็บ
if settings.ui == "react" and (settings.ui_dist / "index.html").exists():
    if settings.web_dir.exists():
        app.mount("/classic", StaticFiles(directory=settings.web_dir, html=True), name="classic")  # หน้าเว็บเดิมไว้เทียบ
    app.mount("/", StaticFiles(directory=settings.ui_dist, html=True), name="web")
elif settings.web_dir.exists():
    app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
