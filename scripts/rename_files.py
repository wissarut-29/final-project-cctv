"""
เปลี่ยนชื่อไฟล์ภาพและวิดีโอให้อ่านง่าย เช่น helmet_0001.jpg, climb_001.avi

- ถ้ามีไฟล์ label (labels/<ชื่อเดิม>.txt) จะเปลี่ยนชื่อตามไปด้วย
- แก้ไฟล์แบ่ง train/test ของ HMDB51 ให้ใช้ชื่อใหม่
- บันทึกตารางชื่อเดิม -> ชื่อใหม่ไว้ที่ rename_log.csv ในแต่ละโฟลเดอร์ (ใช้อ้างอิงที่มา / ย้อนกลับได้)

    python scripts/rename_files.py            # ดูตัวอย่างก่อน (ไม่เปลี่ยนอะไร)
    python scripts/rename_files.py --apply    # เปลี่ยนชื่อจริง
    python scripts/rename_files.py --undo     # ย้อนกลับเป็นชื่อเดิมจาก rename_log.csv
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VID_EXT = {".avi", ".mp4", ".mov", ".mkv"}

# โฟลเดอร์ -> คำนำหน้าชื่อไฟล์
TARGETS = {
    "Person": "person",
    "Helmet": "helmet",
    "face_covered": "face_covered",
    "parcel_foodbag": "parcel_foodbag",
    "Motorcycle": "motorcycle",
    "data/videos/hmdb51/hmdb51/climb": "climb",
    "data/videos/hmdb51/hmdb51/climb_stairs": "climb_stairs",
    "data/videos/hmdb51/hmdb51/jump": "jump",
    "data/videos/hmdb51/hmdb51/run": "run",
    "data/videos/hmdb51/hmdb51/walk": "walk",
}
SPLITS_DIR = ROOT / "data/videos/hmdb51/testTrainMulti_7030_splits"
LOG = "rename_log.csv"


def plan_folder(folder: Path, prefix: str):
    files = sorted(f for f in folder.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXT | VID_EXT)
    width = max(3, len(str(len(files))))
    out = []
    for i, f in enumerate(files, 1):
        new = f"{prefix}_{i:0{width}d}{f.suffix.lower()}"
        out.append((f.name, new))
    return out


def two_phase_rename(folder: Path, pairs):
    """เปลี่ยนชื่อสองรอบผ่านชื่อชั่วคราว กันชื่อชนกัน"""
    tmp = []
    for i, (old, new) in enumerate(pairs):
        t = folder / f"__tmp_rename_{i}"
        (folder / old).rename(t)
        tmp.append((t, folder / new))
    for t, dst in tmp:
        t.rename(dst)


def rename_labels(folder: Path, pairs):
    lab = folder / "labels"
    if not lab.is_dir():
        return 0
    lp = [(Path(o).stem + ".txt", Path(n).stem + ".txt") for o, n in pairs if (lab / (Path(o).stem + ".txt")).exists()]
    two_phase_rename(lab, lp)
    return len(lp)


def update_splits(mapping: dict[str, str]):
    if not SPLITS_DIR.is_dir():
        return 0
    n = 0
    for t in SPLITS_DIR.glob("*.txt"):
        lines = t.read_text(encoding="utf-8").splitlines()
        new_lines = []
        for line in lines:
            parts = line.split()
            if parts and parts[0] in mapping:
                parts[0] = mapping[parts[0]]
                n += 1
            new_lines.append(" ".join(parts))
        t.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return n


def do_apply(dry: bool):
    split_map = {}
    for rel, prefix in TARGETS.items():
        folder = ROOT / rel
        if not folder.is_dir():
            print(f"[skip] ไม่พบ {rel}")
            continue
        if (folder / LOG).exists():
            print(f"[skip] {rel} เปลี่ยนชื่อไปแล้ว (มี {LOG})")
            continue
        pairs = plan_folder(folder, prefix)
        if not pairs:
            continue
        print(f"{rel}: {len(pairs)} ไฟล์   {pairs[0][0]}  ->  {pairs[0][1]}")
        if dry:
            continue
        with (folder / LOG).open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["old_name", "new_name"])
            w.writerows(pairs)
        two_phase_rename(folder, pairs)
        nl = rename_labels(folder, pairs)
        if nl:
            print(f"   + label {nl} ไฟล์")
        if folder.parent.name == "hmdb51":
            split_map.update(dict(pairs))
    if not dry and split_map:
        print(f"แก้ไฟล์ train/test split {update_splits(split_map)} บรรทัด")
    if dry:
        print("\n(ยังไม่ได้เปลี่ยนอะไร) รันอีกครั้งด้วย --apply เพื่อเปลี่ยนชื่อจริง")


def do_undo():
    split_map = {}
    for rel in TARGETS:
        folder = ROOT / rel
        log = folder / LOG
        if not log.exists():
            continue
        with log.open(encoding="utf-8-sig") as f:
            pairs = [(r["new_name"], r["old_name"]) for r in csv.DictReader(f)]
        two_phase_rename(folder, pairs)
        rename_labels(folder, pairs)
        if folder.parent.name == "hmdb51":
            split_map.update(dict(pairs))
        log.unlink()
        print(f"ย้อนกลับ {rel}: {len(pairs)} ไฟล์")
    if split_map:
        update_splits(split_map)


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--undo", action="store_true")
    a = ap.parse_args()
    if a.undo:
        do_undo()
    else:
        do_apply(dry=not a.apply)


if __name__ == "__main__":
    main()
