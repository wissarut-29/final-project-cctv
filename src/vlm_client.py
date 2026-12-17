"""
เรียก Qwen3-VL ผ่าน Ollama เพื่อจำแนกพฤติกรรมบุคคลหน้าบ้าน (วัตถุประสงค์ 1.2.2)

ติดตั้ง
    1) ติดตั้ง Ollama จาก https://ollama.com/download
    2) ollama pull qwen3-vl:8b-instruct      (ประมาณ 6.2 GB)
       หมายเหตุ: tag "qwen3-vl:8b" เฉย ๆ คือรุ่น Thinking ซึ่งช้า อย่าใช้
    3) pip install pillow numpy

ใช้ในโค้ด
    from vlm_client import BehaviorVLM
    vlm = BehaviorVLM()
    vlm.warmup()                                  # โหลดโมเดลเข้า GPU ล่วงหน้า
    res = vlm.analyze(
        frames=[f1, f2, f3, f4],                  # numpy BGR จาก OpenCV / PIL.Image / path
        person_boxes=[b1, b2, b3, b4],            # (x1, y1, x2, y2) ของคนเป้าหมาย ต่อเฟรม
        fence_line=[(0, 420), (1280, 380)],       # จุดของแนวรั้ว (พิกัดพิกเซล)
        context={"dwell_seconds": 45, "direction_changes": 3,
                 "objects_detected": ["helmet", "parcel_foodbag", "motorcycle"]},
    )
    print(res.behavior, res.confidence, res.reason, res.latency_s)
    print(res.message_th("away"))                 # ข้อความภาษาไทยสำหรับส่ง LINE

ทดสอบจาก command line
    python src/vlm_client.py f1.jpg f2.jpg f3.jpg --fence "0,420;1280,380" --box "500,200,700,650"
"""
from __future__ import annotations

import argparse
import base64
import http.client
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from PIL import Image, ImageDraw

# ---------------------------------------------------------------------------
# พฤติกรรมเป้าหมาย (ขอบเขต 1.3.2 ข้อ 4) และระดับเหตุการณ์ (ข้อ 5)
# ---------------------------------------------------------------------------
BEHAVIORS = ["delivery", "passing", "loitering", "fence_climbing", "face_covered", "unclear"]

BEHAVIOR_TH = {
    "delivery": "พนักงานส่งพัสดุหรือส่งอาหาร",
    "passing": "บุคคลเดินผ่าน",
    "loitering": "บุคคลเดินวนเวียน",
    "fence_climbing": "บุคคลปีนรั้วหรือข้ามแนวรั้วเข้ามาในบ้าน",
    "face_covered": "บุคคลสวมหมวกนิรภัยหรือปิดบังใบหน้า",
    "unclear": "ไม่สามารถระบุพฤติกรรมได้ชัดเจน",
}

SEVERITY = {  # ปกติ / น่าสงสัย / ผู้บุกรุก
    "delivery": "normal",
    "passing": "normal",
    "loitering": "suspicious",
    "face_covered": "suspicious",
    "fence_climbing": "intruder",
    "unclear": "suspicious",
}

SYSTEM_PROMPT = """You are a home-security video analyst. You receive several frames (in time order) \
from ONE fixed CCTV camera at the front of a house in Thailand.
- The RED line is the fence / property boundary. The house side is the side away from the street.
- The GREEN box marks the TARGET person. Judge only this person.
- Frame numbers are written in the top-left corner.

- If no RED line is drawn, judge the fence / wall / gate / railing from the image itself.
- The scene may not show a house or a fence at all. That is NOT a reason for "unclear": \
still classify from the person's appearance, carried items, posture and movement.

Classify the target person's behavior into exactly one category:
- delivery: parcel or food delivery worker (carries or hands over a box/parcel/food bag, wears a delivery uniform, \
or rides a motorcycle with a delivery box). A delivery worker may wear a helmet, cap, face mask or neck buff; that is still delivery.
- passing: walks past or is simply present without stopping to look into the property, without delivery items and without hiding the face.
- loitering: lingers, walks back and forth, or repeatedly looks into the property without a clear purpose.
- fence_climbing: climbs on/over a fence, wall, gate or railing, or crosses the RED line into the property.
- face_covered: deliberately hides the face (balaclava, mask with hood, helmet worn while on foot near the house) and is NOT a delivery worker.
- unclear: ONLY when the target person is barely visible or the frames are too dark/blurred to judge.

If only ONE frame is given, movement over time cannot be seen, so do not answer "loitering".
Priority if several apply: fence_climbing > face_covered > loitering > delivery > passing.
A delivery worker wearing a motorcycle helmet is "delivery", not "face_covered".
Answer ONLY with JSON matching the schema. Keep "reason" to one short English sentence describing the visual evidence."""

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "behavior": {"type": "string", "enum": BEHAVIORS},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
    },
    "required": ["behavior", "confidence", "reason"],
}


