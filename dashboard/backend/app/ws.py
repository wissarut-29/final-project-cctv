"""WebSocket hub: ส่งข้อความแบบ {type, seq, data} ให้ทุกหน้าเว็บที่ล็อกอินอยู่ (สเปก §4).

viewer เห็นเฉพาะ incident ที่ is_test เหมือนฝั่ง REST · ตรวจ session ซ้ำทุกรอบ status.tick
ถ้า session ถูกถอน/หมดอายุ/ผู้ใช้ถูกปิด จะตัดการเชื่อมต่อทันที
"""
import asyncio
import json

from fastapi import WebSocket

# ข้อความที่ผูกกับ incident ใด incident หนึ่ง (viewer ได้เฉพาะ is_test)
INCIDENT_TYPES = {"incident", "notify"}


def viewer_status(d: dict) -> dict:
    """ตัดส่วนที่ชี้ไปยัง incident จริงออกจาก /status สำหรับ viewer."""
    d = dict(d)
    if d.get("siren"):
        d["siren"] = {**d["siren"], "incident_id": None}
    if d.get("pending"):
        d["pending"] = {**d["pending"], "incident_id": None}
    d["last_detection"] = None
    return d


class Hub:
    def __init__(self):
        self.clients: dict[WebSocket, dict] = {}  # ws -> {"role", "sid"}
        self.seq = 0

    async def add(self, ws: WebSocket, role: str, sid: str):
        self.clients[ws] = {"role": role, "sid": sid}

    def remove(self, ws: WebSocket):
        self.clients.pop(ws, None)

    async def broadcast(self, type_: str, data: dict, is_test: bool | None = None):
        """is_test: ส่งมาเมื่อข้อความเป็นของ incident ใด incident หนึ่ง · None = ไม่มีข้อมูล incident (ส่งได้ทุกคน)."""
        self.seq += 1
        full = json.dumps({"type": type_, "seq": self.seq, "data": data}, ensure_ascii=False, default=str)
        limited = None
        if type_ == "status":
            limited = json.dumps({"type": type_, "seq": self.seq, "data": viewer_status(data)}, ensure_ascii=False, default=str)
        dead = []
        for ws, info in list(self.clients.items()):
            msg = full
            if info["role"] == "viewer":
                if type_ in INCIDENT_TYPES and is_test is False:
                    continue
                msg = limited or full
            try:
                await asyncio.wait_for(ws.send_text(msg), timeout=2)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.remove(ws)

    async def revalidate(self, db):
        """ปิดการเชื่อมต่อที่ session ใช้ไม่ได้แล้ว และอัปเดต role ถ้าเปลี่ยน."""
        from .models import AuthSession, User
        from .timeutil import now
        for ws, info in list(self.clients.items()):
            s = db.get(AuthSession, info["sid"])
            u = db.get(User, s.user_id) if s else None
            if s is None or s.revoked_at is not None or s.expires_at < now() or u is None or not u.active:
                self.remove(ws)
                try:
                    await ws.close(code=4401)
                except Exception:
                    pass
            else:
                info["role"] = u.role


hub = Hub()
