"""เพิ่มกล้องจริงผ่าน go2rtc + ส่งต่อภาพสดให้หน้าเว็บ (11 ธ.ค. 2569) · รายละเอียดดู go2rtc.py

- POST /cameras/discover   ค้นหากล้อง ONVIF ในวงบ้าน (ทาง 3 · ค่าเริ่มต้น)
- POST /cameras/connect    ต่อกล้อง: จากผลค้นหา (onvif) หรือใส่ IP เอง (manual · ทาง 2) · ต้องใส่ PIN
- GET  /go2rtc/status      ชื่อสตรีมที่มีใน go2rtc (ทาง 1: ผู้ดูแลแก้ go2rtc.yaml แล้วเลือกชื่อ)
- GET  /go2rtc/...         ภาพสด MP4 ต่อเนื่อง (หลัก) / HLS (สำรอง) + ภาพนิ่ง (ต้องล็อกอิน · เฉพาะสตรีมของกล้องที่ตั้งไว้)
  HLS ของ go2rtc ท่อนละ 0.5 วิ มีแค่ 2 ท่อน ผ่าน Funnel แล้วตัวเล่นตามไม่ทัน กระตุกย้อนกลับ (ทดสอบ 11 ธ.ค.) → ใช้ stream.mp4 เป็นหลัก
"""
import re
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import go2rtc as g2
from .auth import check_pin, client_ip, current_user, err, require_role
from .db import get_db
from .models import Camera, User
from .routes_config import _create_camera, cam_opts, camera_dict, changed
from .schemas import CameraIn
from .services import audit, get_setting, set_setting

router = APIRouter(prefix="/api/v1")
OWNER = require_role("owner")
PROXY_RE = re.compile(r"^(stream\.mp4|stream\.m3u8|frame\.jpeg|hls/(playlist\.m3u8|segment\.(ts|m4s)|init\.mp4))$")


def _need_go2rtc():
    if not g2.configured():
        raise err(503, "GO2RTC_OFF", "ยังไม่ได้ติดตั้ง go2rtc บนเครื่องแม่ข่าย (ตั้ง GO2RTC_URL)")


async def _streams() -> dict:
    try:
        return await g2.streams()
    except Exception:
        raise err(502, "GO2RTC_DOWN", "ติดต่อ go2rtc ไม่ได้")


@router.get("/go2rtc/status")
async def go2rtc_status(user: User = Depends(OWNER)):
    if not g2.configured():
        return {"configured": False, "streams": []}
    st = await _streams()
    return {"configured": True, "streams": [{"name": k, **v} for k, v in sorted(st.items())]}


@router.post("/cameras/discover")
async def discover(user: User = Depends(OWNER), db: Session = Depends(get_db)):
    _need_go2rtc()
    try:
        r = await g2.discover()
    except g2.CameraError as e:
        raise err(422, "SCAN_FAILED", str(e))
    st = await _streams()
    cams = {c.source_ref or c.key: c for c in db.scalars(select(Camera).where(Camera.source_type == "go2rtc"))}
    by_host = {v["host"]: k for k, v in st.items() if v.get("host")}
    for it in r["items"]:
        s = by_host.get(it["ip"])
        c = cams.get(s) if s else None
        it["used_by"] = {"camera_id": c.id, "name": c.name} if c else ({"stream": s} if s else None)
    return r


class ConnectIn(BaseModel):
    method: Literal["onvif", "manual"]
    camera_id: int | None = None                     # มี = เปลี่ยนแหล่งภาพของกล้องเดิม · ไม่มี = เพิ่มกล้องใหม่
    name: str = Field("", max_length=64)
    location: str | None = Field(None, max_length=128)
    ip: str = Field(..., max_length=64)
    xaddr: str | None = Field(None, max_length=256)  # onvif: จากผลค้นหา
    profile: int = Field(0, ge=0, le=9)               # onvif: ลำดับสตรีม (0 = ภาพชัดสุด)
    port: int = Field(554, ge=1, le=65535)            # manual
    path: str = Field("stream1", max_length=200)      # manual
    username: str = Field("", max_length=64)
    password: str = Field("", max_length=128)
    pin: str | None = None


