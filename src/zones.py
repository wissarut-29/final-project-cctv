"""
แนวรั้วและพื้นที่ที่ผู้ใช้วาดบนเว็บแดชบอร์ด (บทที่ 1 ข้อ 1.3.1 ข้อ 2-3, บทที่ 2 หัวข้อ 2.1.4) สำหรับ src/live.py

ที่มาของข้อมูล: GET <BACKEND_URL>/internal/config (X-Api-Key) ของระบบหลังบ้าน ซึ่งเก็บพื้นที่เป็นพิกัด 0..1
ต่อกล้อง (dashboard/backend/app/models.py Zone) โหลดใหม่เมื่อ version เปลี่ยน ทดสอบโดยไม่มีระบบหลังบ้าน
ใช้ไฟล์ JSON รูปแบบเดียวกัน (--zones)

ชนิดพื้นที่ (Zone.kind)
    fence_line    แนวรั้ว (เส้นหลายจุด) direction = in / out / both  ด้าน "ในบ้าน" = ด้านขวาของทิศที่วาดเส้น
                  (ตรงกับลูกศรในหน้า ZonesTab.tsx)
    watch         พื้นที่เฝ้าระวัง (รูปหลายเหลี่ยม) นับเวลาที่เท้าอยู่ในพื้นที่ เกิน dwell_sec = เดินวนเวียน
    ignore        พื้นที่ยกเว้น ไม่สนใจคนที่เท้าอยู่ในพื้นที่นี้
    privacy_mask  บังความเป็นส่วนตัว ทาสีดำก่อนส่งให้ YOLO, VLM และภาพเหตุการณ์
ใช้เฉพาะพื้นที่ที่ enabled และ active_modes มีโหมดปัจจุบัน (home / away)

ตำแหน่งเท้า = จุดกึ่งกลางขอบล่างของกรอบบุคคล (หัวข้อ 2.1.4)
"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

KINDS = ("fence_line", "watch", "ignore", "privacy_mask")
DWELL_DEFAULT_S = 60        # เท่ากับ DETECTION_DEFAULTS["dwell_sec_default"] ของระบบหลังบ้าน
FENCE_EPS = 0.01            # เท้าต้องห่างเส้นเกินร้อยละ 1 ของความสูงภาพ จึงนับว่าอยู่ด้านนั้น (กันกรอบสั่นบนเส้น)
FENCE_HOLD = 2              # ต้องอยู่ด้านใหม่ติดกันกี่เฟรมจึงนับว่าข้ามแล้ว
MAX_GAP_S = 1.0             # ช่วงห่างระหว่างเฟรมที่นับเวลาในพื้นที่ได้มากสุด (กล้องหลุด/track หายไปไม่นับ)


def foot_of(box):
    """ตำแหน่งเท้า = จุดกึ่งกลางขอบล่างของกรอบ (x0, y0, x1, y1)"""
    return ((box[0] + box[2]) / 2, box[3])


def point_in_polygon(p, poly) -> bool:
    """จุดอยู่ในรูปหลายเหลี่ยมไหม (ลากเส้นจากจุดไปทางขวา นับจำนวนครั้งที่ตัดขอบ เป็นเลขคี่ = อยู่ใน)"""
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xc = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xc:
                inside = not inside
    return inside


def cross(a, b, p) -> float:
    """ผลคูณไขว้ (สมการ 2.10) d = (x2-x1)(yp-y1) - (y2-y1)(xp-x1)
    พิกัดภาพแกน y ชี้ลง: d > 0 = จุดอยู่ด้านขวาของทิศ a -> b = ด้าน "ในบ้าน" ตามลูกศรบนแดชบอร์ด"""
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def fence_side(line, p, eps_px: float) -> int:
    """ด้านของจุด p เทียบกับแนวรั้ว (เส้นหลายจุด): +1 ในบ้าน, -1 นอกบ้าน, 0 = ไม่รู้
    (เท้าไม่อยู่ในช่วงความยาวของเส้นส่วนใดเลย หรืออยู่ใกล้เส้นเกินไป)
    ถ้าอยู่ในช่วงของหลายส่วน ใช้ส่วนที่ใกล้ที่สุด"""
    best = None
    for a, b in zip(line, line[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        if L2 <= 0:
            continue
        t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2
        if not 0.0 <= t <= 1.0:
            continue
        dist = cross(a, b, p) / L2 ** 0.5        # ระยะตั้งฉาก (มีเครื่องหมาย) หน่วยพิกเซล
        if best is None or abs(dist) < abs(best):
            best = dist
    if best is None or abs(best) <= eps_px:
        return 0
    return 1 if best > 0 else -1


class Zone:
    def __init__(self, d: dict):
        self.name = str(d.get("name") or d.get("id") or "")
        self.id = d.get("id") if d.get("id") is not None else self.name   # ไฟล์ทดสอบอาจไม่มี id
        self.kind = d.get("kind")
        self.points = [(float(x), float(y)) for x, y in d.get("points") or []]
        self.direction = d.get("direction") or "in"
        self.dwell_sec = d.get("dwell_sec")
        self.active_modes = list(d.get("active_modes") or ["home", "away"])
        self.enabled = bool(d.get("enabled", True))

    def valid(self) -> bool:
        need = 2 if self.kind == "fence_line" else 3
        return self.kind in KINDS and len(self.points) >= need

    def px(self, W: int, H: int):
        return [(x * W, y * H) for x, y in self.points]


class ZoneSet:
    """พื้นที่ทั้งหมดของกล้องตัวนี้ (พิกัด 0..1) ว่าง = ไม่มีพื้นที่ (ระบบทำงานแบบเดิมทุกอย่าง)"""

    def __init__(self, zones=(), dwell_default: float = DWELL_DEFAULT_S, version=None):
        self.zones = [z for z in (Zone(d) if isinstance(d, dict) else d for d in zones) if z.valid()]
        self.dwell_default = float(dwell_default or DWELL_DEFAULT_S)
        self.version = version
        self._cache = {}

    @classmethod
    def from_config(cls, cfg: dict, cam_key: str) -> "ZoneSet":
        """จากผลของ GET /internal/config: เลือกกล้องที่ key ตรงกับ cam_key"""
        det = cfg.get("detection") or {}
        for c in cfg.get("cameras") or []:
            if str(c.get("key", "")).lower() == cam_key.lower():
                return cls(c.get("zones") or [], det.get("dwell_sec_default", DWELL_DEFAULT_S), cfg.get("version"))
        return cls([], det.get("dwell_sec_default", DWELL_DEFAULT_S), cfg.get("version"))

    def active(self, mode: str, kind: str, W: int, H: int):
        """[(Zone, จุดพิกเซล)] ของชนิดนี้ที่ใช้ในโหมดนี้"""
        k = (mode, kind, W, H)
        if k not in self._cache:
            self._cache[k] = [(z, z.px(W, H)) for z in self.zones
                              if z.kind == kind and z.enabled and mode in z.active_modes]
        return self._cache[k]

    def __bool__(self):
        return bool(self.zones)

    def summary(self) -> str:
        n = {k: sum(z.kind == k for z in self.zones) for k in KINDS}
        return f"แนวรั้ว {n['fence_line']} เฝ้าระวัง {n['watch']} ยกเว้น {n['ignore']} บัง {n['privacy_mask']}"

    # ---- ใช้ในแต่ละเฟรม ----
    def mask_privacy(self, frame, mode: str):
        """ทาสีดำพื้นที่บังความเป็นส่วนตัว คืนภาพใหม่ (ไม่แก้ภาพเดิมของตัวอ่านกล้อง) หรือภาพเดิมถ้าไม่มี"""
        H, W = frame.shape[:2]
        polys = self.active(mode, "privacy_mask", W, H)
        if not polys:
            return frame
        import cv2
        import numpy as np
        out = frame.copy()
        cv2.fillPoly(out, [np.array(p, np.int32) for _, p in polys], (0, 0, 0))
        return out

    def ignored(self, box, mode: str, W: int, H: int) -> bool:
        f = foot_of(box)
        return any(point_in_polygon(f, p) for _, p in self.active(mode, "ignore", W, H))

    def update(self, tr, box, vt: float, mode: str, W: int, H: int):
        """อัปเดตเวลาในพื้นที่เฝ้าระวังและการข้ามแนวรั้วของ track นี้ (เรียกหลัง Pipeline.observe)
        ตั้งค่าใน track:
            zone_time / zone_limit  เวลาที่อยู่ในพื้นที่ (วินาที) และเกณฑ์ ของพื้นที่ที่ใกล้เกณฑ์ที่สุด
                                    None = กล้องนี้ไม่มีพื้นที่เฝ้าระวังเลย กฎใช้เวลาที่อยู่ในภาพแบบเดิม
                                    inf  = มีพื้นที่เฝ้าระวัง แต่ไม่ได้ตั้งให้ทำงานในโหมดนี้ -> ไม่ตัดสินจากเวลา
            zone_name               ชื่อพื้นที่นั้น
            crossed / cross_name    เท้าข้ามแนวรั้วตามทิศที่ตั้งแล้ว (ค้างไว้ตลอด track)"""
        f = foot_of(box)
        prev_t = getattr(tr, "zone_t", None)
        dt = 0.0 if prev_t is None else min(max(vt - prev_t, 0.0), MAX_GAP_S)
        tr.zone_t = vt

        watch = self.active(mode, "watch", W, H)
        if watch:
            times = tr.__dict__.setdefault("zone_times", {})
            best = None
            for z, poly in watch:
                if point_in_polygon(f, poly):
                    times[z.id] = times.get(z.id, 0.0) + dt     # ผลรวมช่วงเวลาระหว่างเฟรม = N_in / FPS (สมการ 2.9)
                limit = float(z.dwell_sec or self.dwell_default)
                t = times.get(z.id, 0.0)
                if best is None or t / limit > best[0] / best[1]:
                    best = (t, limit, z.name)
            tr.zone_time, tr.zone_limit, tr.zone_name = best
        elif any(z.kind == "watch" and z.enabled for z in self.zones):
            tr.zone_time, tr.zone_limit, tr.zone_name = 0.0, float("inf"), None
        else:
            tr.zone_time, tr.zone_limit, tr.zone_name = 0.0, None, None

        fences = self.active(mode, "fence_line", W, H)
        sides = tr.__dict__.setdefault("fence_sides", {})
        for z, line in fences:
            s = fence_side(line, f, FENCE_EPS * H)
            st = sides.setdefault(z.id, [0, 0, 0])      # [ด้านที่ยืนยันแล้ว, ด้านที่กำลังนับ, จำนวนเฟรม]
            if s == 0:
                continue
            if s == st[0]:
                st[1], st[2] = 0, 0
                continue
            st[2] = st[2] + 1 if s == st[1] else 1
            st[1] = s
            if st[2] < FENCE_HOLD:
                continue
            old, st[0], st[1], st[2] = st[0], s, 0, 0
            if old == 0:        # เพิ่งเห็นครั้งแรก ยังไม่รู้ว่ามาจากด้านไหน ไม่นับเป็นการข้าม
                continue
            if z.direction == "both" or (z.direction == "in" and s > 0) or (z.direction == "out" and s < 0):
                tr.crossed, tr.cross_name, tr.cross_id = True, z.name, z.id

    def vlm_fence(self, mode: str, W: int, H: int, zone_id=None):
        """แนวรั้วสำหรับวาดเส้นสีแดงในภาพที่ส่งให้ Qwen3-VL (พิกเซล) หรือ None
        คนที่ข้ามแนวรั้วแล้ว = เส้นที่ข้าม (zone_id) ไม่งั้นใช้เส้นแรกที่ทำงานในโหมดนี้"""
        f = self.active(mode, "fence_line", W, H)
        for z, p in f:
            if zone_id is not None and z.id == zone_id:
                return p
        return f[0][1] if f else None

    def draw(self, vis, mode: str):
        """วาดแนวรั้ว (เขียว) พื้นที่เฝ้าระวัง (เหลือง) พื้นที่ยกเว้น (เทา) ลงบนภาพแสดงผล"""
        import cv2
        import numpy as np
        H, W = vis.shape[:2]
        for kind, color, closed in (("watch", (0, 220, 255), True), ("ignore", (160, 160, 160), True),
                                    ("fence_line", (80, 190, 60), False)):
            for _, p in self.active(mode, kind, W, H):
                cv2.polylines(vis, [np.array(p, np.int32)], closed, color, 2, cv2.LINE_AA)
        return vis


def load_file(path: str, cam_key: str) -> ZoneSet:
    """ไฟล์ JSON: ผลของ /internal/config ทั้งก้อน, {"zones": [...]} หรือรายการพื้นที่ [...]"""
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(d, list):
        return ZoneSet(d)
    if "cameras" in d:
        return ZoneSet.from_config(d, cam_key)
    return ZoneSet(d.get("zones") or [], d.get("dwell_sec_default", DWELL_DEFAULT_S), d.get("version"))


def fetch_config(url: str, api_key: str, timeout: float = 5.0) -> dict:
    req = urllib.request.Request(url.rstrip("/") + "/internal/config", headers={"X-Api-Key": api_key})
    with urllib.request.urlopen(req, timeout=timeout) as r:     # noqa: S310  URL มาจาก .env ของเราเอง
        return json.loads(r.read().decode("utf-8"))


class ZoneSource(threading.Thread):
    """โหลดพื้นที่จากระบบหลังบ้านทุก every_s วินาที ใช้ชุดใหม่เมื่อ version เปลี่ยน
    ระบบหลังบ้านล่ม = ใช้ชุดล่าสุดที่โหลดได้ต่อไป (ไม่หยุดเฝ้าบ้าน)"""

    def __init__(self, url: str, api_key: str, cam_key: str, every_s: float = 5.0, log=None):
        super().__init__(daemon=True)
        self.url, self.api_key, self.cam_key, self.every_s = url, api_key, cam_key, every_s
        self.log = log or (lambda *a: print(*a, file=sys.stderr))
        self.zones = ZoneSet()
        self.loaded = threading.Event()
        self.stop_flag = threading.Event()
        self._err = None

    def poll(self) -> bool:
        """โหลดหนึ่งครั้ง คืน True ถ้าได้ชุดใหม่"""
        try:
            cfg = fetch_config(self.url, self.api_key)
        except Exception as e:  # noqa: BLE001
            msg = f"{type(e).__name__}: {e}"
            if msg != self._err:
                self.log(f"โหลดพื้นที่จากระบบหลังบ้านไม่ได้ ({msg}) ใช้ชุดเดิมต่อ")
                self._err = msg
            return False
        if self._err:
            self.log("โหลดพื้นที่จากระบบหลังบ้านได้แล้ว")
            self._err = None
        self.loaded.set()
        if cfg.get("version") == self.zones.version and self.zones.version is not None:
            return False
        z = ZoneSet.from_config(cfg, self.cam_key)
        if not any(str(c.get("key", "")).lower() == self.cam_key.lower() for c in cfg.get("cameras") or []):
            self.log(f"ระบบหลังบ้านไม่มีกล้อง key '{self.cam_key}' (ตั้ง BACKEND_CAM ให้ตรงกับหน้าตั้งค่ากล้อง)")
        self.zones = z
        self.log(f"โหลดพื้นที่ชุดที่ {z.version}: {z.summary()}")
        return True

    def run(self):
        while not self.stop_flag.wait(self.every_s):
            self.poll()


def wait_first(src: ZoneSource, timeout: float = 5.0):
    """โหลดครั้งแรกก่อนเริ่มเฝ้า (ไม่เกิน timeout วินาที)"""
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        if src.poll() or src.loaded.is_set():
            return
        time.sleep(1.0)
