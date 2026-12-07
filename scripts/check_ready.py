"""
ตรวจความพร้อมก่อนรันการทดลอง (ไม่เทรน ไม่เขียนผลทับ)

    python scripts/check_ready.py            # ตรวจไฟล์ + โหลด YOLO 6 รุ่น + เรียก Qwen3-VL 2 ตัว
    python scripts/check_ready.py --no-vlm   # ข้ามการเรียก Qwen3-VL

ตรวจ: dataset (ภาพ/label ครบคู่), วิดีโอที่ pipeline ใช้, น้ำหนักตั้งต้น weights/*.pt,
best.pt ทั้ง 6 รุ่น (โหลดแล้วทำนายภาพ test 1 ภาพ), Ollama มี qwen3-vl 8B/4B และตอบได้จริง
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

YOLO_MODELS = {"YOLOv8l": "yolov8l.pt", "YOLOv9c": "yolov9c.pt", "YOLOv10l": "yolov10l.pt",
               "YOLO11l": "yolo11l.pt", "YOLO12l": "yolo12l.pt", "YOLO26l": "yolo26l.pt"}
VLM_MODELS = ["qwen3-vl:8b-instruct", "qwen3-vl:4b-instruct"]

ok_all = True


def report(ok: bool, msg: str) -> None:
    global ok_all
    ok_all &= ok
    print(("  [OK]   " if ok else "  [FAIL] ") + msg, flush=True)


def check_dataset() -> Path | None:
    print("== dataset")
    ds = ROOT / "data" / "dataset"
    first = None
    for s in ("train", "val", "test"):
        imgs = {p.stem for p in (ds / "images" / s).glob("*") if p.is_file()}
        lbls = {p.stem for p in (ds / "labels" / s).glob("*.txt")}
        report(bool(imgs) and imgs == lbls, f"{s}: ภาพ {len(imgs)} / label {len(lbls)}")
        if s == "test" and imgs:
            first = next(p for p in sorted((ds / "images" / s).glob("*")) if p.is_file())
    yaml = (ds / "data.yaml").read_text(encoding="utf-8")
    path_line = next((l for l in yaml.splitlines() if l.startswith("path:")), "")
    report(Path(path_line.split(":", 1)[1].strip()).resolve() == ds.resolve(), f"data.yaml {path_line}")
    return first


def check_videos() -> None:
    print("== วิดีโอทดสอบ (HMDB51)")
    import pipeline
    for name in ("TEST_VIDEOS", "HOLDOUT_VIDEOS", "FENCE_VIDEOS"):
        vids = getattr(pipeline, name, [])
        missing = [rel for rel, _ in vids if not (pipeline.HMDB / rel).is_file()]
        report(not missing, f"{name}: {len(vids) - len(missing)}/{len(vids)} ไฟล์" +
               (f" ขาด {missing[:3]}" if missing else ""))


def check_yolo(test_img: Path | None) -> None:
    print("== YOLO 6 รุ่น")
    from ultralytics import YOLO
    import torch
    report(torch.cuda.is_available(), f"CUDA: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'ไม่พบ'}")
    for name, base in YOLO_MODELS.items():
        report((ROOT / "weights" / base).is_file(), f"{name}: น้ำหนักตั้งต้น weights/{base}")
        best = ROOT / "runs" / "compare" / name / "weights" / "best.pt"
        if not best.is_file():
            report(False, f"{name}: ไม่มี {best.relative_to(ROOT)}")
            continue
        try:
            m = YOLO(str(best))
            t = time.time()
            r = m.predict(str(test_img), verbose=False)[0] if test_img else None
            n = len(r.boxes) if r is not None else 0
            report(list(m.names.values()) == ["person", "helmet", "masked_face", "parcel_foodbag", "motorcycle"],
                   f"{name}: best.pt โหลดได้ ทำนาย {n} กล่อง ({time.time() - t:.2f}s)")
            del m
        except Exception as e:  # noqa: BLE001
            report(False, f"{name}: {e}")


def check_vlm(test_img: Path | None) -> None:
    print("== Qwen3-VL ผ่าน Ollama")
    from vlm_client import BEHAVIORS, BehaviorVLM
    for model in VLM_MODELS:
        vlm = BehaviorVLM(model=model, timeout=300)
        try:
            t = time.time()
            res = vlm.analyze(frames=[str(test_img)])
            report(res.behavior in BEHAVIORS,
                   f"{model}: ตอบ '{res.behavior}' ({time.time() - t:.1f}s รวมโหลดโมเดล)")
        except Exception as e:  # noqa: BLE001
            report(False, f"{model}: {e}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-vlm", action="store_true")
    a = ap.parse_args()
    img = check_dataset()
    check_videos()
    check_yolo(img)
    if not a.no_vlm:
        check_vlm(img)
    print("\nพร้อมรัน" if ok_all else "\nยังไม่พร้อม: ดูบรรทัด [FAIL]")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
