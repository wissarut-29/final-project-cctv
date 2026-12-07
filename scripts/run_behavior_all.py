"""
ทดสอบพฤติกรรม YOLO 6 รุ่น x Qwen3-VL 2 ขนาด (8B, 4B) x ชุดทดสอบ original / holdout / fence
ใช้ best.pt ชุดเดิม (runs/compare/<รุ่น>/weights/best.pt) ไม่เทรนใหม่
เขียนผลลงโฟลเดอร์ใหม่ results/<tag>/<vlm>/<รุ่น>/ จึงไม่ทับผลเดิมใน results/<รุ่น> และ results/qwen3-vl-4b/<รุ่น>
รันซ้ำได้ ชุดที่มี summary.json แล้วจะถูกข้าม ถ้าชุดไหนล้มเหลวจะจดไว้แล้วไปชุดถัดไป

    python scripts/run_behavior_all.py                       # ทั้งหมด (tag = server_20261207)
    python scripts/run_behavior_all.py --vlm 4b --models YOLO11l --sets fence
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["YOLOv8l", "YOLOv9c", "YOLOv10l", "YOLO11l", "YOLO12l", "YOLO26l"]
VLMS = {"8b": "qwen3-vl:8b-instruct", "4b": "qwen3-vl:4b-instruct"}
SETS = ["original", "holdout", "fence"]
OLLAMA = "http://localhost:11434"


def unload(model: str) -> None:
    """ปล่อย VRAM ของโมเดลใน Ollama (เทียบเท่า ollama stop)"""
    try:
        req = urllib.request.Request(OLLAMA + "/api/generate", method="POST",
                                     data=json.dumps({"model": model, "keep_alive": 0}).encode())
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as e:  # noqa: BLE001
        print(f"   (unload {model} ไม่สำเร็จ: {e})", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="server_20261207")
    ap.add_argument("--vlm", nargs="+", choices=list(VLMS), default=list(VLMS))
    ap.add_argument("--models", nargs="+", choices=ORDER, default=ORDER)
    ap.add_argument("--sets", nargs="+", choices=SETS, default=SETS)
    a = ap.parse_args()

    failed, t0 = [], time.time()
    for v in a.vlm:
        for other in VLMS.values():  # เหลือ VLM ใน GPU แค่ตัวที่กำลังทดสอบ
            if other != VLMS[v]:
                unload(other)
        for name in a.models:
            w = f"runs/compare/{name}/weights/best.pt"
            for s in a.sets:
                out = ROOT / "results" / a.tag / f"qwen3-vl-{v}" / name
                summ = (out if s == "original" else out / s) / "summary.json"
                if summ.exists():
                    print(f"-- ข้าม {v} {name} {s} (มีผลแล้ว)", flush=True)
                    continue
                cmd = [sys.executable, "src/pipeline.py", "--weights", w, "--vlm-model", VLMS[v],
                       "--name", f"{a.tag}/qwen3-vl-{v}/{name}", "--set", s]
                print(f">> [{time.time() - t0:7.0f}s] {v} {name} {s}", flush=True)
                if subprocess.run(cmd, cwd=ROOT).returncode != 0 or not summ.exists():
                    failed.append(f"{v} {name} {s}")
                    print(f"!! ล้มเหลว: {v} {name} {s}", flush=True)
        unload(VLMS[v])
    print(f"\nเสร็จใน {(time.time() - t0) / 60:.1f} นาที", flush=True)
    print("ล้มเหลว: " + ", ".join(failed) if failed else "ALL DONE ครบทุกชุด", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
