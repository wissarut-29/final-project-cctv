"""แผงทดสอบระบบจริง (แยกจากระบบ · ไม่ import โค้ดของ backend)

ใช้ทดสอบ 3 ทาง:
  1. ตู้ควบคุม ESP32   สั่งไซเรนเปิด/ปิดตรง วัดเวลาสั่ง→ack (เกณฑ์ ≤ 2 วิ) ดู heartbeat หยุดส่ง alive เพื่อทดสอบ LINE สำรอง
  2. จำลองโมเดล live.py ส่ง cctv/<cam>/event และ status เหมือนโมเดลจริง ให้ model_bridge ใน Backend รับ
  3. Backend           ตรวจ /healthz และดูว่า Backend ส่ง cctv/mode, aiids/backend/alive, aiids/cmd/siren จริงไหม

รัน (ใช้ venv ของ backend · ต้องมี fastapi, uvicorn, paho-mqtt):
    backend/.venv/Scripts/python tools/testpanel/testpanel.py           # Linux: backend/.venv/bin/python
แล้วเปิด http://127.0.0.1:8090

ค่าตั้งอยู่ใน tools/testpanel/testpanel.env (คัดลอกจาก testpanel.env.example · ไฟล์นี้ไม่เข้า git)
ฟังเฉพาะ 127.0.0.1 เพราะสั่งไซเรนได้ · บนเซิร์ฟเวอร์ให้เปิดผ่าน SSH tunnel:  ssh -L 8090:127.0.0.1:8090 <user>@<server>
"""
import json
import os
import threading
import time
import urllib.request
import uuid
from collections import deque
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

import paho.mqtt.client as mqtt
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

HERE = Path(__file__).resolve().parent
TH = timezone(timedelta(hours=7))


def load_env(path: Path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())


load_env(HERE / "testpanel.env")
CFG = {
    "box_url": os.getenv("TP_MQTT_BOX_URL", ""),       # บัญชี backend: สั่งไซเรน/alive · อ่าน aiids/esp32/# และ cctv/+/event,status
    "model_url": os.getenv("TP_MQTT_MODEL_URL", ""),   # บัญชี cctv_live: ส่ง cctv/<cam>/event,status · อ่าน cctv/mode
    "backend_url": os.getenv("TP_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/"),
    "cam": os.getenv("TP_CAM_ID", "tapo1"),
    "prefix": os.getenv("TP_MODEL_PREFIX", "cctv").strip("/"),
    "port": int(os.getenv("TP_PORT", "8090")),
}

LOG: deque = deque(maxlen=300)
LOCK = threading.Lock()
STATE = {
    "esp32_hb": None, "esp32_hb_at": None, "esp32_status": None,
    "last_ack": None, "last_cmd": None, "ack_ms": None,
    "mode": None, "backend_alive_at": None, "backend_cmd": None,
    "alive_auto": False, "event_seq": 0, "event_id": None,
}


def ts():
    return datetime.now(TH).strftime("%H:%M:%S.%f")[:-3]


def log(direction: str, conn: str, topic: str, payload: str):
    with LOCK:
        LOG.append({"t": ts(), "dir": direction, "conn": conn, "topic": topic, "payload": payload[:600]})


class Conn:
    """การเชื่อมต่อ MQTT หนึ่งบัญชี (ต่อใหม่เองถ้าหลุด)"""

    def __init__(self, name: str, url: str, subs: list[tuple[str, int]]):
        self.name, self.url, self.subs = name, url, subs
        self.connected, self.error = False, "ยังไม่ได้ตั้ง URL" if not url else "กำลังต่อ…"
        self.cl = None
        if url:
            self._start()

    def _start(self):
        u = urlparse(self.url)
        cl = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"aiids-testpanel-{self.name}-{uuid.uuid4().hex[:6]}")
        if u.username:
            cl.username_pw_set(unquote(u.username), unquote(u.password or ""))
        if u.scheme == "mqtts":
            cl.tls_set()
        cl.reconnect_delay_set(1, 10)
        cl.on_connect = self._on_connect
        cl.on_disconnect = self._on_disconnect
        cl.on_message = self._on_message
        self.cl = cl
        port = u.port or (8883 if u.scheme == "mqtts" else 1883)
        try:
            cl.connect_async(u.hostname or "localhost", port, keepalive=20)
            cl.loop_start()
        except Exception as e:  # noqa: BLE001
            self.error = f"ต่อไม่ได้: {e}"

    def _on_connect(self, client, userdata, flags, rc, props=None):
        if rc == 0:
            self.connected, self.error = True, ""
            if self.subs:
                client.subscribe(self.subs)
            log("sys", self.name, "-", "ต่อ broker แล้ว")
        else:
            self.connected, self.error = False, f"broker ปฏิเสธ: {rc} (ตรวจ user/pass)"
            log("sys", self.name, "-", self.error)

    def _on_disconnect(self, client, userdata, flags, rc, props=None):
        if self.connected:
            log("sys", self.name, "-", f"หลุดจาก broker ({rc})")
        self.connected = False
        self.error = f"หลุด ({rc}) กำลังต่อใหม่"

    def _on_message(self, client, userdata, msg):
        try:
            text = msg.payload.decode("utf-8")
        except UnicodeDecodeError:
            text = f"<binary {len(msg.payload)} bytes>"
        log("in", self.name, msg.topic, text)
        on_message(msg.topic, text)

    def publish(self, topic: str, payload: str, qos: int = 1, retain: bool = False):
        if not self.cl or not self.connected:
            raise HTTPException(409, f"การเชื่อมต่อ {self.name} ยังไม่พร้อม: {self.error}")
        info = self.cl.publish(topic, payload, qos=qos, retain=retain)
        log("out", self.name, topic, payload)
        return info


