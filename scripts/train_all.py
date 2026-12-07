"""
เทรน YOLO ไซซ์ L ทั้ง 6 รุ่น (50 epochs) แล้วประเมินบน test set
รันซ้ำได้: รุ่นที่เทรนเสร็จแล้ว (มี results.json) จะถูกข้าม

    python scripts/train_all.py
    python scripts/train_all.py --only yolov8l
ผลลัพธ์: runs/compare/<รุ่น>/  (weights/best.pt, results.csv, results.json)
"""
import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "dataset" / "data.yaml"
RUNS = ROOT / "runs" / "compare"

MODELS = {  # ชื่อที่ใช้ในรายงาน -> ไฟล์น้ำหนักตั้งต้น
    "YOLOv8l": "yolov8l.pt",
    "YOLOv9c": "yolov9c.pt",   # Ultralytics ไม่มี v9-l ตัวที่เทียบเท่า (ขนาดใกล้ L) คือ v9c
    "YOLOv10l": "yolov10l.pt",
    "YOLO11l": "yolo11l.pt",
    "YOLO12l": "yolo12l.pt",
    "YOLO26l": "yolo26l.pt",
}

HYP = dict(epochs=50, imgsz=640, batch=8, optimizer="AdamW", lr0=0.001, cos_lr=True,
           patience=100, workers=4, seed=42, deterministic=False, amp=True)
AUG = dict(scale=0.5, fliplr=0.5, degrees=0.0, translate=0.1, hsv_h=0.015, hsv_s=0.7, hsv_v=0.4,
           mosaic=1.0, close_mosaic=10)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    from ultralytics import YOLO

    for name, w in MODELS.items():
        if a.only and name not in a.only:
            continue
        out = RUNS / name
        if (out / "results.json").exists():
            print(f"[skip] {name}")
            continue
        print(f"\n===== {name} =====", flush=True)
        last = out / "weights" / "last.pt"
        tfile = out / "train_seconds.txt"  # สะสมเวลาเทรนกรณีถูกหยุดแล้ว resume
        prev_s = float(tfile.read_text()) if tfile.exists() else 0.0
        t0 = time.time()
        if last.exists() and (out / "results.csv").exists():
            print(f"[resume] {name} จาก {last}", flush=True)
            YOLO(str(last)).train(resume=True)
        else:
            prev_s = 0.0
            model = YOLO(str(ROOT / "weights" / w))
            model.train(data=str(DATA), project=str(RUNS), name=name, exist_ok=True, device=0, **HYP, **AUG)
        train_s = prev_s + time.time() - t0
        tfile.write_text(str(train_s))

        df = pd.read_csv(out / "results.csv")
        df.columns = [c.strip() for c in df.columns]
        if "time" in df.columns:  # Ultralytics บันทึกเวลาสะสมไว้ (ถูกต้องแม้มีการ resume)
            train_s = float(df["time"].max())
        best = YOLO(str(out / "weights" / "best.pt"))
        m = best.val(data=str(DATA), split="test", imgsz=640, batch=8, device=0, plots=True,
                     project=str(out), name="test", exist_ok=True)
        sp = m.speed  # ms ต่อภาพ
        per_img_ms = sp["preprocess"] + sp["inference"] + sp["postprocess"]
        per_class = {best.names[i]: round(float(m.box.maps[i]), 4) for i in range(len(best.names))}
        res = {
            "model": name, "weights": w, "train_seconds": round(train_s, 1),
            "epochs": int(df["epoch"].max()),
            "max_precision": float(df["metrics/precision(B)"].max()),
            "max_recall": float(df["metrics/recall(B)"].max()),
            "max_map50": float(df["metrics/mAP50(B)"].max()),
            "max_map50_95": float(df["metrics/mAP50-95(B)"].max()),
            "min_box_loss": float(df["train/box_loss"].min()),
            "min_val_box_loss": float(df["val/box_loss"].min()),
            "test_precision": float(m.box.mp), "test_recall": float(m.box.mr),
            "test_map50": float(m.box.map50), "test_map50_95": float(m.box.map),
            "test_map50_95_per_class": per_class,
            "test_ms_per_image": round(per_img_ms, 2),
            "test_inference_ms": round(sp["inference"], 2),
            "test_fps": round(1000 / per_img_ms, 1),
            "hyp": HYP, "aug": AUG,
        }
        (out / "results.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(res, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
