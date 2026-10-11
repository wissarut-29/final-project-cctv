"""WebSocket hub: ส่งข้อความแบบ {type, seq, data} ให้ทุกหน้าเว็บที่ล็อกอินอยู่ (สเปก §4)."""
import asyncio
import json

from fastapi import WebSocket


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.seq = 0

    async def add(self, ws: WebSocket):
        self.clients.add(ws)

    def remove(self, ws: WebSocket):
        self.clients.discard(ws)

    async def broadcast(self, type_: str, data: dict):
        self.seq += 1
        msg = json.dumps({"type": type_, "seq": self.seq, "data": data}, ensure_ascii=False, default=str)
        dead = []
        for ws in list(self.clients):
            try:
                await asyncio.wait_for(ws.send_text(msg), timeout=2)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.remove(ws)


hub = Hub()
