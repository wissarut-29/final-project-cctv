"""
โหมดรันสด: กล้อง (RTSP) -> YOLO + ByteTrack + Qwen3-VL -> ส่งเหตุการณ์ทาง MQTT ให้ระบบหลังบ้าน

    python src/live.py                          # อ่านค่าทั้งหมดจาก .env (ดู .env.example)
    python src/live.py --source data/videos/hmdb51/hmdb51/climb/climb_074.avi --show   # ทดสอบกับไฟล์วิดีโอ

ใช้ตรรกะชุดเดียวกับ src/pipeline.py (Track, กฎ, prompt ของ Qwen3-VL) ต่างกันที่
- อ่านภาพจากกล้องใน thread แยก เก็บไว้แค่ภาพล่าสุด (ประมวลผลไม่ทันก็ข้ามเฟรม ภาพไม่ล่าช้าสะสม)
  สัญญาณหลุดจะต่อใหม่เอง ไฟล์วิดีโอจะถูกเล่นตามความเร็วจริงเหมือนเป็นกล้อง
- เรียก Qwen3-VL เฉพาะคนที่ผลจากกฎยังไม่แน่ชัด (บทที่ 1 หัวข้อ 1.1, ดู RULE_CERTAIN)
  ส่วน src/pipeline.py ที่ใช้ทดลองเรียกกับทุกคน เพื่อวัดความแม่นของ VLM เอง
- เรียก Qwen3-VL ใน thread แยก YOLO ทำงานต่อได้ระหว่างรอผล
- Qwen3-VL ล้มเหลวจะไม่หยุดระบบ (ระบบเฝ้าบ้านต้องทำงานต่อ) แต่ใช้กฎแทน แจ้งใน log, status
  และทุกเหตุการณ์มี decided_by บอกว่าตัดสินด้วย VLM หรือกฎ
- ยืนยันระดับเหตุการณ์ก่อนแจ้ง (ต้องเจอติดกันหลายเฟรม) และไม่แจ้งซ้ำรัว ๆ

MQTT topic (prefix ตั้งได้ด้วย MQTT_PREFIX ค่าเริ่มต้น cctv):
    cctv/<cam>/event     JSON ของเหตุการณ์ (QoS 1)  <- ระบบหลังบ้าน subscribe (เป็นผู้ตัดสินไซเรน/LINE/LED)
    cctv/<cam>/snapshot  ภาพ JPEG ของเหตุการณ์ (QoS 1)
    cctv/<cam>/status    online / offline / camera_lost / camera_blocked ... (retained, offline ส่งโดย broker เมื่อโปรแกรมหลุด)
    cctv/mode            backend ส่ง "home" หรือ "away" มาเพื่อสลับโหมด (ควรตั้ง retained)
ถ้าไม่ได้ตั้ง MQTT_HOST จะพิมพ์เหตุการณ์ออกหน้าจอแทน (ไว้ทดสอบ)
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# RTSP ผ่าน TCP เสถียรกว่า UDP บน WiFi (ต้องตั้งก่อนเปิด VideoCapture)
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline import LEVEL_RANK, LEVEL_TH, ROOT, Pipeline  # noqa: E402
from vlm_client import BEHAVIOR_TH, SEVERITY, BehaviorVLM  # noqa: E402
from zones import ZoneSet, ZoneSource, load_file, wait_first  # noqa: E402


VLM_SIDE = 640   # ด้านยาวของภาพที่ส่งให้ Qwen3-VL


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, file=sys.stderr, flush=True)


def load_env(path: Path):
    """อ่าน .env แบบง่าย (KEY=VALUE) ค่าที่ตั้งไว้ใน environment แล้วจะไม่ถูกทับ"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def parse_points(s: str | None):
    """แปลง "x1,y1;x2,y2;..." เป็นลิสต์จุด ต้องมีอย่างน้อย 2 จุด (แนวรั้ว)"""
    if not s or not s.strip():
        return None
    pts = []
    for p in s.strip().split(";"):
        parts = p.strip().split(",")
        if len(parts) != 2:
            raise ValueError(f"รูปแบบจุดผิด: '{p}' (ต้องเป็น x,y คั่นด้วย ;)")
        try:
            pts.append((float(parts[0]), float(parts[1])))
        except ValueError:
            raise ValueError(f"พิกัดต้องเป็นตัวเลข: '{p}'") from None
    if len(pts) < 2:
        raise ValueError("แนวรั้วต้องมีอย่างน้อย 2 จุด")
    return pts


def mask_url(url: str) -> str:
    """ซ่อนรหัสผ่านใน URL ก่อนพิมพ์ log"""
    if "@" in url and "://" in url:
        scheme, rest = url.split("://", 1)
        return f"{scheme}://***@{rest.split('@', 1)[1]}"
    return url