@router.post("/cameras/connect")
async def connect(body: ConnectIn, request: Request, user: User = Depends(OWNER), db: Session = Depends(get_db)):
    """ต่อกล้องจริง: หาที่อยู่สตรีม → ส่งให้ go2rtc → ลองดึงภาพ → บันทึกกล้องเป็นแหล่งภาพ go2rtc
    รหัสกล้องไปอยู่ใน go2rtc.yaml เท่านั้น · ต้องใส่ PIN เพราะเปลี่ยนแหล่งภาพที่ระบบใช้ตัดสินเหตุ"""
    _need_go2rtc()
    check_pin(db, user, body.pin, request, "camera.connect")
    cam = db.get(Camera, body.camera_id) if body.camera_id is not None else None
    if body.camera_id is not None and cam is None:
        raise err(404, "NOT_FOUND", "ไม่พบกล้องนี้")
    if cam is None and not body.name.strip():
        raise err(422, "NAME_REQUIRED", "ตั้งชื่อกล้องก่อน")
    info = None
    try:
        if body.method == "onvif":
            info = await g2.onvif_info(body.xaddr or f"http://{body.ip}:2020/onvif/device_service", body.username, body.password)
            uri = info["streams"][min(body.profile, len(info["streams"]) - 1)]["uri"]
        else:
            uri = g2.manual_uri(body.ip, body.port, body.path)
        src = g2.rtsp_with_auth(uri, body.username, body.password)
    except g2.CameraError as e:
        raise err(422, "CAMERA_FAILED", str(e))

    if cam is None:      # สร้างกล้องก่อนเพื่อได้ key ที่ไม่ซ้ำ (ยัง flush ไม่ commit · ต่อไม่ได้ = rollback)
        sort = (db.scalar(select(func.max(Camera.sort))) or 0) + 1
        cam = _create_camera(db, CameraIn(name=body.name.strip(), location=(body.location or "").strip() or None,
                                          source_type="go2rtc", source_ref=None, enabled=True), sort)
        cam.source_ref, new = cam.key, True
    else:
        new = False
    stream = cam.key if cam.source_type != "go2rtc" or not cam.source_ref else cam.source_ref
    if not g2.STREAM_RE.fullmatch(stream):
        stream = cam.key
    tmp = f"{stream}_try"[:64]           # ลองที่สตรีมชั่วคราวก่อน ต่อไม่ได้ก็ไม่ทับสตรีมเดิมที่ใช้งานอยู่
    try:
        await g2.put_stream(tmp, src)
        await g2.frame(tmp)
        await g2.put_stream(stream, src)
    except Exception as e:
        db.rollback()
        msg = str(e) if isinstance(e, g2.CameraError) else "ต่อกล้องไม่ได้ (go2rtc)"
        raise err(422, "CAMERA_FAILED", msg)
    finally:
        try:
            await g2.delete_stream(tmp)
        except Exception:
            pass
    cam.source_type, cam.source_ref = "go2rtc", stream
    if body.name.strip() and not new:
        cam.name = body.name.strip()
    meta = {"managed": True, "method": body.method, "host": body.ip}
    if info:
        meta.update(model=info.get("model"), manufacturer=info.get("manufacturer"))
    set_setting(db, f"cam_src:{cam.key}", meta)
    audit(db, user.id, "camera.connect", cam.key, {"method": body.method, "host": body.ip, "new": new}, ip=client_ip(request))
    await changed(db, "cameras")
    return {**camera_dict(cam, None, cam_opts(db, cam.key)), "model": meta.get("model")}


async def forget(db: Session, key: str, stream: str | None):
    """ลบกล้อง → ลบสตรีมใน go2rtc ด้วย เฉพาะที่แดชบอร์ดสร้างเอง (สตรีมที่ผู้ดูแลเขียนใน go2rtc.yaml ไม่แตะ)"""
    meta = get_setting(db, f"cam_src:{key}") or {}
    if meta.get("managed") and g2.configured():
        try:
            await g2.delete_stream(stream or key)
        except Exception:
            pass


@router.get("/go2rtc/{path:path}")
async def proxy(path: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """ส่งต่อภาพสดจาก go2rtc (127.0.0.1) · playlist อ้างไฟล์ hls/... แบบ relative จึงผ่านเส้นทางนี้ต่อเอง"""
    _need_go2rtc()
    if not PROXY_RE.fullmatch(path):
        raise err(404, "NOT_FOUND", "ไม่พบ")
    q = dict(request.query_params)
    if path in ("stream.mp4", "stream.m3u8", "frame.jpeg"):
        src = q.get("src", "")
        ok = db.scalar(select(Camera.id).where(Camera.source_type == "go2rtc", Camera.enabled.is_(True),
                                               func.coalesce(Camera.source_ref, Camera.key) == src))
        if not ok:
            raise err(404, "NOT_FOUND", "ไม่พบสตรีมของกล้องนี้")
        q = {"src": src}
    if path == "stream.mp4":
        return await _stream_mp4(q)
    try:
        async with g2._client(20) as c:
            r = await c.get(f"/api/{path}", params=q)
    except Exception:
        raise err(502, "GO2RTC_DOWN", "ติดต่อ go2rtc ไม่ได้")
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("content-type"),
                    headers={"Cache-Control": "no-store"})


async def _stream_mp4(q: dict):
    """ส่งต่อ fMP4 ไม่มีที่สิ้นสุด · ผู้ชมปิดหน้า → StreamingResponse ยกเลิก generator → ปิดการต่อ go2rtc"""
    c = g2._client(httpx.Timeout(10, read=30))
    try:
        r = await c.send(c.build_request("GET", "/api/stream.mp4", params=q), stream=True)
    except Exception:
        await c.aclose()
        raise err(502, "GO2RTC_DOWN", "ติดต่อ go2rtc ไม่ได้")
    if r.status_code != 200:
        await r.aclose()
        await c.aclose()
        raise err(502, "GO2RTC_STREAM", f"go2rtc เปิดสตรีมไม่ได้ ({r.status_code})")

    async def body():
        try:
            async for chunk in r.aiter_raw():
                yield chunk
        finally:
            await r.aclose()
            await c.aclose()
    return StreamingResponse(body(), media_type="video/mp4", headers={"Cache-Control": "no-store"})