@dataclass
class BehaviorResult:
    behavior: str
    confidence: float
    reason: str
    latency_s: float
    raw: str = ""
    error: str | None = None

    @property
    def severity(self) -> str:
        return SEVERITY.get(self.behavior, "suspicious")

    def message_th(self, mode: str = "away") -> str:
        """ข้อความภาษาไทยสำหรับแจ้งเตือน (mode = 'home' หรือ 'away')"""
        level = {"normal": "ปกติ", "suspicious": "น่าสงสัย", "intruder": "ผู้บุกรุก"}[self.severity]
        icon = {"normal": "ℹ️", "suspicious": "⚠️", "intruder": "🚨"}[self.severity]
        mode_th = "ไม่อยู่บ้าน" if mode == "away" else "อยู่บ้าน"
        return (f"{icon} ระดับ: {level}\n"
                f"พฤติกรรม: {BEHAVIOR_TH.get(self.behavior, self.behavior)}\n"
                f"ความมั่นใจ: {self.confidence * 100:.0f}%\n"
                f"โหมด: {mode_th}\n"
                f"เวลา: {time.strftime('%d/%m/%Y %H:%M:%S')}")


# ---------------------------------------------------------------------------
# เตรียมภาพ
# ---------------------------------------------------------------------------
def to_pil(frame: Any) -> Image.Image:
    if isinstance(frame, Image.Image):
        return frame.convert("RGB")
    if isinstance(frame, (str, Path)):
        return Image.open(frame).convert("RGB")
    try:  # numpy array จาก OpenCV (BGR)
        import numpy as np
        if isinstance(frame, np.ndarray):
            arr = frame[..., ::-1] if frame.ndim == 3 and frame.shape[2] == 3 else frame
            return Image.fromarray(np.ascontiguousarray(arr)).convert("RGB")
    except ImportError:
        pass
    raise TypeError(f"ไม่รองรับชนิดภาพ: {type(frame)}")


def annotate(img: Image.Image, idx: int, box=None, fence=None) -> Image.Image:
    img = img.copy()
    d = ImageDraw.Draw(img)
    w = max(2, img.width // 300)
    if fence and len(fence) >= 2:
        d.line([tuple(map(float, p)) for p in fence], fill=(255, 0, 0), width=w * 2)
    if box is not None:
        d.rectangle([float(v) for v in box], outline=(0, 255, 0), width=w)
    label = f"#{idx + 1}"
    d.rectangle([0, 0, 14 + 12 * len(label), 26], fill=(0, 0, 0))
    d.text((6, 6), label, fill=(255, 255, 255))
    return img


def encode(img: Image.Image, max_side: int, quality: int = 85) -> str:
    s = max_side / max(img.size)
    if s < 1:
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def pick_evenly(items: Sequence, k: int) -> list[int]:
    n = len(items)
    if n <= k:
        return list(range(n))
    return [round(i * (n - 1) / (k - 1)) for i in range(k)]


# ---------------------------------------------------------------------------
# ตัวเรียก Ollama
# ---------------------------------------------------------------------------
class BehaviorVLM:
    def __init__(self, model: str = "qwen3-vl:8b-instruct", host: str = "http://localhost:11434",
                 max_frames: int = 6, max_side: int = 768, timeout: float = 120.0,
                 keep_alive: str = "5m", num_ctx: int = 8192):
        # keep_alive 5m ตามกติกา GPU ของเครื่องแม่ข่าย (ปล่อย VRAM หลังว่าง 5 นาที)
        # ค่านี้ส่งไปกับทุกคำขอ จึงมีผลเหนือ OLLAMA_KEEP_ALIVE ของเซิร์ฟเวอร์
        self.model, self.host = model, host.rstrip("/")
        self.max_frames, self.max_side = max_frames, max_side
        self.timeout, self.keep_alive, self.num_ctx = timeout, keep_alive, num_ctx

    # -- HTTP --------------------------------------------------------------
    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(self.host + path, data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # Ollama ส่งสาเหตุจริงมาในเนื้อความ (เช่น CUDA error ตอนโมเดลล่ม) ข้อความ "HTTP Error 500" เฉย ๆ ไม่พอ debug
            try:
                body = e.read().decode("utf-8", "replace").strip()[:300]
            except Exception:  # noqa: BLE001
                body = ""
            raise RuntimeError(f"HTTP {e.code}: {body or e.reason}") from e
        if isinstance(data, dict) and data.get("error"):
            raise RuntimeError(f"Ollama error: {data['error']}")
        return data

    def is_ready(self) -> bool:
        """เช็กว่า Ollama ทำงานและมีโมเดลนี้แล้ว"""
        try:
            with urllib.request.urlopen(self.host + "/api/tags", timeout=5) as r:
                tags = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError):
            return False
        names = {m.get("name") for m in tags.get("models", [])}
        return self.model in names

    def warmup(self) -> None:
        """โหลดโมเดลและส่วนประมวลผลภาพเข้า GPU ล่วงหน้า ครั้งแรกที่ตรวจพบเหตุจะได้ไม่ช้า
        (ถ้าโหลดแค่โมเดลโดยไม่ส่งภาพ การเรียกครั้งแรกจริงยังช้าได้ถึงหลายสิบวินาที)"""
        self._post("/api/generate", {"model": self.model, "prompt": "", "keep_alive": self.keep_alive})
        self.analyze([Image.new("RGB", (64, 64), (128, 128, 128))])

    # -- main ----------------------------------------------------------------
    def analyze(self, frames: Sequence[Any], person_boxes: Sequence[Any] | None = None,
                fence_line: Sequence[Sequence[float]] | None = None,
                context: dict | None = None) -> BehaviorResult:
        if not frames:
            raise ValueError("ต้องมีอย่างน้อย 1 เฟรม")
        idx = pick_evenly(frames, self.max_frames)
        images = []
        for n, i in enumerate(idx):
            box = person_boxes[i] if person_boxes is not None and i < len(person_boxes) else None
            images.append(encode(annotate(to_pil(frames[i]), n, box, fence_line), self.max_side))

        user = f"{len(images)} frames in time order."
        if context:
            user += "\nTracker/detector info for the target person: " + json.dumps(context, ensure_ascii=False)
        user += "\nClassify the target person's behavior."

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user, "images": images},
            ],
            "format": RESPONSE_SCHEMA,
            "stream": False,
            "keep_alive": self.keep_alive,
            "options": {"temperature": 0, "num_ctx": self.num_ctx},
        }
        t0 = time.perf_counter()
        try:
            resp = self._post("/api/chat", payload)
            raw = resp.get("message", {}).get("content", "")
        # ทุกแบบของการล้มเหลวต้องกลายเป็น error (ไม่ใช่ exception หลุด) ตัวนับ error ใน pipeline/live จะได้นับครบ
        # HTTPException = Ollama ตัดการเชื่อมต่อกลางทาง, ValueError = เนื้อความไม่ใช่ JSON,
        # RuntimeError = HTTP error / {"error": ...} จาก _post, AttributeError = JSON ผิดโครงสร้าง
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException,
                ValueError, RuntimeError, AttributeError) as e:
            return BehaviorResult("unclear", 0.0, "", time.perf_counter() - t0, error=f"Ollama: {e}")
        latency = time.perf_counter() - t0
        return self._parse(raw, latency)

    @staticmethod
    def _parse(raw: str, latency: float) -> BehaviorResult:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", raw, re.S)
            try:
                data = json.loads(m.group(0)) if m else {}
            except json.JSONDecodeError:
                data = {}
        if not isinstance(data, dict):  # เช่น โมเดลตอบเป็นข้อความหรือ list ล้วน
            data = {}
        beh =str(data.get("behavior", "unclear")).strip().lower()
        if beh not in BEHAVIORS:
            beh = "unclear"
        try:
            conf = float(data.get("confidence", 0.0))
        except (TypeError, ValueError):
            conf = 0.0
        if conf > 1:  # บางครั้งโมเดลตอบเป็น 0-100
            conf /= 100
        conf = min(max(conf, 0.0), 1.0)
        err = None if data else "parse_error"
        return BehaviorResult(beh, conf, str(data.get("reason", "")), latency, raw, err)