def purge_snapshots(folder: Path, days: float, now: float | None = None) -> int:
    """ลบภาพเหตุการณ์ที่เก่ากว่า days วัน (ให้ระยะเก็บเท่ากับ backend) คืนจำนวนไฟล์ที่ลบ  days <= 0 = ไม่ลบ"""
    if days <= 0 or not folder.is_dir():
        return 0
    cutoff = (time.time() if now is None else now) - days * 86400
    n = 0
    for f in folder.glob("*.jpg"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                n += 1
        except OSError:
            pass    # ไฟล์ถูกลบไปแล้ว/ไม่มีสิทธิ์ ไม่ต้องหยุดระบบ
    return n


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def parse_addr(s: str) -> tuple[str, int]:
    """'HOST:PORT' หรือ ':PORT' -> (host, port)  host ว่าง = 127.0.0.1"""
    host, sep, port = s.rpartition(":")
    if not sep or not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError(f"ต้องเป็น HOST:PORT (ได้ '{s}')")
    return host or "127.0.0.1", int(port)


# ---------------------------------------------------------------------------
class LiveView:
    """ภาพผลตรวจจับล่าสุดแบบ MJPEG ให้เปิดดูสดในเบราว์เซอร์ (http://HOST:PORT/)
    เข้ารหัส JPEG เฉพาะตอนมีคนเปิดดู และไม่เกิน max_fps จะได้ไม่แย่งเวลาจาก YOLO"""

    PAGE = ("<!doctype html><meta charset='utf-8'><title>cctv {cam}</title>"
            "<body style='margin:0;background:#111'>"
            "<img src='/stream' style='width:100vw;height:100vh;object-fit:contain'></body>")

    def __init__(self, host: str, port: int, cam: str, width: int = 1280, max_fps: float = 10.0):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.width, self.min_dt = width, 1.0 / max_fps
        self.cond = threading.Condition()
        self.jpeg, self.seq, self.t_last, self.clients = None, 0, 0.0, 0
        view, page = self, self.PAGE.format(cam=cam).encode()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(page)
                elif self.path == "/stream":
                    self.send_response(200)
                    self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    view.serve_stream(self.wfile)
                else:
                    self.send_error(404)

        self.httpd = ThreadingHTTPServer((host, port), Handler)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def wants_frame(self) -> bool:
        return self.clients > 0 and time.monotonic() - self.t_last >= self.min_dt

    def push(self, vis):
        self.t_last = time.monotonic()
        H, W = vis.shape[:2]
        if W > self.width:
            vis = cv2.resize(vis, (self.width, int(H * self.width / W)), interpolation=cv2.INTER_AREA)
        jpeg = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
        with self.cond:
            self.jpeg, self.seq = jpeg, self.seq + 1
            self.cond.notify_all()

    def serve_stream(self, out):
        with self.cond:
            self.clients += 1
        seq = 0
        try:
            while True:
                with self.cond:
                    self.cond.wait_for(lambda: self.seq != seq, timeout=5)
                    if self.seq == seq:
                        continue
                    seq, jpeg = self.seq, self.jpeg
                out.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                          + str(len(jpeg)).encode() + b"\r\n\r\n" + jpeg + b"\r\n")
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass    # ผู้ชมปิดหน้าเว็บ
        finally:
            with self.cond:
                self.clients -= 1

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


# ---------------------------------------------------------------------------
class FrameGrabber(threading.Thread):
    """อ่านภาพต่อเนื่อง เก็บแค่ภาพล่าสุด ต่อใหม่เองเมื่อหลุด"""

    def __init__(self, source: str, loop: bool = False):
        super().__init__(daemon=True)
        self.source, self.loop = source, loop
        self.is_file = Path(source).exists()
        self.lock = threading.Lock()
        self.frame, self.seq = None, 0
        self.connected = False
        self.ended = False          # ไฟล์วิดีโอเล่นจบ (ไม่ได้ใช้ --loop)
        self.stop_flag = threading.Event()

    def _open(self):
        if self.is_file:
            return cv2.VideoCapture(self.source)
        cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG,
                               [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 10000])
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def run(self):
        backoff = 2.0
        while not self.stop_flag.is_set():
            cap = self._open()
            if not cap.isOpened():
                log(f"เปิดกล้องไม่ได้: {mask_url(self.source)}  ลองใหม่ใน {backoff:.0f} วินาที")
                self.stop_flag.wait(backoff)
                backoff = min(backoff * 2, 30)
                continue
            backoff = 2.0
            if not self.connected:
                log(f"ต่อกล้องแล้ว: {mask_url(self.source)}")
            self.connected = True
            fps = cap.get(cv2.CAP_PROP_FPS) or 25
            next_t = time.monotonic()
            while not self.stop_flag.is_set():
                ok, frame = cap.read()
                if not ok:
                    break
                with self.lock:
                    self.frame, self.seq = frame, self.seq + 1
                if self.is_file:  # เล่นตามความเร็วจริง ให้ไฟล์ทำตัวเหมือนกล้อง
                    next_t += 1 / fps
                    time.sleep(max(0.0, next_t - time.monotonic()))
            cap.release()
            if self.is_file and not (self.loop and not self.stop_flag.is_set()):
                self.ended = True   # ตั้งก่อน connected=False จะได้ไม่ถูกนับเป็นกล้องหลุด
                self.connected = False
                return
            if self.is_file:
                continue    # --loop: เล่นใหม่ ไม่นับเป็นกล้องหลุด
            self.connected = False
            log("สัญญาณกล้องหลุด กำลังต่อใหม่")

    def latest(self, after_seq: int):
        with self.lock:
            if self.frame is None or self.seq == after_seq:
                return after_seq, None
            return self.seq, self.frame


class VLMWorker(threading.Thread):
    """เรียก Qwen3-VL ทีละงานใน thread แยก รับงานใหม่เฉพาะตอนว่าง"""

    def __init__(self, vlm: BehaviorVLM, fence):
        super().__init__(daemon=True)
        self.vlm, self.fence = vlm, fence
        self.jobs: queue.Queue = queue.Queue(maxsize=1)
        self.results: queue.Queue = queue.Queue()
        self.busy = threading.Event()
        self.pending_tid = None     # track ที่รอผลอยู่ (ห้ามลบ track นี้ระหว่างรอ)

    def submit(self, tid, frames, boxes, ctx, scale: float = 1.0, fence=None) -> bool:
        """scale = อัตราส่วนของภาพที่เก็บไว้ (ย่อแล้ว) เทียบกับภาพกล้อง ใช้ย่อพิกัดแนวรั้วให้ตรงกับภาพ
        fence = แนวรั้วจากแดชบอร์ด (พิกเซลของภาพกล้อง) ไม่ส่ง = ใช้ FENCE จาก .env"""
        if self.busy.is_set():
            return False
        self.busy.set()
        self.pending_tid = tid
        self.jobs.put((tid, frames, boxes, ctx, scale, fence))
        return True

    def run(self):
        while True:
            tid, frames, boxes, ctx, scale, fence = self.jobs.get()
            fence = fence or self.fence
            if fence and scale != 1.0:
                fence = [(x * scale, y * scale) for x, y in fence]
            try:
                res = self.vlm.analyze(frames, boxes, fence, ctx)
            except Exception as e:  # noqa: BLE001  ห้าม thread ตาย ไม่งั้นจะไม่มี VLM อีกเลย
                from vlm_client import BehaviorResult
                res = BehaviorResult("unclear", 0.0, "", 0.0, error=f"{type(e).__name__}: {e}")
            self.results.put((tid, res))
            self.pending_tid = None
            self.busy.clear()


