"""
รันการทดลองทั้งหมดต่อเนื่อง: ทีละรุ่น -> เทรน 50 epochs -> ทดสอบ YOLO+Qwen3-VL -> บันทึก Excel ทันที
รันซ้ำได้ ขั้นที่เสร็จแล้วจะถูกข้าม

    python scripts/run_experiments.py
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["YOLOv8l", "YOLOv9c", "YOLOv10l", "YOLO11l", "YOLO12l", "YOLO26l"]
PY = sys.executable


def run(args):
    print(">>", " ".join(args), flush=True)
    subprocess.run([PY, *args], cwd=ROOT, check=True)


def main():
    for name in ORDER:
        run(["scripts/train_all.py", "--only", name])
        if not (ROOT / "results" / name / "summary.json").exists():
            # ปล่อย VRAM ของ Ollama ก่อนเทรนรุ่นถัดไปจะทำโดย keep_alive หมดอายุ / สั่ง stop
            run(["src/pipeline.py", "--weights", f"runs/compare/{name}/weights/best.pt", "--name", name])
            subprocess.run(["ollama", "stop", "qwen3-vl:8b-instruct"], check=False)
        if not (ROOT / "results" / name / "holdout" / "summary.json").exists():  # ชุดทดสอบเพิ่ม (holdout)
            run(["src/pipeline.py", "--weights", f"runs/compare/{name}/weights/best.pt", "--name", name,
                 "--set", "holdout"])
            subprocess.run(["ollama", "stop", "qwen3-vl:8b-instruct"], check=False)
        run(["scripts/record_results.py"])
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