def on_message(topic: str, text: str):
    now = time.time()
    try:
        d = json.loads(text)
    except ValueError:
        d = text
    with LOCK:
        if topic == "aiids/esp32/heartbeat":
            STATE["esp32_hb"], STATE["esp32_hb_at"] = d, now
        elif topic == "aiids/esp32/status":
            STATE["esp32_status"] = d
        elif topic == "aiids/esp32/ack":
            STATE["last_ack"] = d
            c = STATE["last_cmd"]
            if isinstance(d, dict) and c and d.get("cmd_id") == c["cmd_id"] and STATE["ack_ms"] is None:
                STATE["ack_ms"] = int((now - c["sent"]) * 1000)
        elif topic == "aiids/backend/alive":
            STATE["backend_alive_at"] = now
        elif topic == "aiids/cmd/siren":
            if not (isinstance(d, dict) and d.get("source") == "testpanel"):
                STATE["backend_cmd"] = {"at": now, "cmd": d}
        elif topic.endswith("/mode"):
            STATE["mode"] = text


BOX = Conn("box", CFG["box_url"], [("aiids/esp32/#", 1), (f"{CFG['prefix']}/+/event", 1), (f"{CFG['prefix']}/+/status", 1)])
MODEL = Conn("model", CFG["model_url"], [(f"{CFG['prefix']}/mode", 1)])


def alive_loop():
    while True:
        time.sleep(5)
        if STATE["alive_auto"] and BOX.connected:
            try:
                BOX.publish("aiids/backend/alive", json.dumps({"ts": round(time.time(), 3), "source": "testpanel"}), qos=0)
            except HTTPException:
                pass


threading.Thread(target=alive_loop, daemon=True).start()

# ---------------------------------------------------------------- เหตุการณ์จำลองแบบ live.py
SCENARIOS = {
    "delivery": ("normal", "พนักงานส่งพัสดุหรือส่งอาหาร", ["parcel_foodbag"]),
    "passing": ("normal", "บุคคลเดินผ่าน", []),
    "loitering": ("suspicious", "บุคคลเดินวนเวียน", []),
    "face_covered": ("suspicious", "บุคคลสวมหมวกนิรภัยหรือปิดบังใบหน้า", ["masked_face"]),
    "fence_climbing": ("intruder", "บุคคลปีนรั้วหรือข้ามแนวรั้วเข้ามาในบ้าน", []),
}
LEVEL_TH = {"normal": "ปกติ", "suspicious": "น่าสงสัย", "intruder": "ผู้บุกรุก"}


def model_event(state: str, behavior: str, decided_by: str, reason: str = ""):
    level, beh_th, objs = SCENARIOS[behavior]
    with LOCK:
        if state == "start" or not STATE["event_id"]:
            STATE["event_seq"] += 1
            STATE["event_id"] = f"{CFG['cam']}-test-{datetime.now(TH):%Y%m%d-%H%M%S}"
        eid = STATE["event_id"]
    payload = {"cam": CFG["cam"], "event_id": eid, "state": state, "level": level, "level_th": LEVEL_TH[level],
               "behavior": behavior, "behavior_th": beh_th, "decided_by": decided_by, "confidence": 0.9,
               "reason": reason or f"[แผงทดสอบ] {beh_th}", "track_id": 900 + STATE["event_seq"], "persons": 1,
               "objects": objs, "mode": STATE["mode"] or "away", "ts": datetime.now(TH).isoformat(timespec="seconds"),
               "test": True}
    MODEL.publish(f"{CFG['prefix']}/{CFG['cam']}/event", json.dumps(payload, ensure_ascii=False), qos=1)


# ---------------------------------------------------------------- API
app = FastAPI(title="AI-IDS test panel", docs_url=None, redoc_url=None)


class Action(BaseModel):
    name: str
    sec: int | None = None
    behavior: str | None = None
    decided_by: str | None = None
    status: str | None = None
    on: bool | None = None