class Publisher:
    """ส่งเหตุการณ์ทาง MQTT (ไม่ได้ตั้ง host = พิมพ์ออกหน้าจอ)"""

    def __init__(self, host, port, user, password, prefix, cam, mode):
        self.prefix, self.cam, self.mode = prefix.rstrip("/"), cam, mode
        self.blocked = False    # หน้ากล้องถูกบัง: สถานะ online ทุกครั้งต้องรายงานเป็น camera_blocked
        self.t_event = f"{self.prefix}/{cam}/event"
        self.t_snap = f"{self.prefix}/{cam}/snapshot"
        self.t_status = f"{self.prefix}/{cam}/status"
        self.t_mode = f"{self.prefix}/mode"
        self.client = None
        if not host:
            log("ไม่ได้ตั้ง MQTT_HOST -> พิมพ์เหตุการณ์ออกหน้าจอแทน")
            return
        import paho.mqtt.client as mqtt
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"cctv-live-{cam}")
        if user:
            c.username_pw_set(user, password or None)
        c.will_set(self.t_status, json.dumps({"cam": cam, "state": "offline"}), qos=1, retain=True)
        c.reconnect_delay_set(1, 30)
        c.on_connect = self._on_connect
        c.on_disconnect = lambda *a: log("MQTT หลุด กำลังต่อใหม่")
        c.on_message = self._on_message
        c.connect_async(host, int(port), keepalive=30)
        c.loop_start()
        self.client = c

    def _on_connect(self, client, userdata, flags, rc, props=None):
        if rc.is_failure:
            log(f"ต่อ MQTT ไม่ได้: {rc}")
            return
        log("ต่อ MQTT แล้ว")
        client.subscribe(self.t_mode, qos=1)
        self.status("online")

    def _on_message(self, client, userdata, msg):
        m = msg.payload.decode("utf-8", "replace").strip().lower()
        if m in ("home", "away") and m != self.mode:
            self.mode = m
            log(f"สลับโหมดเป็น {m}")

    def _pub(self, topic, payload, retain=False):
        if self.client is None:
            if isinstance(payload, (bytes, bytearray)):
                print(f"[{topic}] <JPEG {len(payload) // 1024} KB>", flush=True)
            else:
                print(f"[{topic}] {payload}", flush=True)
            return
        self.client.publish(topic, payload, qos=1, retain=retain)

    def status(self, state, **extra):
        if state == "online" and self.blocked:
            state = "camera_blocked"
        self._pub(self.t_status, json.dumps({"cam": self.cam, "state": state, "ts": now_iso(), **extra},
                                            ensure_ascii=False), retain=True)

    def event(self, payload: dict, jpeg: bytes | None):
        self._pub(self.t_event, json.dumps(payload, ensure_ascii=False))
        if jpeg:
            self._pub(self.t_snap, jpeg)

    def close(self):
        if self.client is not None:
            self.status("offline")
            time.sleep(0.5)
            self.client.loop_stop()
            self.client.disconnect()


class AlertState:
    """ยืนยันก่อนแจ้ง: ระดับต้องสูงขึ้นติดกัน confirm_frames เฟรม
    ลดระดับ/ปิดเหตุการณ์เมื่อไม่พบระดับเดิมนาน clear_after_s วินาที
    ระหว่างเหตุการณ์ยังไม่จบ ส่งซ้ำทุก repeat_s วินาที (ระบบหลังบ้านที่เพิ่งรีสตาร์ทจะได้รู้สถานะ)"""

    def __init__(self, confirm_frames=3, clear_after_s=10.0, repeat_s=60.0):
        self.confirm_frames, self.clear_after_s, self.repeat_s = confirm_frames, clear_after_s, repeat_s
        self.level = "normal"
        self.up_count = 0
        self.last_at_level = 0.0
        self.last_pub = 0.0
        self.event_id = None
        self.info = None            # รายละเอียดของคนที่ทำให้เกิดระดับปัจจุบัน (ใช้ตอนส่งซ้ำ)
        self.seen = {}              # ระดับ -> เวลาล่าสุดที่เจอระดับนั้น
        self.sent_key = None        # update_key ของข้อความล่าสุดที่ส่ง

    def step(self, frame_level: str, now: float, confirmed: bool = False):
        """คืนค่า state ที่ต้องส่ง ("start" / "update" / "clear") หรือ None
        confirmed=True: ผลจาก VLM ถือว่ายืนยันแล้ว ไม่ต้องรอหลายเฟรม"""
        r_new, r_cur = LEVEL_RANK[frame_level], LEVEL_RANK[self.level]
        self.seen[frame_level] = now
        if r_new >= r_cur:
            self.last_at_level = now
        if r_new > r_cur:
            self.up_count += 1
            if confirmed or self.up_count >= self.confirm_frames:
                was_normal = self.level == "normal"
                self.level, self.up_count, self.last_pub = frame_level, 0, now
                self.info = None    # ระดับเปลี่ยน -> รายละเอียดเดิมใช้ไม่ได้
                if was_normal:
                    self.event_id = datetime.now().strftime("%Y%m%d-%H%M%S")
                    return "start"
                return "update"
            return None
        self.up_count = 0
        if self.level == "normal":
            return None
        if now - self.last_at_level >= self.clear_after_s:
            # ลดลงเป็นระดับสูงสุดที่ยังเจอในช่วง clear_after_s ล่าสุด (ไม่ใช่ระดับของเฟรมเดียว
            # ไม่งั้นเฟรมที่บังเอิญไม่มีคนจะปิดเหตุการณ์ แล้วเปิดใหม่ในวินาทีถัดไป)
            recent = [lv for lv, t in self.seen.items()
                      if now - t < self.clear_after_s and LEVEL_RANK[lv] < r_cur]
            new = max(recent, key=LEVEL_RANK.get, default="normal")
            self.level, self.last_at_level, self.last_pub = new, now, now
            self.info = None
            return "clear" if new == "normal" else "update"
        if now - self.last_pub >= self.repeat_s:
            self.last_pub = now
            return "update"
        return None