# ---------------------------------------------------------------------------
def _parse_points(s: str) -> list[tuple[float, float]]:
    return [tuple(map(float, p.split(","))) for p in s.split(";") if p.strip()]


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="ทดสอบจำแนกพฤติกรรมด้วย Qwen3-VL ผ่าน Ollama")
    ap.add_argument("frames", nargs="+", help="ไฟล์ภาพเรียงตามเวลา")
    ap.add_argument("--fence", help='แนวรั้ว เช่น "0,420;1280,380"')
    ap.add_argument("--box", help='กรอบคนเป้าหมาย (ใช้กับทุกเฟรม) เช่น "500,200,700,650"')
    ap.add_argument("--model", default="qwen3-vl:8b-instruct")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--mode", choices=["home", "away"], default="away")
    ap.add_argument("--save-annotated", help="บันทึกภาพที่วาดรั้ว/กรอบแล้วไว้ในโฟลเดอร์นี้ (ไว้ตรวจ)")
    a = ap.parse_args()

    vlm = BehaviorVLM(model=a.model, host=a.host)
    if not vlm.is_ready():
        sys.exit(f"Ollama ไม่ทำงาน หรือยังไม่มีโมเดล  ->  ollama pull {a.model}")
    fence = _parse_points(a.fence) if a.fence else None
    boxes = [tuple(map(float, a.box.split(",")))] * len(a.frames) if a.box else None

    if a.save_annotated:
        out = Path(a.save_annotated)
        out.mkdir(parents=True, exist_ok=True)
        for n, f in enumerate(a.frames):
            annotate(to_pil(f), n, boxes[n] if boxes else None, fence).save(out / f"annotated_{n + 1}.jpg")

    res = vlm.analyze(a.frames, boxes, fence)
    print(json.dumps({"behavior": res.behavior, "confidence": res.confidence, "reason": res.reason,
                      "severity": res.severity, "latency_s": round(res.latency_s, 2), "error": res.error},
                     ensure_ascii=False, indent=2))
    print()
    print(res.message_th(a.mode))


if __name__ == "__main__":
    main()
