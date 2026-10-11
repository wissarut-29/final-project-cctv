"""ตัวจำลอง pipeline/ESP32 ส่งข้อมูลผ่าน HTTP /internal/* แบบเดียวกับอุปกรณ์จริง

python simulator/simulate.py 1                 # เล่นฉาก 1
python simulator/simulate.py all               # เล่นทุกฉากต่อกัน
python simulator/simulate.py 2 --url http://127.0.0.1:8000 --key dev-internal-key

ต้องเปิด DEMO_MODE=1 ที่ backend (ฉากใช้ /internal/demo/* เพื่อสลับโหมดและจำลองกล้องหลุด)
"""
import argparse
import asyncio
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.scenarios import SCENES  # noqa: E402


class HttpBus:
    def __init__(self, url: str, key: str):
        self.url, self.key = url.rstrip("/"), key
        self._mode = None

    def _req(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-Api-Key": self.key})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"{}")

    async def _call(self, *a):
        return await asyncio.to_thread(self._req, *a)

    async def event(self, d: dict) -> str:
        r = await self._call("POST", "/internal/events", d)
        print(f"  event {d['level']:<10} {d['behavior']:<18} → incident {r.get('incident_id')}"
              f"{' (ใหม่)' if r.get('created') else ''}{' (ระดับขึ้น)' if r.get('escalated') and not r.get('created') else ''}")
        return d["event_uid"]

    async def vlm(self, uid, text, label, ms):
        await self._call("POST", f"/internal/events/{uid}/vlm", {"vlm_text": text, "vlm_label": label, "vlm_latency_ms": ms})
        print(f"  vlm    {label}")

    async def sensor(self, name, value):
        await self._call("POST", "/internal/sensor", {"name": name, "value": value})
        print(f"  sensor {name} = {value}")

    async def mode(self) -> str:
        return (await self._call("GET", "/internal/config"))["mode"]

    async def set_mode(self, mode):
        await self._call("POST", "/internal/demo/mode", {"mode": mode})

    async def camera_down(self, down: bool):
        await self._call("POST", "/internal/heartbeat", {"component": "cam:front", "status": "down" if down else "ok"})
        await self._call("POST", "/internal/demo/camera", {"down": down})

    def line_fail(self, on: bool):
        self._req("POST", "/internal/demo/line_fail", {"on": on})


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scene", help="1-5 หรือ all")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--key", default="dev-internal-key")
    a = ap.parse_args()
    bus = HttpBus(a.url, a.key)
    ids = list(SCENES) if a.scene == "all" else [int(a.scene)]
    for i in ids:
        name, fn = SCENES[i]
        print(f"ฉาก {i}: {name}")
        await fn(bus)
        await asyncio.sleep(3)


if __name__ == "__main__":
    asyncio.run(main())