def update_key(info, mode: str):
    """สิ่งที่ถ้าเปลี่ยนระหว่างเหตุการณ์ต้องส่ง update ให้ระบบหลังบ้าน: ผลที่ Qwen3-VL ยืนยัน และโหมด
    info = (พฤติกรรม, decided_by, ...) ผลจากกฎไม่นับ เพราะแกว่งได้ทุกเฟรม"""
    return (info[0] if info and info[1] == "VLM" else None, mode)


class TamperDetector:
    """ตรวจสิ่งบดบังหน้ากล้อง เทียบเฟรมใหม่กับภาพอ้างอิง (ค่าเฉลี่ยของเฟรมก่อนหน้า)
    ถือว่าถูกบังเมื่อภาพเรียบเกือบสีเดียว หรือเปลี่ยนไปมากพร้อมกับรายละเอียด (เส้นขอบ) หายไป
    ต่อเนื่องนาน hold_s วินาที  แสงเปลี่ยนอย่างเดียว (เช่น สลับเป็นอินฟราเรด) รายละเอียดยังอยู่ จึงไม่นับ
    ข้อจำกัด: หันกล้องไปทางอื่นที่ยังมีรายละเอียดจะตรวจไม่พบ"""

    FLAT_STD = 8.0       # ส่วนเบี่ยงเบนความสว่างต่ำกว่านี้ = เกือบสีเดียว
    DIFF = 25.0          # ค่าต่างเฉลี่ยจากภาพอ้างอิง (0-255)
    DETAIL_LEFT = 0.35   # รายละเอียดเหลือต่ำกว่าสัดส่วนนี้ของภาพอ้างอิง

    def __init__(self, hold_s=5.0, recover_s=3.0, adapt_s=30.0):
        self.hold_s, self.recover_s, self.adapt_s = hold_s, recover_s, adapt_s
        self.blocked = False
        self.ref = None
        self.since = None    # เวลาที่ภาพเริ่มต่างจากสถานะปัจจุบัน
        self.last = None

    def reset(self):
        """กล้องหลุด: ทิ้งตัวจับเวลา (ภาพอ้างอิงและสถานะคงไว้)"""
        self.since = self.last = None

    @staticmethod
    def _detail(g) -> float:
        """ความคมของเส้นขอบเทียบกับคอนทราสต์ (มืดลง/สว่างขึ้นทั้งภาพ ค่าไม่เปลี่ยน)"""
        return float(cv2.Laplacian(g, cv2.CV_32F).var() / max(g.var(), 1.0))

    def step(self, frame, now: float) -> bool:
        g = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY).astype(np.float32)
        bad = float(g.std()) < self.FLAT_STD
        if not bad and self.ref is not None:
            bad = (float(np.abs(g - self.ref).mean()) > self.DIFF
                   and self._detail(g) < self.DETAIL_LEFT * self._detail(self.ref))
        dt = 0.0 if self.last is None else now - self.last
        self.last = now
        if not bad:          # ปรับภาพอ้างอิงเฉพาะตอนภาพปกติ ไม่ให้จำภาพตอนถูกบัง
            if self.ref is None:
                self.ref = g
            else:
                self.ref += min(1.0, dt / self.adapt_s) * (g - self.ref)
        if bad == self.blocked:
            self.since = None
        else:
            if self.since is None:
                self.since = now
            if now - self.since >= (self.hold_s if bad else self.recover_s):
                self.blocked, self.since = bad, None
        return self.blocked


# ผลเบื้องต้นจากกฎที่ถือว่า "แน่ชัดแล้ว" ไม่ต้องเรียก Qwen3-VL (บทที่ 1 หัวข้อ 1.1: เรียก VLM เฉพาะกรณี
# ที่ผลการจำแนกเบื้องต้นยังไม่แน่ชัด) คือผลที่กฎได้จากหลักฐานที่ YOLO/tracker เห็นจริง
#   delivery     = เจอพัสดุหรือถุงอาหาร และไม่มีใบหน้าที่ปิดบัง (ระดับปกติ ไม่มีการแจ้งเตือน)
#   loitering    = อยู่นานเกินเกณฑ์ (Track.loiter_exceeded): มีพื้นที่เฝ้าระวังจากแดชบอร์ด = เวลาที่เท้าอยู่ใน
#                  พื้นที่เกิน dwell_sec ของพื้นที่, ไม่มี = อยู่ในภาพนานกว่า LOITER_CERTAIN_S วินาที (นับจากเวลาจริง)
# ที่เหลือถือว่ายังไม่แน่ชัด ส่งให้ VLM
#   face_covered   = หมวกนิรภัย/หน้ากากเป็นวัตถุเล็ก YOLO ตรวจผิดได้ง่าย (เช่น walk_340 ในชุด holdout
#                    กฎบอกปิดบังใบหน้า แต่ VLM ตอบถูกว่าเดินผ่าน) ถ้าเชื่อกฎจะแจ้ง "น่าสงสัย" ผิด
#   loitering ที่มาจากการเดินกลับไปกลับมา 3 ครั้งอย่างเดียว = กรอบสั่นหรือหมายเลขแทร็กสลับก็นับได้
#   unclear        = มีพัสดุ/รถจักรยานยนต์ แต่ใบหน้าถูกปิด กฎแยกไรเดอร์กับคนร้ายปลอมตัวไม่ออก
#   passing        = กฎไม่เจอหลักฐานอะไรเลย (คนปีนรั้วที่ตัวยกขึ้นไม่ถึงเกณฑ์ก็ตกมาอยู่ตรงนี้)
#   fence_climbing = ระดับผู้บุกรุกที่นำไปสู่ไซเรน ให้ VLM ยืนยันก่อน ระบบหลังบ้านรอผลนี้ไม่เกิน 10 วินาที
#                    (ทั้งตัวยกขึ้นเกินเกณฑ์ และเท้าข้ามแนวรั้วที่วาดบนแดชบอร์ด)
# การทดลองในบทที่ 4 (src/pipeline.py) ยังเรียก VLM กับทุกคนเหมือนเดิม เพื่อวัดความแม่นของ VLM เอง
RULE_CERTAIN = frozenset({"delivery", "loitering"})
LOITER_CERTAIN_S = 20.0     # ต้องตรงกับเกณฑ์เวลาของ loitering ใน Track.rule_behavior (src/pipeline.py)


