"""
รันการทดลองชุด YOLO + qwen3-vl:4b-instruct ทั้ง 6 รุ่น ต่อเนื่อง
ใช้น้ำหนัก YOLO ชุดเดียวกับชุด 8B (runs/compare/<รุ่น>/weights/best.pt เทรน 50 epochs)
เพื่อให้ตัวแปรที่ต่างกันมีแค่ขนาดของ Qwen3-VL -> ทดสอบชุดเดิม + holdout -> บันทึก Excel ทันทีที่แต่ละรุ่นเสร็จ
รันซ้ำได้ ขั้นที่เสร็จแล้วจะถูกข้าม

    python scripts/run_experiments_4b.py
ผลลัพธ์: results/qwen3-vl-4b/<รุ่น>/summary.json และ .../holdout/summary.json
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["YOLOv8l", "YOLOv9c", "YOLOv10l", "YOLO11l", "YOLO12l", "YOLO26l"]
VLM = "qwen3-vl:4b-instruct"
TAG = "qwen3-vl-4b"
PY = sys.executable


def run(args):
    print(">>", " ".join(args), flush=True)
    subprocess.run([PY, *args], cwd=ROOT, check=True)


def main():
    subprocess.run(["ollama", "stop", "qwen3-vl:8b-instruct"], check=False)  # คืน VRAM ของรุ่น 8B
    for name in ORDER:
        w = f"runs/compare/{name}/weights/best.pt"
        if not (ROOT / w).exists():  # ถ้ายังไม่มีน้ำหนัก ให้เทรน 50 epochs ก่อน (เหมือนชุด 8B)
            run(["scripts/train_all.py", "--only", name])
        out = ROOT / "results" / TAG / name
        if not (out / "summary.json").exists():
            run(["src/pipeline.py", "--weights", w, "--name", f"{TAG}/{name}", "--vlm-model", VLM])
        if not (out / "holdout" / "summary.json").exists():
            run(["src/pipeline.py", "--weights", w, "--name", f"{TAG}/{name}", "--vlm-model", VLM,
                 "--set", "holdout"])
        run(["scripts/record_results.py"])  # จดบันทึกทันทีเมื่อรุ่นนี้เสร็จ
        print(f"DONE {name} + {VLM}", flush=True)
    subprocess.run(["ollama", "stop", VLM], check=False)
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