@app.post("/api/action")
def action(a: Action):
    n = a.name
    if n in ("siren_on", "siren_off"):
        on = n == "siren_on"
        sec = max(1, min(int(a.sec or 3), 30))
        cmd = {"cmd_id": "tp" + uuid.uuid4().hex[:10], "action": "on" if on else "off",
               "issued_at": round(time.time(), 3), "ttl_s": 30, "max_s": sec if on else 0, "source": "testpanel"}
        with LOCK:
            STATE["last_cmd"], STATE["ack_ms"] = {"cmd_id": cmd["cmd_id"], "sent": time.time(), "action": cmd["action"]}, None
        BOX.publish("aiids/cmd/siren", json.dumps(cmd), qos=1)
    elif n == "alive_once":
        BOX.publish("aiids/backend/alive", json.dumps({"ts": round(time.time(), 3), "source": "testpanel"}), qos=0)
    elif n == "alive_auto":
        STATE["alive_auto"] = bool(a.on)
        log("sys", "box", "-", f"ส่ง alive อัตโนมัติทุก 5 วิ: {'เปิด' if a.on else 'ปิด'}")
    elif n == "event":
        if a.behavior not in SCENARIOS:
            raise HTTPException(422, "behavior ไม่รู้จัก")
        model_event("start", a.behavior, a.decided_by or "rule")
    elif n == "vlm_confirm":
        with LOCK:
            last = next((json.loads(x["payload"]) for x in reversed(LOG)
                         if x["dir"] == "out" and x["topic"].endswith("/event")), None)
        if not last:
            raise HTTPException(409, "ยังไม่มีเหตุการณ์ให้ยืนยัน กดส่งเหตุการณ์ก่อน")
        model_event("update", last["behavior"], "VLM", "[แผงทดสอบ] Qwen3-VL ยืนยันพฤติกรรมเดิม")
    elif n == "vlm_deny":
        if not STATE["event_id"]:
            raise HTTPException(409, "ยังไม่มีเหตุการณ์ กดส่งเหตุการณ์ก่อน")
        model_event("update", "loitering", "VLM", "[แผงทดสอบ] Qwen3-VL: ไม่ใช่การบุกรุก แค่ยืนใกล้รั้ว")
    elif n == "clear":
        if not STATE["event_id"]:
            raise HTTPException(409, "ยังไม่มีเหตุการณ์")
        model_event("clear", "passing", "rule")
    elif n == "cam_status":
        if a.status not in ("online", "offline", "camera_lost", "camera_blocked", "vlm_error"):
            raise HTTPException(422, "status ไม่รู้จัก")
        MODEL.publish(f"{CFG['prefix']}/{CFG['cam']}/status", a.status, qos=1, retain=True)
    elif n == "backend_health":
        url = CFG["backend_url"] + "/healthz"
        t0 = time.time()
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                body = r.read(400).decode("utf-8", "replace")
                log("sys", "http", url, f"{r.status} {body} ({int((time.time() - t0) * 1000)} ms)")
        except Exception as e:  # noqa: BLE001
            log("sys", "http", url, f"ต่อไม่ได้: {e}")
    elif n == "clear_log":
        with LOCK:
            LOG.clear()
    else:
        raise HTTPException(422, "คำสั่งไม่รู้จัก")
    return {"ok": True}


@app.get("/api/state")
def state():
    now = time.time()
    with LOCK:
        s = dict(STATE)
        logs = list(LOG)[-150:]
    age = lambda t: None if t is None else round(now - t, 1)  # noqa: E731
    bc = s["backend_cmd"]
    return {
        "cfg": {"backend_url": CFG["backend_url"], "cam": CFG["cam"], "prefix": CFG["prefix"],
                "box_host": urlparse(CFG["box_url"]).hostname, "model_host": urlparse(CFG["model_url"]).hostname},
        "conn": {c.name: {"ok": c.connected, "error": c.error} for c in (BOX, MODEL)},
        "esp32": {"status": s["esp32_status"], "hb": s["esp32_hb"], "hb_age": age(s["esp32_hb_at"])},
        "ack": s["last_ack"], "ack_ms": s["ack_ms"], "last_cmd": s["last_cmd"],
        "backend": {"alive_age": age(s["backend_alive_at"]), "mode": s["mode"],
                    "last_cmd": bc["cmd"] if bc else None, "last_cmd_age": age(bc["at"]) if bc else None},
        "alive_auto": s["alive_auto"], "event_id": s["event_id"], "log": logs,
    }


@app.get("/", response_class=HTMLResponse)
def index():
    return (HERE / "panel.html").read_text(encoding="utf-8")


if __name__ == "__main__":
    print(f"แผงทดสอบ: http://127.0.0.1:{CFG['port']}  (box={CFG['box_url'] and urlparse(CFG['box_url']).hostname}, "
          f"model={CFG['model_url'] and urlparse(CFG['model_url']).hostname}, backend={CFG['backend_url']})")
    uvicorn.run(app, host="127.0.0.1", port=CFG["port"], log_level="warning")