def rule_certain(tr, H: int, rb: str | None = None) -> bool:
    """ผลจากกฎของ track นี้แน่ชัดแล้ว ไม่ต้องส่งให้ Qwen3-VL"""
    rb = tr.rule_behavior(H) if rb is None else rb
    if rb == "loitering":
        return tr.loiter_exceeded()
    return rb in RULE_CERTAIN


def rule_uncertain(tr, H: int) -> bool:
    """ผลจากกฎของ track นี้ยังไม่แน่ชัด -> ต้องส่งให้ Qwen3-VL"""
    return not rule_certain(tr, H)


def live_behavior(tr, H: int):
    """พฤติกรรมที่ระบบใช้งานจริงใช้ คืน (พฤติกรรม, "rule" หรือ "VLM")
    - กฎแน่ชัด -> ใช้กฎ (แม้เคยมีผล VLM จากตอนที่ยังไม่แน่ชัด)
    - กฎยังไม่แน่ชัด -> ใช้ผล VLM ถ้ามีและตอบได้ ไม่งั้นใช้กฎ
    - ผล VLM ที่ได้ก่อนกฎจะเจอหลักฐานที่รุนแรงกว่า (เช่น เดินผ่าน -> ตัวยกขึ้นเกินเกณฑ์) ใช้ไม่ได้
      จนกว่า VLM จะดูภาพชุดใหม่ ไม่งั้นคำตอบเก่า "เดินผ่าน" จะบังผู้บุกรุก"""
    rb = tr.rule_behavior(H)
    if rule_certain(tr, H, rb):
        return rb, "rule"
    v = tr.vlm
    if v is None or v.error or v.behavior == "unclear":
        return rb, "rule"
    seen = getattr(tr, "vlm_rule", None)    # ผลจากกฎตอนที่ส่งภาพชุดนั้นให้ VLM
    if seen is not None and LEVEL_RANK[SEVERITY.get(rb, "suspicious")] > LEVEL_RANK[SEVERITY.get(seen, "suspicious")]:
        return rb, "rule"
    return v.behavior, "VLM"


def vlm_bump_for(tr, H: int, alert_level: str, current=None):
    """ผล VLM ที่เพิ่งได้ของ track นี้ควรใช้ยกระดับ/ยืนยันเหตุการณ์ไหม คืน (tr, ระดับ, พฤติกรรม) หรือ current เดิม
    ใช้ได้เฉพาะเมื่อ VLM ตัดสินเองจริง ถ้า VLM ล้มเหลวหรือตอบ unclear หรือกฎแน่ชัดแล้ว live_behavior จะใช้กฎ
    ซึ่งห้ามนับเป็นผลของ VLM (ไม่งั้นข้ามการยืนยัน 3 เฟรม และระบบหลังบ้านเข้าใจว่า VLM ยืนยันแล้ว)
    ผลจากกฎยังถูกประเมินตามปกติในแต่ละเฟรมอยู่แล้ว"""
    beh, src = live_behavior(tr, H)
    if src != "VLM":
        return current
    lv = SEVERITY.get(beh, "suspicious")
    # VLM ใช้เวลาหลายวินาที คนอาจออกจากภาพไปแล้ว -> ยังต้องแจ้ง ไม่งั้นพลาดเหตุจริง
    # (เก็บทั้งผลที่สูงกว่าระดับปัจจุบัน และผลที่ยืนยันระดับเดิม ซึ่งต้องแจ้งระบบหลังบ้าน)
    if lv != "normal" and LEVEL_RANK[lv] >= LEVEL_RANK[alert_level] and \
            (current is None or LEVEL_RANK[lv] > LEVEL_RANK[current[1]]):
        return (tr, lv, beh)
    return current


