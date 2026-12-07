"""
รวมภาพ + label จาก 5 โฟลเดอร์ แล้วแบ่ง train/val/test = 70/15/15 (แบ่งแยกตามโฟลเดอร์ต้นทาง ให้ทุกชุดมีครบทุกคลาส)

    python scripts/build_dataset.py
ผลลัพธ์: data/dataset/{images,labels}/{train,val,test}, data/dataset/data.yaml, data/dataset/stats.csv
"""
import csv
import random
import shutil
import sys
from collections import Counter
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "dataset"
NAMES = ["person", "helmet", "masked_face", "parcel_foodbag", "motorcycle"]
FOLDERS = ["Person", "Helmet", "face_covered", "parcel_foodbag", "Motorcycle"]
RATIOS = (0.70, 0.15, 0.15)


def main(seed=42):
    sys.stdout.reconfigure(encoding="utf-8")
    if OUT.exists():
        shutil.rmtree(OUT)
    for sp in ("train", "val", "test"):
        (OUT / "images" / sp).mkdir(parents=True)
        (OUT / "labels" / sp).mkdir(parents=True)
    rnd = random.Random(seed)
    stats = {sp: Counter() for sp in ("train", "val", "test")}
    per_src = []
    for folder in FOLDERS:
        fdir = ROOT / folder
        pairs = []
        for img in sorted(fdir.glob("*.jpg")):
            lbl = fdir / "labels" / (img.stem + ".txt")
            if lbl.exists():  # ใช้เฉพาะภาพที่มี label แล้ว
                pairs.append((img, lbl))
        rnd.shuffle(pairs)
        n = len(pairs)
        n_tr, n_va = round(n * RATIOS[0]), round(n * RATIOS[1])
        split = {"train": pairs[:n_tr], "val": pairs[n_tr:n_tr + n_va], "test": pairs[n_tr + n_va:]}
        per_src.append((folder, n, len(split["train"]), len(split["val"]), len(split["test"])))
        for sp, rows in split.items():
            for img, lbl in rows:
                shutil.copy2(img, OUT / "images" / sp / img.name)
                lines = [l for l in lbl.read_text(encoding="utf-8").splitlines() if l.strip()]
                (OUT / "labels" / sp / lbl.name).write_text("\n".join(lines), encoding="utf-8")
                stats[sp]["images"] += 1
                for l in lines:
                    stats[sp][NAMES[int(l.split()[0])]] += 1

    (OUT / "data.yaml").write_text(yaml.safe_dump(
        {"path": str(OUT), "train": "images/train", "val": "images/val", "test": "images/test",
         "names": dict(enumerate(NAMES))}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    with (OUT / "stats.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["split", "images"] + NAMES)
        for sp in ("train", "val", "test"):
            w.writerow([sp, stats[sp]["images"]] + [stats[sp][c] for c in NAMES])
        w.writerow([])
        w.writerow(["source_folder", "total", "train", "val", "test"])
        w.writerows(per_src)
    for r in per_src:
        print(r)
    for sp in ("train", "val", "test"):
        print(sp, dict(stats[sp]))


if __name__ == "__main__":
    main()
