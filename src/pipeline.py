"""
ไปป์ไลน์ YOLO (ตรวจจับ 5 คลาส) + ByteTrack + Qwen3-VL (จำแนกพฤติกรรม 4 รูปแบบ) -> ระดับเหตุการณ์ 3 ระดับ
    ปกติ = กรอบเขียว   น่าสงสัย = กรอบเหลือง   ผู้บุกรุก = กรอบแดง

    python src/pipeline.py --weights runs/compare/YOLO26l/weights/best.pt --name YOLO26l
ทดสอบกับวิดีโอ/ภาพในตาราง TEST_SET แล้วบันทึกผลที่ results/<name>/ (วิดีโอ, ภาพ, summary.json)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vlm_client import BEHAVIOR_TH, SEVERITY, BehaviorVLM  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HMDB = ROOT / "data" / "videos" / "hmdb51" / "hmdb51"
TEST_IMG = ROOT / "data" / "dataset" / "images" / "test"

# (ไฟล์, พฤติกรรมจริง) — วิดีโอจาก HMDB51 ที่สอดคล้องกับงาน
TEST_VIDEOS = [
    ("climb/climb_074.avi", "fence_climbing"),   # Mexican_Climbing_Fence
    ("climb/climb_075.avi", "fence_climbing"),
    ("climb/climb_076.avi", "fence_climbing"),
    ("climb/climb_077.avi", "fence_climbing"),
    ("climb/climb_107.avi", "fence_climbing"),   # How to climb a fence
    ("walk/walk_235.avi", "passing"),            # คนเดินผ่านกลางแจ้ง
    ("walk/walk_283.avi", "passing"),
    ("walk/walk_287.avi", "passing"),
]
# ภาพจาก test set (เลือกอัตโนมัติ): prefix -> พฤติกรรมจริง
TEST_IMAGE_GROUPS = [("face_covered_", "face_covered", 5), ("parcel_foodbag_", "delivery", 5),
                     ("person_", "passing", 5)]

# ชุดทดสอบเพิ่ม (holdout) — ไม่เคยใช้ระหว่างปรับกฎ/prompt ใช้วัดผลหลังแก้อย่างเป็นธรรม
# เลือกจากภาพตัวอย่างกลางคลิปก่อนรัน (ไม่ได้ดูผลของระบบ)
HOLDOUT_VIDEOS = [
    ("jump/jump_016.avi", "fence_climbing"),     # ปีนกำแพง
    ("jump/jump_023.avi", "fence_climbing"),     # ปีนข้ามกำแพง
    ("jump/jump_045.avi", "fence_climbing"),     # ปีนรั้วตาข่าย
    ("jump/jump_046.avi", "fence_climbing"),     # กระโดดข้ามรั้วข้างซอย
    ("climb/climb_098.avi", "fence_climbing"),   # ปีนราวสะพาน
    ("climb/climb_108.avi", "fence_climbing"),   # ปีนบันไดข้ามกำแพงขึ้นดาดฟ้า
    ("walk/walk_001.avi", "passing"),            # เดินบนถนน
    ("walk/walk_009.avi", "passing"),            # เดินบนทางเท้า
    ("walk/walk_049.avi", "passing"),            # เดินผ่านหน้าร้าน
    ("walk/walk_242.avi", "passing"),            # เดินในสวนหน้าบ้าน
    ("walk/walk_258.avi", "passing"),            # เดินบนสนามหญ้า
    ("walk/walk_300.avi", "passing"),            # เดินบนทางเท้า
    ("walk/walk_340.avi", "passing"),            # เดินข้ามถนน
    ("walk/walk_468.avi", "passing"),            # เดินผ่านหน้าบ้านที่มีรั้ว
]
# ชุดทดสอบระดับผู้บุกรุกเพิ่ม (fence) — คัดด้วยตาจากภาพตัวอย่างเฟรม ไม่ได้ใช้ระบบช่วยคัด
# รายละเอียดแต่ละคลิป: data/videos/fence_climbing_candidates.csv (verdict = yes)
FENCE_VIDEOS = [(f"jump/jump_{i:03d}.avi", "fence_climbing") for i in
                (5, 6, 19, 20, 21, 49, 50, 51, 60, 63, 68, 71, 72, 73, 75, 85, 135, 136, 137)]

HOLDOUT_IMAGE_GROUPS = [("face_covered_", "face_covered", 10), ("parcel_foodbag_", "delivery", 10),
                        ("person_", "passing", 10)]

LEVEL_COLOR = {"normal": (0, 200, 0), "suspicious": (0, 220, 255), "intruder": (0, 0, 255)}  # BGR
LEVEL_TH = {"normal": "ปกติ", "suspicious": "น่าสงสัย", "intruder": "ผู้บุกรุก"}
LEVEL_RANK = {"normal": 0, "suspicious": 1, "intruder": 2}
NAMES = ["person", "helmet", "masked_face", "parcel_foodbag", "motorcycle"]
# ฟอนต์ไทยที่เก็บไว้ใน repo (สัญญาอนุญาต OFL) ใช้ตัวเดียวกันทั้ง Windows และเซิร์ฟเวอร์ Linux
# ภาพผลจะได้หน้าตาเหมือนกันทุกเครื่อง (ผลรุ่นก่อน 2026-12-07 วาดด้วย Tahoma)
FONT_PATH = ROOT / "assets" / "fonts" / "NotoSansThai-Regular.ttf"

# VLM ล้มเหลวติดกันเกินนี้ -> หยุดรันทันที (ไม่ให้ผลที่ได้จากกฎล้วน ๆ ถูกบันทึกเหมือนเป็นผลของ VLM)
VLM_MAX_CONSECUTIVE_ERRORS = 3


def overlap(inner, outer, pad=0.15):
    """สัดส่วนพื้นที่ของ inner ที่อยู่ในกรอบ outer (ขยายขอบ pad)"""
    w, h = outer[2] - outer[0], outer[3] - outer[1]
    ox0, oy0, ox1, oy1 = outer[0] - w * pad, outer[1] - h * pad, outer[2] + w * pad, outer[3] + h * pad
    iw = max(0, min(inner[2], ox1) - max(inner[0], ox0))
    ih = max(0, min(inner[3], oy1) - max(inner[1], oy0))
    a = max(1e-6, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return iw * ih / a


class Track:
    def __init__(self, tid, t):
        self.tid, self.t0, self.last_t = tid, t, t
        self.centers = deque(maxlen=300)
        self.frames = deque(maxlen=30)   # (frame, box) สำหรับส่ง VLM
        self.objs = set()
        self.n = 0
        self.vlm = None                  # BehaviorResult ล่าสุด
        self.vlm_at = -1e9               # เวลาวิดีโอที่เรียก VLM ล่าสุด
        self.max_rise = 0.0
        # ตั้งโดย src/zones.py เฉพาะโหมดรันสดที่มีพื้นที่จากแดชบอร์ด (การทดลองในบทที่ 4 ไม่มี = กฎแบบเดิม)
        self.zone_time, self.zone_limit = 0.0, None     # เวลาที่อยู่ในพื้นที่เฝ้าระวัง / เกณฑ์ (None = ไม่มีพื้นที่)
        self.crossed = False                            # เท้าข้ามแนวรั้วตามทิศที่ตั้ง

    def rule_behavior(self, H):
        """กฎเบื้องต้นจาก YOLO + tracker (ใช้เมื่อยังไม่มีผล VLM)"""
        xs = [c[0] for c in self.centers]
        turns = 0
        if len(xs) > 10:
            dx = np.diff(np.array(xs[::5]))
            d = np.sign(dx[np.abs(dx) > 0.03 * H])  # นับเฉพาะการเคลื่อนที่จริง ไม่นับกรอบสั่น
            turns = int(np.sum(d[1:] != d[:-1])) if len(d) > 1 else 0
        if self.max_rise > 0.15 * H or self.crossed:
            return "fence_climbing"
        carrier = {"parcel_foodbag", "motorcycle"} & self.objs
        if carrier and "masked_face" in self.objs:
            # มีพัสดุ/มอเตอร์ไซค์ แต่ใบหน้าถูกปิด: กฎแยกไม่ออกว่าเป็นไรเดอร์หรือคนร้ายปลอมตัว
            # -> "ไม่ชัดเจน" (ระดับน่าสงสัย ไม่ปล่อยเป็นสีเขียว) ให้ Qwen เป็นผู้ตัดสิน
            return "unclear"
        if "masked_face" in self.objs or ("helmet" in self.objs and not carrier):
            return "face_covered"
        if "parcel_foodbag" in self.objs:
            return "delivery"
        if self.loiter_exceeded() or turns >= 3:
            return "loitering"
        return "passing"

    def loiter_exceeded(self) -> bool:
        """อยู่นานเกินเกณฑ์: มีพื้นที่เฝ้าระวัง = เวลาที่เท้าอยู่ในพื้นที่เกินเกณฑ์ของพื้นที่
        ไม่มี = อยู่ในภาพนานกว่า 20 วินาที (เกณฑ์เดิมที่ใช้ในการทดลอง)"""
        if self.zone_limit is not None:
            return self.zone_time > self.zone_limit
        return self.last_t - self.t0 > 20

    def behavior(self, H):
        if self.vlm is not None and self.vlm.behavior != "unclear" and not self.vlm.error:
            return self.vlm.behavior, "VLM"
        return self.rule_behavior(H), "rule"


class Drawer:
    def __init__(self):
        self.font = ImageFont.truetype(FONT_PATH, 14)
        self.font_s = ImageFont.truetype(FONT_PATH, 11)

    def draw(self, frame, persons, objects, level, banner):
        """persons: [(box, level, text)], objects: [(box, cls_name, conf)]"""
        img = frame.copy()
        H, W = img.shape[:2]
        for box, cname, conf in objects:  # วัตถุอื่นใช้สีตามระดับเหตุการณ์รวมของเฟรม
            x0, y0, x1, y1 = map(int, box)
            cv2.rectangle(img, (x0, y0), (x1, y1), LEVEL_COLOR[level], 1)
        for box, lv, _ in persons:
            x0, y0, x1, y1 = map(int, box)
            cv2.rectangle(img, (x0, y0), (x1, y1), LEVEL_COLOR[lv], 2)
        pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        d = ImageDraw.Draw(pil)
        for box, cname, conf in objects:
            d.text((box[0] + 2, box[1] + 1), f"{cname} {conf:.2f}", font=self.font_s,
                   fill=LEVEL_COLOR[level][::-1])
        for box, lv, text in persons:
            tw = d.textlength(text, font=self.font_s)
            y = max(0, box[1] - 15)
            d.rectangle([box[0], y, box[0] + tw + 4, y + 14], fill=LEVEL_COLOR[lv][::-1])
            d.text((box[0] + 2, y), text, font=self.font_s, fill=(0, 0, 0))
        d.rectangle([0, H - 40, W, H], fill=(0, 0, 0))
        d.text((4, H - 39), f"ระดับ: {LEVEL_TH[level]}", font=self.font, fill=LEVEL_COLOR[level][::-1])
        d.text((4, H - 21), banner, font=self.font_s, fill=(255, 255, 255))
        return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


class Pipeline:
    def __init__(self, weights, vlm: BehaviorVLM, conf=0.3, vlm_first_frames=20, vlm_every_s=2.0,
                 max_vlm_tracks=2, allow_vlm_errors=False, keep_side: int | None = None):
        """keep_side: ย่อภาพที่เก็บไว้ส่ง VLM ให้ด้านยาวไม่เกินค่านี้ (None = เก็บภาพเต็ม เหมือนตอนทดลอง)
        ควรตั้งเท่ากับ max_side ของ VLM ภาพที่ส่งจริงจะเท่าเดิม แต่ RAM ต่อคนลดลงมาก
        (ภาพ 2560x1440 = 11 MB x 30 เฟรม = ~330 MB ต่อคน, ย่อเหลือ 640 px = ~21 MB)"""
        from ultralytics import YOLO
        self.model = YOLO(weights)
        self.vlm, self.conf, self.allow_vlm_errors = vlm, conf, allow_vlm_errors
        self.vlm_first_frames, self.vlm_every_s, self.max_vlm_tracks = vlm_first_frames, vlm_every_s, max_vlm_tracks
        self.keep_side = keep_side
        self.frame_scale = 1.0          # อัตราส่วนภาพที่เก็บ / ภาพจริง (ใช้ย่อพิกัดแนวรั้วให้ตรงกัน)
        self.drawer = Drawer()
        self.vlm_calls = self.vlm_errors = self.vlm_streak = 0

    def _split(self, r):
        persons, objects = [], []
        if r.boxes is None or len(r.boxes) == 0:
            return persons, objects
        ids = r.boxes.id.int().tolist() if r.boxes.id is not None else [None] * len(r.boxes)
        for b, c, s, tid in zip(r.boxes.xyxy.tolist(), r.boxes.cls.int().tolist(), r.boxes.conf.tolist(), ids):
            (persons if c == 0 else objects).append((b, NAMES[c], s, tid))
        return persons, objects

    def _assoc(self, pbox, objects):
        return {cn for b, cn, s, _ in objects if overlap(b, pbox) > 0.5}

    def observe(self, tracks: dict, persons, objects, frame, vt: float):
        """อัปเดต track ของทุกคนในเฟรมนี้ (ใช้ร่วมกันทั้งการทดลองและโหมดรันสด src/live.py)"""
        stored = None   # ภาพที่เก็บ ทำครั้งเดียวต่อเฟรมแล้วใช้ร่วมกันทุก track (ไม่มีใครแก้ภาพนี้ annotate ทำสำเนาเอง)
        for b, _, s, tid in persons:
            if tid is None:
                continue
            tr = tracks.setdefault(tid, Track(tid, vt))
            tr.last_t, tr.n = vt, tr.n + 1
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            bh = b[3] - b[1]
            # ปีน = ทั้งตัวเลื่อนขึ้น (ขอบบนและขอบล่างขึ้นพร้อมกัน) โดยที่ความสูงคนไม่หดลง
            # - คนเดินห่างกล้อง: ขอบล่างขึ้นแต่กรอบเล็กลง
            # - คนนั่งขยับขา: ขอบล่างกระพือขึ้นลงแต่ขอบบนแทบไม่ขยับ
            rises = [min(c[1] - b[3], c[3] - b[1]) for c in tr.centers if bh >= 0.75 * c[2]]
            if rises:
                tr.max_rise = max(tr.max_rise, max(rises))
            tr.centers.append((cx, b[3], bh, b[1]))
            tr.objs |= self._assoc(b, objects)
            if stored is None:
                stored = self._keep(frame)
            k = self.frame_scale
            tr.frames.append((stored, b if k == 1.0 else [v * k for v in b]))

    def _keep(self, frame):
        H, W = frame.shape[:2]
        if self.keep_side and max(H, W) > self.keep_side:
            k = self.keep_side / max(H, W)
            self.frame_scale = k
            return cv2.resize(frame, (round(W * k), round(H * k)), interpolation=cv2.INTER_AREA)
        self.frame_scale = 1.0
        return frame.copy()

    def _vlm_call(self, tr, H):
        frames = [f for f, _ in tr.frames]
        boxes = [b for _, b in tr.frames]
        ctx = {"dwell_seconds": round(tr.last_t - tr.t0, 1), "objects_detected": sorted(tr.objs),
               "vertical_rise_px": round(tr.max_rise, 1), "frame_height_px": H,
               "note": "no fence line is drawn; judge the fence/wall/gate from the image itself"
                       + ("; this is a single still image" if len(frames) == 1 else "")}
        res = self.vlm.analyze(frames, boxes, None, ctx)
        self.vlm_calls += 1
        if res.error:
            # เดิมตรงนี้เงียบ: track จะกลับไปใช้กฎ (decided_by=rule) โดยไม่มีใครรู้ว่า VLM ล่ม
            self.vlm_errors += 1
            self.vlm_streak += 1
            print(f"[VLM ERROR {self.vlm_errors}/{self.vlm_calls}] {res.error}", file=sys.stderr, flush=True)
            if not self.allow_vlm_errors and self.vlm_streak >= VLM_MAX_CONSECUTIVE_ERRORS:
                sys.exit(f"หยุดรัน: Qwen3-VL ล้มเหลวติดกัน {self.vlm_streak} ครั้ง ({res.error})\n"
                         "ผลที่ได้จะเป็นของกฎล้วน ๆ ไม่ใช่ VLM -> ตรวจ log ของ Ollama ก่อน "
                         "(ถ้าตั้งใจรันต่อ ใช้ --allow-vlm-errors)")
        else:
            self.vlm_streak = 0
        return res

    # ------------------------------------------------------------------ video
    def run_video(self, path: Path, gt: str, out_dir: Path):
        cap = cv2.VideoCapture(str(path))
        fps_src = cap.get(cv2.CAP_PROP_FPS) or 30
        W, H = int(cap.get(3)), int(cap.get(4))
        n_total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        out_path = out_dir / f"{path.stem}_result.mp4"
        writer = cv2.VideoWriter(str(out_path), cv2.VideoWriter_fourcc(*"mp4v"), fps_src, (W, H))
        self.model.predictor = None  # รีเซ็ต tracker ต่อวิดีโอ
        err0 = self.vlm_errors
        tracks: dict[int, Track] = {}
        t_yolo = t_vlm = t_all = 0.0
        vlm_lat, n, worst = [], 0, "normal"
        snap, snap_rank = None, -1
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            T0 = time.perf_counter()
            vt = n / fps_src
            r = self.model.track(frame, persist=True, tracker="bytetrack.yaml", conf=self.conf, verbose=False)[0]
            t1 = time.perf_counter()
            t_yolo += t1 - T0
            persons, objects = self._split(r)
            self.observe(tracks, persons, objects, frame, vt)
            # เรียก VLM เฉพาะคนที่ใหญ่สุด max_vlm_tracks คน
            big = sorted([p for p in persons if p[3] is not None],
                         key=lambda p: -(p[0][2] - p[0][0]) * (p[0][3] - p[0][1]))[: self.max_vlm_tracks]
            tv = time.perf_counter()
            for b, _, s, tid in big:
                tr = tracks[tid]
                if tr.n >= min(self.vlm_first_frames, n_total // 3) and vt - tr.vlm_at >= self.vlm_every_s:
                    tr.vlm = self._vlm_call(tr, H)
                    tr.vlm_at = vt
                    vlm_lat.append(tr.vlm.latency_s)
            t_vlm += time.perf_counter() - tv
            # วาด
            plist, flevel = [], "normal"
            for b, _, s, tid in persons:
                if tid is not None and tid in tracks:
                    beh, src = tracks[tid].behavior(H)
                else:
                    beh, src = "passing", "rule"
                lv = SEVERITY.get(beh, "suspicious")
                if LEVEL_RANK[lv] > LEVEL_RANK[flevel]:
                    flevel = lv
                plist.append((b, lv, f"ID{tid} {s:.2f} {beh} ({src})"))
            if LEVEL_RANK[flevel] > LEVEL_RANK[worst]:
                worst = flevel
            t_all += time.perf_counter() - T0
            fps_now = (n + 1) / t_all if t_all else 0
            banner = (f"{path.name}  เฟรม {n + 1}/{n_total}  YOLO {1 / max(t1 - T0, 1e-6):.1f} FPS  "
                      f"รวม VLM {fps_now:.1f} FPS")
            vis = self.drawer.draw(frame, plist, [(b, c, s) for b, c, s, _ in objects], flevel, banner)
            writer.write(vis)
            rank = LEVEL_RANK[flevel] * 10000 + len(plist) * 100 + (n == n_total // 2)
            if rank > snap_rank and plist:
                snap, snap_rank = vis, rank
            n += 1
        cap.release()
        writer.release()
        snap_path = out_dir / f"{path.stem}_snapshot.jpg"
        if snap is not None:
            cv2.imwrite(str(snap_path), snap)
        # พฤติกรรมของวิดีโอ = พฤติกรรมของ track ที่รุนแรงสุด (ถ้าเท่ากันเลือก track ที่อยู่นานสุด)
        pred, pred_src = "no_person", "-"
        if tracks:
            best = max(tracks.values(),
                       key=lambda t: (LEVEL_RANK[SEVERITY.get(t.behavior(H)[0], "suspicious")] if t.n >= 5 else -1, t.n))
            pred, pred_src = best.behavior(H)
            vlm_reason = best.vlm.reason if best.vlm else ""
        else:
            vlm_reason = ""
        return {
            "source": f"HMDB51/{path.parent.name}/{path.name}", "type": "video", "gt_behavior": gt,
            "gt_level": SEVERITY[gt], "pred_behavior": pred, "pred_level": SEVERITY.get(pred, "normal"),
            "decided_by": pred_src, "vlm_reason": vlm_reason, "correct": pred == gt,
            "frames": n, "source_fps": round(fps_src, 2), "resolution": f"{W}x{H}",
            "duration_s": round(n / fps_src, 2),
            "yolo_track_fps": round(n / t_yolo, 2) if t_yolo else 0,
            "end_to_end_fps": round(n / t_all, 2) if t_all else 0,
            "vlm_calls": len(vlm_lat), "vlm_errors": self.vlm_errors - err0,
            "vlm_mean_latency_s": round(float(np.mean(vlm_lat)), 2) if vlm_lat else 0,
            "processing_seconds": round(t_all, 2), "tracks": len(tracks),
            "output_video": str(out_path.relative_to(ROOT)), "snapshot": str(snap_path.relative_to(ROOT)),
        }

    # ------------------------------------------------------------------ image
    def run_image(self, path: Path, gt: str, out_dir: Path):
        frame = cv2.imread(str(path))
        H, W = frame.shape[:2]
        err0 = self.vlm_errors
        T0 = time.perf_counter()
        r = self.model.predict(frame, conf=self.conf, verbose=False)[0]
        t1 = time.perf_counter()
        persons, objects = self._split(r)
        persons = sorted(persons, key=lambda p: -(p[0][2] - p[0][0]) * (p[0][3] - p[0][1]))
        plist, flevel, pred, src, reason, lat = [], "normal", "no_person", "-", "", 0.0
        for k, (b, _, s, _) in enumerate(persons):
            tr = Track(k, 0)
            tr.objs = self._assoc(b, objects)
            tr.frames.append((frame, b))
            if k < self.max_vlm_tracks:
                tr.vlm = self._vlm_call(tr, H)
                lat += tr.vlm.latency_s
            beh, bsrc = tr.behavior(H)
            lv = SEVERITY.get(beh, "suspicious")
            if k == 0 or LEVEL_RANK[lv] > LEVEL_RANK[flevel]:
                flevel, pred, src = lv, beh, bsrc
                reason = tr.vlm.reason if tr.vlm else ""
            plist.append((b, lv, f"{s:.2f} {beh} ({bsrc})"))
        t_all = time.perf_counter() - T0
        banner = f"{path.name}  YOLO {1 / (t1 - T0):.1f} FPS  รวม VLM {1 / t_all:.2f} FPS"
        vis = self.drawer.draw(frame, plist, [(b, c, s) for b, c, s, _ in objects], flevel, banner)
        out_path = out_dir / f"{path.stem}_result.jpg"
        cv2.imwrite(str(out_path), vis)
        return {
            "source": f"test/{path.name}", "type": "image", "gt_behavior": gt, "gt_level": SEVERITY[gt],
            "pred_behavior": pred, "pred_level": SEVERITY.get(pred, "normal"), "decided_by": src,
            "vlm_reason": reason, "correct": pred == gt, "frames": 1, "resolution": f"{W}x{H}",
            "objects": sorted({c for _, c, _, _ in objects} | ({"person"} if persons else set())),
            "yolo_ms": round((t1 - T0) * 1000, 1), "yolo_fps": round(1 / (t1 - T0), 2),
            "end_to_end_s": round(t_all, 3), "end_to_end_fps": round(1 / t_all, 3),
            "vlm_calls": min(len(persons), self.max_vlm_tracks), "vlm_errors": self.vlm_errors - err0,
            "vlm_latency_s": round(lat, 2),
            "output_image": str(out_path.relative_to(ROOT)),
        }


def _candidates(prefix, need_object=True):
    lbl_dir = TEST_IMG.parent.parent / "labels" / "test"
    cands = []
    for p in sorted(TEST_IMG.glob(prefix + "*.jpg")):
        lines = (lbl_dir / (p.stem + ".txt")).read_text().split("\n")
        cls = {int(l.split()[0]) for l in lines if l.strip()}
        if 0 in cls and (prefix == "person_" or not need_object or len(cls) > 1):  # ต้องมีคน (+ วัตถุของกลุ่มนั้น)
            cands.append(p)
    return cands


def pick_test_images(groups=TEST_IMAGE_GROUPS, exclude=(), need_object=True):
    out = []
    for prefix, gt, k in groups:
        cands = [p for p in _candidates(prefix, need_object) if p not in exclude]
        step = max(1, len(cands) // k)
        out += [(p, gt) for p in cands[::step][:k]]
    return out


def pick_holdout_images():
    """ภาพชุด holdout: ไม่ซ้ำกับภาพชุดเดิม (ต้องมีคนในภาพ แต่ไม่บังคับว่า label ต้องมีวัตถุ)"""
    used = {p for p, _ in pick_test_images()}
    return [(p, gt) for p, gt in pick_test_images(HOLDOUT_IMAGE_GROUPS, used, need_object=False)
            if p.stem not in HOLDOUT_BAD_GT]


# ภาพที่ตัดออกเพราะ ground truth ใช้ไม่ได้ (ตรวจด้วยตาก่อนรัน ไม่ได้ดูผลของระบบ):
# ภาพ augment กลับหัวจาก Roboflow ไม่มีพัสดุ/การส่งของให้เห็น
HOLDOUT_BAD_GT = {"parcel_foodbag_077", "parcel_foodbag_078"}


def metrics(rows):
    labels = sorted({r["gt_behavior"] for r in rows})
    acc = sum(r["correct"] for r in rows) / len(rows)
    per = {}
    for c in labels:
        tp = sum(r["gt_behavior"] == c and r["pred_behavior"] == c for r in rows)
        fp = sum(r["gt_behavior"] != c and r["pred_behavior"] == c for r in rows)
        fn = sum(r["gt_behavior"] == c and r["pred_behavior"] != c for r in rows)
        p = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        per[c] = {"precision": p, "recall": rc, "f1": 2 * p * rc / (p + rc) if p + rc else 0.0, "support": tp + fn}
    mp = float(np.mean([v["precision"] for v in per.values()]))
    mr = float(np.mean([v["recall"] for v in per.values()]))
    mf = float(np.mean([v["f1"] for v in per.values()]))
    lvl_acc = sum(r["gt_level"] == r["pred_level"] for r in rows) / len(rows)
    return {"accuracy": acc, "macro_precision": mp, "macro_recall": mr, "macro_f1": mf,
            "level_accuracy": lvl_acc, "per_class": per, "n": len(rows)}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # ข้อความเตือน VLM เป็นภาษาไทย
    ap = argparse.ArgumentParser()
    ap.add_argument("--weights", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--vlm-model", default="qwen3-vl:8b-instruct")
    ap.add_argument("--set", choices=["original", "holdout", "fence"], default="original")
    ap.add_argument("--allow-vlm-errors", action="store_true",
                    help="รันต่อแม้ Qwen3-VL ล้มเหลวติดกัน (ผลจะมาจากกฎ ต้องดู vlm_errors ใน summary)")
    a = ap.parse_args()
    out_dir = ROOT / "results" / a.name
    if a.set == "holdout":
        out_dir = out_dir / "holdout"
        videos, images = HOLDOUT_VIDEOS, pick_holdout_images()
    elif a.set == "fence":
        out_dir = out_dir / "fence"
        videos, images = FENCE_VIDEOS, []
    else:
        videos, images = TEST_VIDEOS, pick_test_images()
    out_dir.mkdir(parents=True, exist_ok=True)
    vlm = BehaviorVLM(model=a.vlm_model, max_frames=6, max_side=640)
    if not vlm.is_ready():
        sys.exit("Ollama ไม่พร้อม")
    vlm.warmup()
    pipe = Pipeline(a.weights, vlm, allow_vlm_errors=a.allow_vlm_errors)
    pipe.model.predict(np.zeros((480, 640, 3), np.uint8), verbose=False)  # warmup YOLO

    rows = []
    for rel, gt in videos:
        r = pipe.run_video(HMDB / rel, gt, out_dir)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        rows.append(r)
    for p, gt in images:
        r = pipe.run_image(p, gt, out_dir)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        rows.append(r)
    vids = [r for r in rows if r["type"] == "video"]
    imgs = [r for r in rows if r["type"] == "image"]
    summary = {
        "model": a.name, "weights": a.weights, "vlm": a.vlm_model, "test_set": a.set,
        "behavior_all": metrics(rows),
        "behavior_video": metrics(vids) if vids else None,
        "behavior_image": metrics(imgs) if imgs else None,
        "video_yolo_fps_mean": round(float(np.mean([r["yolo_track_fps"] for r in vids])), 2) if vids else None,
        "video_e2e_fps_mean": round(float(np.mean([r["end_to_end_fps"] for r in vids])), 2) if vids else None,
        "image_yolo_fps_mean": round(float(np.mean([r["yolo_fps"] for r in imgs])), 2) if imgs else None,
        # จำนวนภาพ / เวลารวม (ค่าเฉลี่ยของ FPS รายภาพจะสูงเกินจริงเมื่อมีภาพที่ไม่พบคนและไม่ได้เรียก Qwen)
        "image_e2e_fps_mean": round(len(imgs) / sum(r["end_to_end_s"] for r in imgs), 3) if imgs else None,
        "vlm_latency_mean_s": round(float(np.mean([r["vlm_mean_latency_s"] for r in vids if r["vlm_calls"]] +
                                                  [r["vlm_latency_s"] / r["vlm_calls"] for r in imgs if r["vlm_calls"]])), 2),
        "vlm_calls_total": pipe.vlm_calls, "vlm_errors_total": pipe.vlm_errors,
        "rows": rows,
    }
    if pipe.vlm_errors:
        print(f"\n*** เตือน: Qwen3-VL ล้มเหลว {pipe.vlm_errors}/{pipe.vlm_calls} ครั้ง "
              "แถวที่ได้รับผลจะตัดสินด้วยกฎแทน (ดู vlm_errors ในแต่ละแถว) ***\n", file=sys.stderr, flush=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