# ---------------------------------------------------------------------------
def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    load_env(ROOT / ".env")
    E = os.environ.get
    ap = argparse.ArgumentParser(description="รันสดจากกล้อง RTSP แล้วส่งเหตุการณ์ทาง MQTT")
    ap.add_argument("--source", default=E("RTSP_URL"), help="URL RTSP หรือไฟล์วิดีโอ (ค่าเริ่มต้น RTSP_URL)")
    ap.add_argument("--weights", default=E("YOLO_WEIGHTS"), help="ไฟล์ best.pt (ค่าเริ่มต้น YOLO_WEIGHTS)")
    ap.add_argument("--cam", default=E("CAM_ID", "tapo1"))
    ap.add_argument("--mode", default=E("MODE", "away"), help="home หรือ away (ไม่สนตัวพิมพ์เล็ก-ใหญ่)")
    ap.add_argument("--fence", default=E("FENCE"),
                    help='แนวรั้วสำรองให้ VLM เมื่อแดชบอร์ดไม่มีแนวรั้ว (พิกเซล) เช่น "0,420;1280,380"')
    ap.add_argument("--backend", default=E("BACKEND_URL"),
                    help="ระบบหลังบ้าน เช่น http://127.0.0.1:8000 โหลดแนวรั้ว/พื้นที่จาก /internal/config")
    ap.add_argument("--backend-cam", default=E("BACKEND_CAM"),
                    help="key ของกล้องตัวนี้ในระบบหลังบ้าน (ค่าเริ่มต้น = --cam)")
    ap.add_argument("--zones", default=E("ZONES_FILE"),
                    help="ไฟล์ JSON ของพื้นที่ (ทดสอบโดยไม่มีระบบหลังบ้าน) รูปแบบเดียวกับ /internal/config")
    ap.add_argument("--vlm-model", default=E("VLM_MODEL", "qwen3-vl:8b-instruct"))
    ap.add_argument("--ollama", default=E("OLLAMA_HOST", "http://localhost:11434"))
    ap.add_argument("--no-vlm", action="store_true", help="ใช้กฎอย่างเดียว ไม่เรียก Qwen3-VL")
    ap.add_argument("--vlm-every", type=float, default=3.0, help="เรียก VLM ซ้ำกับคนเดิมทุกกี่วินาที")
    ap.add_argument("--conf", type=float, default=0.3)
    ap.add_argument("--confirm-frames", type=int, default=3)
    ap.add_argument("--clear-after", type=float, default=10.0)
    ap.add_argument("--repeat", type=float, default=60.0)
    ap.add_argument("--snapshot-days", type=float, default=float(E("SNAPSHOT_DAYS") or 180),
                    help="เก็บภาพเหตุการณ์ใน results/live/<cam>/ กี่วัน (0 = ไม่ลบ, ค่าเริ่มต้น 180 เท่ากับ backend)")
    ap.add_argument("--block-after", type=float, default=5.0,
                    help="หน้ากล้องถูกบังต่อเนื่องกี่วินาทีจึงแจ้ง (0 = ปิดการตรวจ)")
    ap.add_argument("--loop", action="store_true", help="ไฟล์วิดีโอ: เล่นวนซ้ำ")
    ap.add_argument("--show", action="store_true", help="แสดงหน้าต่างภาพ (กด q เพื่อออก)")
    ap.add_argument("--record", help="บันทึกวิดีโอผลลัพธ์ไว้ที่ไฟล์นี้ (.mp4)")
    ap.add_argument("--serve", default=E("VIEW_ADDR"),
                    help="เปิดหน้าดูภาพสดในเบราว์เซอร์ เช่น 100.64.0.1:8090 (ค่าเริ่มต้น VIEW_ADDR)")
    ap.add_argument("--duration", type=float, help="หยุดเองหลังกี่วินาที (ไว้ทดสอบ)")
    a = ap.parse_args()
    a.mode = (a.mode or "").strip().lower()
    if a.mode not in ("home", "away"):
        sys.exit(f"MODE ต้องเป็น home หรือ away (ได้ '{a.mode}')")
    if a.confirm_frames < 1:
        sys.exit("--confirm-frames ต้องมากกว่าหรือเท่ากับ 1")
    if a.clear_after <= 0 or a.repeat <= 0:
        sys.exit("--clear-after และ --repeat ต้องมากกว่า 0")
    if not a.source:
        sys.exit("ไม่ได้ระบุกล้อง: ตั้ง RTSP_URL ใน .env หรือใช้ --source")
    if not a.weights:
        sys.exit("ไม่ได้ระบุโมเดล: ตั้ง YOLO_WEIGHTS ใน .env หรือใช้ --weights")
    try:
        fence = parse_points(a.fence)
    except ValueError as e:
        sys.exit(f"FENCE ผิดรูปแบบ: {e}")
    serve_addr = None
    if a.serve:
        try:
            serve_addr = parse_addr(a.serve)
        except ValueError as e:
            sys.exit(f"--serve ผิดรูปแบบ: {e}")

    cam_key = a.backend_cam or a.cam
    zsrc, zstatic = None, ZoneSet()
    if a.zones:
        try:
            zstatic = load_file(a.zones, cam_key)
        except (OSError, ValueError, TypeError) as e:
            sys.exit(f"อ่านไฟล์พื้นที่ {a.zones} ไม่ได้: {e}")
        log(f"พื้นที่จากไฟล์: {zstatic.summary()}")
    elif a.backend:
        if not E("INTERNAL_API_KEY"):
            sys.exit("ตั้ง BACKEND_URL แล้วต้องตั้ง INTERNAL_API_KEY (ค่าเดียวกับของระบบหลังบ้าน) ด้วย")
        zsrc = ZoneSource(a.backend, E("INTERNAL_API_KEY"), cam_key, log=log)
        wait_first(zsrc)
        zsrc.start()

    vlm = worker = None
    if not a.no_vlm:
        vlm = BehaviorVLM(model=a.vlm_model, host=a.ollama, max_frames=6, max_side=VLM_SIDE)
        if not vlm.is_ready():
            sys.exit(f"Ollama ที่ {a.ollama} ไม่พร้อม หรือยังไม่มี {a.vlm_model}  (ใช้ --no-vlm ถ้าจะรันด้วยกฎอย่างเดียว)")
        log("โหลด Qwen3-VL ...")
        vlm.warmup()
        worker = VLMWorker(vlm, fence)
        worker.start()
    # เก็บภาพไว้ส่ง VLM ที่ด้านยาวเท่าที่ VLM ใช้จริง (VLM_SIDE) ไม่ใช่ภาพเต็มจากกล้อง ประหยัด RAM ~300 MB ต่อคนที่ 1440p
    pipe = Pipeline(a.weights, vlm, conf=a.conf, vlm_every_s=a.vlm_every, keep_side=VLM_SIDE)
    pipe.model.predict(np.zeros((480, 640, 3), np.uint8), verbose=False)  # warmup YOLO

    pub = Publisher(E("MQTT_HOST"), E("MQTT_PORT") or "8283", E("MQTT_USER"), E("MQTT_PASS"),
                    E("MQTT_PREFIX", "cctv"), a.cam, a.mode)
    view = None
    if serve_addr:
        try:
            view = LiveView(*serve_addr, cam=a.cam)
        except OSError as e:
            sys.exit(f"เปิดหน้าดูภาพสดที่ {a.serve} ไม่ได้: {e}")
        log(f"ดูภาพสดได้ที่ http://{serve_addr[0]}:{serve_addr[1]}/")
    grab = FrameGrabber(a.source, loop=a.loop)
    grab.start()
    alert = AlertState(a.confirm_frames, a.clear_after, a.repeat)
    tamper = TamperDetector(a.block_after) if a.block_after > 0 else None
    snap_dir = ROOT / "results" / "live" / a.cam
    snap_dir.mkdir(parents=True, exist_ok=True)
    t_purge = time.monotonic()
    if purge_snapshots(snap_dir, a.snapshot_days):
        log(f"ลบภาพเหตุการณ์ที่เก่ากว่า {a.snapshot_days:g} วันแล้ว")

    tracks: dict = {}
    seq, t_start = 0, time.monotonic()
    n_frames, t_stat, cam_ok, vlm_errs, vlm_calls, vlm_streak = 0, time.monotonic(), False, 0, 0, 0
    writer = None
    log(f"เริ่มทำงาน กล้อง={a.cam} โหมด={a.mode} VLM={'ปิด' if a.no_vlm else a.vlm_model} "
        f"แนวรั้วสำรอง={'มี' if fence else 'ไม่มี'} พื้นที่จาก="
        f"{'แดชบอร์ด ' + cam_key if zsrc else ('ไฟล์' if a.zones else 'ไม่มี')}")
    try:
        while True:
            if grab.connected != cam_ok:
                cam_ok = grab.connected
                if tamper is not None:
                    tamper.reset()
                if cam_ok or not grab.ended:
                    pub.status("online" if cam_ok else "camera_lost", mode=pub.mode)
            seq, frame = grab.latest(seq)
            if frame is None:
                if grab.ended:
                    log("วิดีโอจบแล้ว")
                    break
                time.sleep(0.005)
                continue
            now = time.monotonic() - t_start
            H, W = frame.shape[:2]
            if a.duration and now >= a.duration:
                log(f"ครบ {a.duration:.0f} วินาทีแล้ว")
                break

            if tamper is not None and tamper.step(frame, now) != pub.blocked:
                pub.blocked = tamper.blocked
                log("มีสิ่งบดบังหน้ากล้อง" if pub.blocked else "หน้ากล้องกลับมาปกติ")
                pub.status("online", mode=pub.mode)    # กลายเป็น camera_blocked เองเมื่อถูกบัง

            zs = zsrc.zones if zsrc is not None else zstatic
            mode = pub.mode
            frame = zs.mask_privacy(frame, mode)     # บังก่อน YOLO, VLM และภาพเหตุการณ์
            r = pipe.model.track(frame, persist=True, tracker="bytetrack.yaml", conf=a.conf, verbose=False)[0]
            persons, objects = pipe._split(r)
            pipe.observe(tracks, persons, objects, frame, now)
            if zs:
                # ติดตามทุกคน รวมคนในพื้นที่ยกเว้น (เช่น ทางเท้าที่ชิดรั้ว) ไม่งั้นจะไม่รู้ว่าคนที่เดินจากทางเท้า
                # เข้ามาในบ้านมาจากด้านนอกรั้ว แล้วไม่นับว่าข้ามแนวรั้ว · ตัดคนในพื้นที่ยกเว้นตอนจัดระดับและส่ง VLM แทน
                for b, _, _, tid in persons:
                    if tid in tracks:
                        zs.update(tracks[tid], b, now, mode, W, H)
                persons = [p for p in persons if not zs.ignored(p[0], mode, W, H)]

            # รับผล VLM ที่เสร็จแล้ว
            vlm_bump = None
            while worker is not None and not worker.results.empty():
                tid, res = worker.results.get()
                vlm_calls += 1
                if res.error:
                    vlm_errs += 1
                    vlm_streak += 1
                    log(f"[VLM ERROR {vlm_errs}/{vlm_calls}] {res.error}  -> ใช้กฎแทน")
                    if vlm_streak == 3:
                        pub.status("vlm_error", error=res.error, mode=pub.mode)
                else:
                    log(f"VLM: ID{tid} = {res.behavior} ({res.confidence:.2f}) ใช้เวลา {res.latency_s:.1f} วินาที")
                    if vlm_streak >= 3:
                        pub.status("online", mode=pub.mode)
                    vlm_streak = 0
                if tid in tracks:
                    tr = tracks[tid]
                    tr.vlm = res
                    tr.vlm_rule = getattr(tr, "vlm_pending_rule", None)
                    vlm_bump = vlm_bump_for(tr, H, alert.level, vlm_bump)

            # ส่งงานให้ VLM: คนที่ใหญ่สุดที่ถึงเวลาตรวจ และผลจากกฎยังไม่แน่ชัด (ดู RULE_CERTAIN)
            if worker is not None and not worker.busy.is_set():
                due = [p for p in persons if p[3] in tracks
                       and tracks[p[3]].n >= pipe.vlm_first_frames
                       and now - tracks[p[3]].vlm_at >= pipe.vlm_every_s
                       and rule_uncertain(tracks[p[3]], H)]
                if due:
                    b, _, _, tid = max(due, key=lambda p: (p[0][2] - p[0][0]) * (p[0][3] - p[0][1]))
                    tr = tracks[tid]
                    ctx = {"dwell_seconds": round(tr.last_t - tr.t0, 1), "objects_detected": sorted(tr.objs),
                           "vertical_rise_px": round(tr.max_rise, 1), "frame_height_px": H,
                           "camera_mode": pub.mode}
                    if tr.zone_limit is not None and tr.zone_limit != float("inf"):
                        ctx["seconds_in_watch_zone"] = round(tr.zone_time, 1)
                        ctx["watch_zone_limit_s"] = tr.zone_limit
                    if tr.crossed:
                        ctx["feet_crossed_fence_line"] = True
                    zfence = zs.vlm_fence(mode, W, H, getattr(tr, "cross_id", None))
                    if not (zfence or fence):
                        ctx["note"] = "no fence line is drawn; judge the fence/wall/gate from the image itself"
                    if worker.submit(tid, [f for f, _ in tr.frames], [bb for _, bb in tr.frames], ctx,
                                     pipe.frame_scale, zfence):
                        tr.vlm_at = now
                        tr.vlm_pending_rule = tr.rule_behavior(H)

            # ระดับของเฟรม = ระดับของคนที่รุนแรงสุด (นับเฉพาะ track ที่เห็นมาแล้ว >= 5 เฟรม กันกรอบหลอกแวบเดียว)
            plist, flevel, top = [], "normal", None
            for b, _, s, tid in persons:
                tr = tracks.get(tid)
                if tr is None:
                    continue
                beh, src = live_behavior(tr, H)
                lv = SEVERITY.get(beh, "suspicious") if tr.n >= 5 else "normal"
                plist.append((b, lv, f"ID{tid} {s:.2f} {beh} ({src})"))
                key = (LEVEL_RANK[lv], tr.n)
                if top is None or key > top[0]:
                    top = (key, tr, beh, src, s)
                    flevel = lv

            confirmed = False
            if vlm_bump is not None and LEVEL_RANK[vlm_bump[1]] >= LEVEL_RANK[flevel]:
                tr, lv, beh = vlm_bump
                if LEVEL_RANK[lv] > LEVEL_RANK[flevel] or top is None or top[3] != "VLM":
                    confirmed = LEVEL_RANK[lv] > LEVEL_RANK[flevel]
                    flevel = lv
                    top = ((LEVEL_RANK[lv], tr.n), tr, beh, "VLM", tr.vlm.confidence)
            state = alert.step(flevel, now, confirmed)

            # รายละเอียดของคนที่ทำให้เกิดระดับปัจจุบัน
            info = None
            if alert.level != "normal":
                if top is not None and top[0][0] == LEVEL_RANK[alert.level]:
                    _, tr, beh, src, s = top
                    conf = tr.vlm.confidence if src == "VLM" else s
                    reason = tr.vlm.reason if (src == "VLM" and tr.vlm) else ""
                    info = (beh, src, conf, reason, tr.tid, sorted(tr.objs))
                    # ผลจาก VLM ไม่ถูกแทนด้วยผลจากกฎของคนอื่นในเฟรมถัดไป (ผลที่ส่งให้ระบบหลังบ้านจะได้ไม่สลับไปมา)
                    if src == "VLM" or alert.info is None or alert.info[1] != "VLM":
                        alert.info = info
                info = alert.info
            key = update_key(info, pub.mode)
            if state is None and alert.level != "normal" and key != alert.sent_key:
                state = "update"    # ระดับเท่าเดิม แต่ VLM เพิ่งยืนยัน (หรือสลับโหมด) -> แจ้งระบบหลังบ้าน
            send_view = view is not None and view.wants_frame()
            need_vis = a.show or a.record or state or send_view
            vis = None
            if need_vis:
                banner = f"{a.cam}  {datetime.now():%d/%m/%Y %H:%M:%S}  โหมด {pub.mode}"
                vis = pipe.drawer.draw(frame, plist, [(b, c, s) for b, c, s, _ in objects], alert.level, banner)
                if zs:
                    zs.draw(vis, mode)

            if state:
                lv = alert.level
                if state == "clear":
                    alert.info = None
                    beh, src, conf, reason, tid, objs = "none", "-", 0.0, "", None, []
                elif info is not None:
                    beh, src, conf, reason, tid, objs = info
                else:
                    beh, src, conf, reason, tid, objs = "unknown", "-", 0.0, "", None, []
                alert.sent_key = key
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                snap_path = snap_dir / f"{stamp}_{state}_{lv}.jpg"
                small = vis
                if max(H, W) > 960:
                    k = 960 / max(H, W)
                    small = cv2.resize(vis, (int(W * k), int(H * k)), interpolation=cv2.INTER_AREA)
                jpeg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
                # ไฟล์บนดิสก์ใช้ภาพเดียวกับที่ส่ง MQTT (960 px, q80) ไม่ใช่ภาพเต็ม ~1/5 ของขนาดเดิม
                try:
                    snap_path.write_bytes(jpeg)
                except OSError as e:    # ดิสก์เต็ม/เขียนไม่ได้ ต้องไม่ทำให้การแจ้งเตือนหยุด
                    log(f"บันทึกภาพเหตุการณ์ไม่ได้: {e}")
                payload = {
                    "cam": a.cam, "event_id": f"{a.cam}-{alert.event_id}", "state": state,
                    "level": lv, "level_th": LEVEL_TH[lv],
                    "behavior": beh, "behavior_th": BEHAVIOR_TH.get(beh, beh),
                    "decided_by": src, "confidence": round(float(conf), 3), "reason": reason,
                    "track_id": tid, "persons": len(persons), "objects": objs,
                    "mode": pub.mode,
                    "ts": now_iso(), "snapshot": str(snap_path.relative_to(ROOT)).replace("\\", "/"),
                }
                pub.event(payload, jpeg)
                log(f"เหตุการณ์ {state}: {LEVEL_TH[lv]} / {payload['behavior_th']} ({src})")

            if a.record and vis is not None:
                if writer is None:
                    Path(a.record).parent.mkdir(parents=True, exist_ok=True)
                    writer = cv2.VideoWriter(a.record, cv2.VideoWriter_fourcc(*"mp4v"), 10, (W, H))
                writer.write(vis)
            if send_view:
                view.push(vis)
            if a.show and vis is not None:
                cv2.imshow(f"cctv {a.cam}", vis)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

            # ลบ track ที่หายไปนานแล้ว (แต่ละ track เก็บภาพไว้ 30 เฟรม ไม่ลบจะกิน RAM)
            pending = worker.pending_tid if worker is not None else None
            for tid in [t for t, tr in tracks.items() if now - tr.last_t > 15 and t != pending]:
                del tracks[tid]

            if time.monotonic() - t_purge >= 3600:     # ลบภาพเก่าชั่วโมงละครั้ง
                t_purge = time.monotonic()
                purge_snapshots(snap_dir, a.snapshot_days)

            n_frames += 1
            if time.monotonic() - t_stat >= 30:
                dt = time.monotonic() - t_stat
                log(f"สถานะ: {n_frames / dt:.1f} FPS, track {len(tracks)}, ระดับ {LEVEL_TH[alert.level]}, "
                    f"VLM {vlm_calls} ครั้ง (ล้มเหลว {vlm_errs})")
                n_frames, t_stat = 0, time.monotonic()
    except KeyboardInterrupt:
        log("หยุดตามคำสั่ง")
    finally:
        grab.stop_flag.set()
        if zsrc is not None:
            zsrc.stop_flag.set()
        if writer is not None:
            writer.release()
        if a.show:
            cv2.destroyAllWindows()
        if view is not None:
            view.close()
        pub.close()
        if vlm_calls:
            log(f"สรุป VLM: เรียก {vlm_calls} ครั้ง ล้มเหลว {vlm_errs} ครั้ง")


if __name__ == "__main__":
    main()
