"""
ดาวน์โหลดและรวม Dataset สำหรับฝึก YOLO 5 คลาส (ตามขอบเขตโครงงาน 1.3.2 ข้อ 3)

    0 person          บุคคลทั่วไป
    1 helmet          หมวกนิรภัย
    2 masked_face     ใบหน้าที่มีสิ่งปิดบัง
    3 parcel_foodbag  กล่องพัสดุและถุงบรรจุอาหาร
    4 motorcycle      รถจักรยานยนต์

ขั้นตอน
    1) download  ดาวน์โหลดจาก Roboflow Universe (+ COCO เฉพาะ person/motorcycle)
    2) inspect   แสดงตารางว่าคลาสเดิมของแต่ละชุดถูกจับคู่เป็นคลาสไหน (ตรวจก่อน merge)
    3) merge     แปลง label, ลบภาพซ้ำ, แบ่ง train/val/test = 70/15/15, เขียน data.yaml
    4) autolabel (ทางเลือก) ใช้ YOLO ที่ฝึกบน COCO เติมกล่อง person/motorcycle
                 ให้ภาพจากชุดที่ไม่ได้ label สองคลาสนี้ไว้

ตัวอย่าง
    set ROBOFLOW_API_KEY=xxxx          (PowerShell: $env:ROBOFLOW_API_KEY="xxxx")
    python scripts/prepare_dataset.py download
    python scripts/prepare_dataset.py inspect
    python scripts/prepare_dataset.py merge
    python scripts/prepare_dataset.py autolabel     (ต้องติดตั้ง ultralytics)

ภาพที่เก็บเองหรือชุดที่ต้องโหลดมือ (เช่น EdgeVision จาก Mendeley) ให้วางไว้ที่
    data/raw/manual/<ชื่อชุด>/   โครงสร้างแบบ YOLO (images/ + labels/ + data.yaml หรือ classes.txt)
แล้วรัน inspect/merge ตามปกติ สคริปต์จะหยิบไปรวมให้อัตโนมัติ
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import hashlib
import json
import os
import random
import re
import shutil
import sys
import urllib.request
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "merged"

TARGET_NAMES = ["person", "helmet", "masked_face", "parcel_foodbag", "motorcycle"]
PERSON, HELMET, MASKED, PARCEL, MOTO = range(5)
IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


# ---------------------------------------------------------------------------
# รายการ Dataset บน Roboflow Universe
#   version=None  -> ใช้เวอร์ชันล่าสุด
#   overrides     -> บังคับจับคู่ชื่อคลาสเดิม (ตัวพิมพ์เล็ก) -> id ปลายทาง หรือ None = ทิ้ง
# ---------------------------------------------------------------------------
@dataclass
class RFDataset:
    key: str
    workspace: str
    project: str
    version: int | None = None
    overrides: dict[str, int | None] = field(default_factory=dict)


ROBOFLOW_DATASETS = [
    # หมวกนิรภัย
    RFDataset("helmet_mapua", "mapua-university", "motorcycle-helmet-detection-dataset", 8),
    RFDataset("helmet_cs173", "cs173-fzsws", "helmet-detection-ftjyw", 2),
    # ใบหน้าที่มีสิ่งปิดบัง
    RFDataset("face_hiding_univ", "university-8zqnr", "face-hiding-detection"),
    RFDataset("intruder_face_cover", "beneadie", "intruder-face-covering"),
    # ชุดนี้มี gun/knife/punch ด้วย ใช้แค่ balaclava กับ person
    RFDataset("face_hiding_thune", "thune", "face-hiding-detection-ljs7z"),
    # พัสดุ / ถุงอาหาร / พนักงานส่งของ
    RFDataset("packages", "joseph-nelson", "packages-g0ton", 5),
    RFDataset("hd_delivery", "skypler-25gao", "hd-object-detection"),
    RFDataset("delivery_man", "phase-2", "delivery-man-detection"),
    RFDataset("delivery_det", "kulibinrusik", "delivery-detection-oorso"),
    RFDataset("rider_thailand", "dadsdeeplearningnida", "rider-thailand"),
]


def map_class(name: str) -> int | None:
    """จับคู่ชื่อคลาสเดิม -> คลาสปลายทาง ด้วยคำสำคัญ (ตรวจผลด้วยคำสั่ง inspect เสมอ)"""
    n = re.sub(r"[\s\-_]+", "", name.lower())
    # คลาสเชิงปฏิเสธ / ไม่เกี่ยวข้อง -> ทิ้ง
    if re.match(r"^(no|non|not|without)", n) or "nohelmet" in n or "without" in n:
        return None
    if any(k in n for k in ("nothing", "glasses", "gun", "knife", "weapon", "punch", "slap", "plate")):
        return None
    # หน้ากากอนามัยไม่นับเป็นการปิดบังใบหน้าเพื่อก่อเหตุ
    if any(k in n for k in ("medicine", "medical", "surgical")):
        return None
    if "bikewithrider" in n or "riderwithbike" in n:
        return None  # กล่องครอบทั้งคนและรถ ไม่ตรงกับคลาสใด
    if "helmet" in n:
        return HELMET
    if any(k in n for k in ("balaclava", "scarf", "hood", "conceal", "facecover", "covered", "hidden", "masked", "mask")):
        return MASKED
    if any(k in n for k in ("package", "parcel", "box", "bag", "food")):
        return PARCEL
    if any(k in n for k in ("motorcycle", "motorbike", "moto", "scooter")):
        return MOTO
    if any(k in n for k in ("person", "people", "human", "pedestrian", "rider", "delivery", "driver", "man", "intruder")):
        return PERSON
    return None


# ---------------------------------------------------------------------------
# download
# ---------------------------------------------------------------------------
def download_roboflow(only: list[str] | None):
    api_key = os.environ.get("ROBOFLOW_API_KEY")
    if not api_key:
        sys.exit("ยังไม่ได้ตั้งค่า ROBOFLOW_API_KEY (สมัครฟรีที่ roboflow.com > Settings > API Keys)")
    from roboflow import Roboflow

    rf = Roboflow(api_key=api_key)
    for ds in ROBOFLOW_DATASETS:
        if only and ds.key not in only:
            continue
        dest = RAW / "roboflow" / ds.key
        if dest.exists() and any(dest.rglob("*.txt")):
            print(f"[skip] {ds.key} มีอยู่แล้ว")
            continue
        try:
            project = rf.workspace(ds.workspace).project(ds.project)
            ver = ds.version
            if ver is None:
                nums = [int(os.path.basename(str(v.version))) for v in project.versions()]
                if not nums:
                    raise RuntimeError("ไม่มีเวอร์ชันที่ export ได้")
                ver = max(nums)
            print(f"[download] {ds.key}  ({ds.workspace}/{ds.project} v{ver})")
            project.version(ver).download("yolov8", location=str(dest), overwrite=True)
        except Exception as e:  # ชุดใดชุดหนึ่งพังไม่ควรหยุดทั้งหมด
            print(f"[error] {ds.key}: {e}")


def _fetch(url: str, dest: Path):
    if dest.exists():
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)


def download_coco(n_person: int, n_moto: int, seed: int):
    """โหลดเฉพาะภาพ COCO ที่มี person / motorcycle (ไม่ต้องโหลด train2017 ทั้ง 18 GB)"""
    base = RAW / "coco"
    ann_zip = base / "annotations_trainval2017.zip"
    ann_json = base / "annotations" / "instances_train2017.json"
    base.mkdir(parents=True, exist_ok=True)
    if not ann_json.exists():
        print("[coco] ดาวน์โหลด annotations (~241 MB) ...")
        _fetch("http://images.cocodataset.org/annotations/annotations_trainval2017.zip", ann_zip)
        with zipfile.ZipFile(ann_zip) as z:
            z.extract("annotations/instances_train2017.json", base)
    print("[coco] อ่าน annotations ...")
    coco = json.loads(ann_json.read_text(encoding="utf-8"))
    cat = {c["name"]: c["id"] for c in coco["categories"]}
    cat_map = {cat["person"]: PERSON, cat["motorcycle"]: MOTO}

    imgs = {im["id"]: im for im in coco["images"]}
    boxes = defaultdict(list)
    for a in coco["annotations"]:
        if a["category_id"] in cat_map and not a.get("iscrowd", 0) and a["area"] > 400:
            boxes[a["image_id"]].append((cat_map[a["category_id"]], a["bbox"]))

    moto_ids = [i for i, b in boxes.items() if any(c == MOTO for c, _ in b)]
    person_ids = [i for i, b in boxes.items() if all(c == PERSON for c, _ in b)]
    rnd = random.Random(seed)
    rnd.shuffle(moto_ids)
    rnd.shuffle(person_ids)
    chosen = moto_ids[:n_moto] + person_ids[:n_person]

    img_dir, lbl_dir = base / "images", base / "labels"
    img_dir.mkdir(exist_ok=True)
    lbl_dir.mkdir(exist_ok=True)
    for iid in chosen:
        im = imgs[iid]
        W, H = im["width"], im["height"]
        lines = []
        for c, (x, y, w, h) in boxes[iid]:
            lines.append(f"{c} {(x + w / 2) / W:.6f} {(y + h / 2) / H:.6f} {w / W:.6f} {h / H:.6f}")
        (lbl_dir / (Path(im["file_name"]).stem + ".txt")).write_text("\n".join(lines))
    (base / "data.yaml").write_text(yaml.safe_dump({"names": TARGET_NAMES}), encoding="utf-8")

    print(f"[coco] ดาวน์โหลดภาพ {len(chosen)} ภาพ ...")
    jobs = [(imgs[i]["coco_url"], img_dir / imgs[i]["file_name"]) for i in chosen]
    done = 0
    with cf.ThreadPoolExecutor(16) as ex:
        for f in cf.as_completed([ex.submit(_fetch, u, d) for u, d in jobs]):
            try:
                f.result()
            except Exception as e:
                print(f"  [warn] {e}")
            done += 1
            if done % 500 == 0:
                print(f"  {done}/{len(jobs)}")


# ---------------------------------------------------------------------------
# อ่านชุดข้อมูลแบบ YOLO ทั่วไป
# ---------------------------------------------------------------------------
@dataclass
class Source:
    key: str
    root: Path
    names: list[str]
    mapping: dict[int, int | None]   # id เดิม -> id ใหม่


def read_names(root: Path) -> list[str]:
    for y in sorted(root.rglob("data.yaml")) + sorted(root.rglob("*.yaml")):
        try:
            d = yaml.safe_load(y.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(d, dict) and "names" in d:
            n = d["names"]
            return [n[k] for k in sorted(n)] if isinstance(n, dict) else list(n)
    for t in root.rglob("classes.txt"):
        return [l.strip() for l in t.read_text(encoding="utf-8").splitlines() if l.strip()]
    return []


def discover_sources() -> list[Source]:
    overrides = {d.key: d.overrides for d in ROBOFLOW_DATASETS}
    srcs = []
    candidates = []
    for group in ("roboflow", "manual"):
        g = RAW / group
        if g.exists():
            candidates += [p for p in sorted(g.iterdir()) if p.is_dir()]
    if (RAW / "coco" / "labels").exists():
        candidates.append(RAW / "coco")
    for root in candidates:
        key = root.name
        names = read_names(root)
        if not names:
            print(f"[warn] {key}: ไม่พบ data.yaml / classes.txt  ข้ามไป")
            continue
        ov = {k.lower(): v for k, v in overrides.get(key, {}).items()}
        if key == "coco":
            mapping = {i: i for i in range(len(TARGET_NAMES))}
        else:
            mapping = {i: (ov[n.lower()] if n.lower() in ov else map_class(n)) for i, n in enumerate(names)}
        srcs.append(Source(key, root, names, mapping))
    return srcs


def label_path_for(img: Path) -> Path:
    parts = list(img.parts)
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] == "images":
            parts[i] = "labels"
            return Path(*parts).with_suffix(".txt")
    return img.with_suffix(".txt")


def iter_pairs(root: Path):
    for img in root.rglob("*"):
        if img.suffix.lower() in IMG_EXT:
            yield img, label_path_for(img)


def convert_label(lbl: Path, mapping: dict[int, int | None]) -> list[str]:
    out = []
    if not lbl.exists():
        return out
    for line in lbl.read_text(encoding="utf-8").splitlines():
        p = line.split()
        if len(p) < 5:
            continue
        new = mapping.get(int(float(p[0])))
        if new is None:
            continue
        v = [float(x) for x in p[1:]]
        if len(v) == 4:
            xc, yc, w, h = v
        else:  # polygon (segmentation export) -> bbox
            xs, ys = v[0::2], v[1::2]
            x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
            xc, yc, w, h = (x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0
        if w <= 0 or h <= 0:
            continue
        out.append(f"{new} {xc:.6f} {yc:.6f} {w:.6f} {h:.6f}")
    return out


# ---------------------------------------------------------------------------
# inspect / merge
# ---------------------------------------------------------------------------
def cmd_inspect():
    srcs = discover_sources()
    if not srcs:
        sys.exit("ยังไม่มีข้อมูลใน data/raw  ให้รัน download ก่อน")
    report = ROOT / "data" / "class_mapping.csv"
    with report.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["dataset", "source_id", "source_name", "target"])
        for s in srcs:
            n_img = sum(1 for _ in iter_pairs(s.root))
            print(f"\n== {s.key}  ({n_img} ภาพ)")
            for i, n in enumerate(s.names):
                t = s.mapping.get(i)
                tname = TARGET_NAMES[t] if t is not None else "-- ทิ้ง --"
                print(f"   {i:>2} {n:<30} -> {tname}")
                w.writerow([s.key, i, n, tname])
    print(f"\nบันทึกตารางไว้ที่ {report}")
    print("ถ้าจับคู่ผิด ให้แก้ overrides ใน ROBOFLOW_DATASETS แล้วรัน inspect ใหม่")


def cmd_merge(seed: int, keep_empty: float, ratios=(0.70, 0.15, 0.15)):
    srcs = discover_sources()
    if not srcs:
        sys.exit("ยังไม่มีข้อมูลใน data/raw  ให้รัน download ก่อน")
    seen, items, empties = set(), [], []
    dup = 0
    for s in srcs:
        for img, lbl in iter_pairs(s.root):
            h = hashlib.md5(img.read_bytes()).hexdigest()
            if h in seen:
                dup += 1
                continue
            seen.add(h)
            lines = convert_label(lbl, s.mapping)
            (items if lines else empties).append((s.key, img, lines))

    rnd = random.Random(seed)
    rnd.shuffle(empties)
    n_bg = int(len(items) * keep_empty)
    items += empties[:n_bg]  # ภาพพื้นหลัง (ไม่มีวัตถุ) ช่วยลด false positive
    rnd.shuffle(items)

    n = len(items)
    n_tr, n_va = int(n * ratios[0]), int(n * ratios[1])
    splits = {"train": items[:n_tr], "val": items[n_tr:n_tr + n_va], "test": items[n_tr + n_va:]}

    if OUT.exists():
        shutil.rmtree(OUT)
    stats = defaultdict(Counter)
    covered = defaultdict(set)  # dataset -> คลาสที่ชุดนั้น label ไว้ (ใช้ตอน autolabel)
    for split, rows in splits.items():
        (OUT / "images" / split).mkdir(parents=True)
        (OUT / "labels" / split).mkdir(parents=True)
        for k, (key, img, lines) in enumerate(rows):
            stem = f"{key}__{k:06d}"
            shutil.copy2(img, OUT / "images" / split / (stem + img.suffix.lower()))
            (OUT / "labels" / split / (stem + ".txt")).write_text("\n".join(lines))
            stats[split]["images"] += 1
            for l in lines:
                stats[split][TARGET_NAMES[int(l.split()[0])]] += 1
    for s in srcs:
        covered[s.key] = sorted({t for t in s.mapping.values() if t is not None})

    (OUT / "data.yaml").write_text(
        yaml.safe_dump({"path": str(OUT), "train": "images/train", "val": "images/val",
                        "test": "images/test", "names": dict(enumerate(TARGET_NAMES))},
                       allow_unicode=True, sort_keys=False), encoding="utf-8")
    (OUT / "sources.json").write_text(json.dumps(covered, indent=2), encoding="utf-8")

    with (OUT / "stats.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        cols = ["images"] + TARGET_NAMES
        w.writerow(["split"] + cols)
        print(f"\n{'split':<6}" + "".join(f"{c:>16}" for c in cols))
        for split in ("train", "val", "test"):
            row = [stats[split][c] for c in cols]
            w.writerow([split] + row)
            print(f"{split:<6}" + "".join(f"{v:>16}" for v in row))
    print(f"\nภาพซ้ำที่ตัดออก: {dup}   ภาพพื้นหลังที่ใส่: {n_bg}")
    print(f"เสร็จแล้ว -> {OUT / 'data.yaml'}")


# ---------------------------------------------------------------------------
# autolabel: เติม person / motorcycle ให้ภาพที่ชุดต้นทางไม่ได้ label ไว้
# ---------------------------------------------------------------------------
def iou(a, b):
    ax0, ay0, ax1, ay1 = a[0] - a[2] / 2, a[1] - a[3] / 2, a[0] + a[2] / 2, a[1] + a[3] / 2
    bx0, by0, bx1, by1 = b[0] - b[2] / 2, b[1] - b[3] / 2, b[0] + b[2] / 2, b[1] + b[3] / 2
    iw, ih = max(0, min(ax1, bx1) - max(ax0, bx0)), max(0, min(ay1, by1) - max(ay0, by0))
    inter = iw * ih
    return inter / (a[2] * a[3] + b[2] * b[3] - inter + 1e-9)


def cmd_autolabel(model_name: str, conf: float):
    from ultralytics import YOLO

    covered = json.loads((OUT / "sources.json").read_text(encoding="utf-8"))
    model = YOLO(model_name)  # โมเดล COCO: 0=person, 3=motorcycle
    coco_to_target = {0: PERSON, 3: MOTO}
    added = Counter()
    for split in ("train", "val", "test"):
        for img in sorted((OUT / "images" / split).iterdir()):
            key = img.stem.split("__")[0]
            need = {t for t in (PERSON, MOTO) if t not in covered.get(key, [])}
            if not need:
                continue
            lbl = OUT / "labels" / split / (img.stem + ".txt")
            lines = [l for l in lbl.read_text().splitlines() if l.strip()]
            existing = [(int(l.split()[0]), [float(x) for x in l.split()[1:]]) for l in lines]
            r = model.predict(str(img), conf=conf, classes=list(coco_to_target), verbose=False)[0]
            for c, box in zip(r.boxes.cls.tolist(), r.boxes.xywhn.tolist()):
                t = coco_to_target[int(c)]
                if t not in need:
                    continue
                if any(ec == t and iou(eb, box) > 0.5 for ec, eb in existing):
                    continue
                lines.append(f"{t} {box[0]:.6f} {box[1]:.6f} {box[2]:.6f} {box[3]:.6f}")
                added[TARGET_NAMES[t]] += 1
            lbl.write_text("\n".join(lines))
    print("เติมกล่องอัตโนมัติ:", dict(added))
    print("ควรสุ่มเปิดดูผลใน labelImg / CVAT / Roboflow ก่อนนำไปฝึกจริง")


# ---------------------------------------------------------------------------
def main():
    # ให้แสดงภาษาไทยบน console ของ Windows ได้
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap =argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("download", help="ดาวน์โหลดจาก Roboflow + COCO")
    d.add_argument("--only", nargs="*", help="ระบุ key ของชุดที่ต้องการ (ค่าเริ่มต้น: ทั้งหมด)")
    d.add_argument("--skip-roboflow", action="store_true")
    d.add_argument("--skip-coco", action="store_true")
    d.add_argument("--coco-person", type=int, default=3000, help="จำนวนภาพ COCO ที่มีแต่คน")
    d.add_argument("--coco-moto", type=int, default=3000, help="จำนวนภาพ COCO ที่มีรถจักรยานยนต์")

    sub.add_parser("inspect", help="แสดงการจับคู่คลาสเดิม -> คลาสใหม่")

    m = sub.add_parser("merge", help="รวมทุกชุดและแบ่ง 70/15/15")
    m.add_argument("--keep-empty", type=float, default=0.05,
                   help="สัดส่วนภาพพื้นหลัง (ไม่มีวัตถุ) เทียบกับภาพที่มี label (ค่าเริ่มต้น 5%%)")

    a = sub.add_parser("autolabel", help="เติม person/motorcycle ด้วยโมเดล COCO")
    a.add_argument("--model", default="yolo11x.pt")
    a.add_argument("--conf", type=float, default=0.5)

    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    if args.cmd == "download":
        if not args.skip_roboflow:
            download_roboflow(args.only)
        if not args.skip_coco:
            download_coco(args.coco_person, args.coco_moto, args.seed)
    elif args.cmd == "inspect":
        cmd_inspect()
    elif args.cmd == "merge":
        cmd_merge(args.seed, args.keep_empty)
    elif args.cmd == "autolabel":
        cmd_autolabel(args.model, args.conf)


if __name__ == "__main__":
    main()
