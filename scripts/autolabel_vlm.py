"""
สร้าง label แบบ YOLO ให้ภาพที่ยังไม่มีกรอบวัตถุ
    - helmet / masked_face / parcel_foodbag  -> ให้ Qwen3-VL (Ollama) หากรอบ (grounding)
    - person / motorcycle                    -> ใช้ yolo11x.pt (COCO) เติมกรอบ

ใช้
    python scripts/autolabel_vlm.py --folders Helmet face_covered parcel_foodbag
    python scripts/autolabel_vlm.py --folders Helmet --limit 5 --preview data/autolabel_preview

ผลลัพธ์: <folder>/labels/<ชื่อภาพ>.txt  (class xc yc w h แบบ normalized)
คลาส: 0 person, 1 helmet, 2 masked_face, 3 parcel_foodbag, 4 motorcycle
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
NAMES = ["person", "helmet", "masked_face", "parcel_foodbag", "motorcycle"]
COLORS = [(0, 200, 0), (255, 200, 0), (255, 0, 0), (0, 128, 255), (200, 0, 200)]

VLM_LABELS = {
    "helmet": 1,
    "masked_face": 2,
    "parcel_foodbag": 3,
}

PROMPT = """Locate every instance of these objects in the image and output bounding boxes.
Categories:
- "helmet": a helmet that is worn on a person's head or held/visible (motorcycle helmet, safety/hard hat). Box only the helmet itself.
- "masked_face": a human face that is deliberately covered or hidden (balaclava, ski mask, scarf/cloth over nose and mouth, hood + mask). Box the face/head region only. Do NOT include ordinary medical/surgical masks without other concealment.
- "parcel_foodbag": a parcel / cardboard box / package, or a food delivery bag/box (thermal bag, delivery backpack, delivery box on motorcycle, plastic food bag). Box the object only.
Return JSON: {"objects": [{"label": "<category>", "bbox_2d": [x1, y1, x2, y2]}]} with coordinates normalized to 0-1000.
If none are present return {"objects": []}."""

SCHEMA = {
    "type": "object",
    "properties": {
        "objects": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string", "enum": list(VLM_LABELS)},
                    "bbox_2d": {"type": "array", "items": {"type": "number"}},
                },
                "required": ["label", "bbox_2d"],
            },
        }
    },
    "required": ["objects"],
}


def encode(img: Image.Image, max_side=896) -> str:
    s = max_side / max(img.size)
    if s < 1:
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def vlm_detect(img: Image.Image, model: str, host: str) -> list[tuple[int, list[float]]]:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT, "images": [encode(img)]}],
        "format": SCHEMA, "stream": False, "keep_alive": "5m",  # กติกา GPU ของเครื่องแม่ข่าย
        "options": {"temperature": 0, "num_ctx": 4096},
    }
    req = urllib.request.Request(host + "/api/chat", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        raw = json.loads(r.read().decode())["message"]["content"]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0)) if m else {"objects": []}
    out = []
    for o in data.get("objects", []):
        c = VLM_LABELS.get(o.get("label"))
        b = o.get("bbox_2d") or []
        if c is None or len(b) != 4:
            continue
        x1, y1, x2, y2 = [min(max(float(v) / 1000.0, 0.0), 1.0) for v in b]
        if x2 - x1 < 0.01 or y2 - y1 < 0.01:
            continue
        out.append((c, [(x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1]))
    return out


def iou(a, b):
    ax0, ay0, ax1, ay1 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx0, by0, bx1, by1 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    iw, ih = max(0, min(ax1, bx1) - max(ax0, bx0)), max(0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    return inter / (a[2] * a[3] + b[2] * b[3] - inter + 1e-9)


def dedup(boxes):
    keep = []
    for c, b in boxes:
        if not any(c == kc and iou(b, kb) > 0.6 for kc, kb in keep):
            keep.append((c, b))
    return keep


def draw(img: Image.Image, boxes, path: Path):
    img = img.copy()
    d = ImageDraw.Draw(img)
    W, H = img.size
    for c, (xc, yc, w, h) in boxes:
        x0, y0, x1, y1 = (xc - w / 2) * W, (yc - h / 2) * H, (xc + w / 2) * W, (yc + h / 2) * H
        d.rectangle([x0, y0, x1, y1], outline=COLORS[c], width=3)
        d.text((x0 + 3, y0 + 3), NAMES[c], fill=COLORS[c])
    img.save(path)


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--folders", nargs="+", required=True)
    ap.add_argument("--model", default="qwen3-vl:8b-instruct")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--yolo", default=str(ROOT / "weights" / "yolo11x.pt"))
    ap.add_argument("--yolo-conf", type=float, default=0.45)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--preview", help="บันทึกภาพที่วาดกรอบแล้วไว้ตรวจ")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args()

    from ultralytics import YOLO
    yolo = YOLO(a.yolo)
    coco_map = {0: 0, 3: 4}  # COCO person -> 0, motorcycle -> 4
    prev = Path(a.preview) if a.preview else None
    if prev:
        prev.mkdir(parents=True, exist_ok=True)

    for folder in a.folders:
        fdir = ROOT / folder
        ldir = fdir / "labels"
        ldir.mkdir(exist_ok=True)
        (ldir / "classes.txt").write_text("\n".join(NAMES) + "\n", encoding="utf-8")
        imgs = sorted(p for p in fdir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
        if a.limit and len(imgs) > a.limit:  # เลือกแบบกระจายเท่า ๆ กัน (ภาพต่อเนื่องจากวิดีโอซ้ำกันมาก)
            imgs = [imgs[round(k * (len(imgs) - 1) / (a.limit - 1))] for k in range(a.limit)]
        t0, n_done, stats = time.time(), 0, [0] * 5
        for i, p in enumerate(imgs):
            lbl = ldir / (p.stem + ".txt")
            if lbl.exists() and not a.overwrite:
                continue
            try:
                img = Image.open(p).convert("RGB")
            except Exception as e:  # ไฟล์ภาพเสีย -> ข้าม
                print(f"[skip broken] {p.name}: {e}")
                continue
            boxes = []
            try:
                boxes += vlm_detect(img, a.model, a.host)
            except Exception as e:
                print(f"[warn] {p.name}: {e}")
                continue
            r = yolo.predict(img, conf=a.yolo_conf, classes=list(coco_map), verbose=False)[0]
            for c, b in zip(r.boxes.cls.tolist(), r.boxes.xywhn.tolist()):
                boxes.append((coco_map[int(c)], b))
            boxes = dedup(boxes)
            lbl.write_text("\n".join(f"{c} {b[0]:.6f} {b[1]:.6f} {b[2]:.6f} {b[3]:.6f}" for c, b in boxes),
                           encoding="utf-8")
            for c, _ in boxes:
                stats[c] += 1
            n_done += 1
            if prev and i % 50 == 0:
                draw(img, boxes, prev / f"{folder}_{p.stem}.jpg")
            if n_done % 50 == 0:
                el = time.time() - t0
                print(f"[{folder}] {i + 1}/{len(imgs)}  {el / n_done:.2f}s/img  boxes={dict(zip(NAMES, stats))}",
                      flush=True)
        print(f"[{folder}] done {n_done} images in {time.time() - t0:.0f}s  boxes={dict(zip(NAMES, stats))}",
              flush=True)


if __name__ == "__main__":
    main()
