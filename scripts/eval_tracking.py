"""
วัดผลการติดตามบุคคลด้วย ByteTrack (ตารางที่ 4.18): GT, FN, FP, IDSW และ MOTA บนวิดีโอทดสอบ 22 คลิป
(ชุดเดิม 8 คลิป + Holdout 14 คลิป ชุดเดียวกับการจำแนกพฤติกรรมใน src/pipeline.py)

ขั้นตอน
    1) python scripts/eval_tracking.py prepare
       แตกทุกคลิปเป็นภาพ data/mot/<clip>/images/000001.jpg ... ด้วย OpenCV (ลำดับเฟรมเดียวกับ pipeline)
       แล้วสร้างกรอบตั้งต้นด้วยแบบจำลองที่ "ไม่ใช่" ตัวที่ถูกวัด (YOLO11x ชุด COCO + BoT-SORT)
       ได้ data/mot/<clip>/<clip>_images.zip (อัปโหลดสร้างงานใน CVAT)
       และ data/mot/<clip>/<clip>_pregt_mot.zip (นำเข้าใน CVAT รูปแบบ MOT 1.1)
    2) คนแก้กรอบและหมายเลขใน CVAT แล้ว export รูปแบบ MOT 1.1 นำ gt/gt.txt มาไว้ที่
       results/tracking/gt/<clip>.txt   (ดู docs/tracking_gt_cvat.md)
       เฟรมที่เป็นเอฟเฟกต์ตัดต่อ (ภาพละลาย/เฟดเปลี่ยนช็อต) ไม่ใส่เฉลย และระบุช่วงเฟรมใน
       results/tracking/ignore_frames.json  ขั้น eval จะตัดเฟรมเหล่านั้นออกทั้งจากเฉลยและผลของแบบจำลอง
    3) python scripts/eval_tracking.py track     รัน YOLO26l + ByteTrack (ค่าเดียวกับ pipeline) -> results/YOLO26l/tracking/pred/
    4) python scripts/eval_tracking.py eval      เทียบกับเฉลย -> results/YOLO26l/tracking/summary.json, per_clip.csv

การนับตาม CLEAR MOT (Bernardin & Stiefelhagen 2008) จับคู่ด้วย IoU >= 0.5 แบบเดียวกับ py-motmetrics
"""
import argparse
import csv
import json
import sys
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

MOT_DIR = ROOT / "data" / "mot"
GT_DIR = ROOT / "results" / "tracking" / "gt"
IGNORE_FILE = ROOT / "results" / "tracking" / "ignore_frames.json"
IOU_TH = 0.5
_BIG = 1e6


# ---------------------------------------------------------------------------
# รายการคลิป (อ่านจาก pipeline โดยตรง ไม่คัดลอก)
# ---------------------------------------------------------------------------
def clip_sets():
    from pipeline import HMDB, HOLDOUT_VIDEOS, TEST_VIDEOS
    return {"original": [HMDB / r for r, _ in TEST_VIDEOS], "holdout": [HMDB / r for r, _ in HOLDOUT_VIDEOS]}


def read_frames(path):
    import cv2
    cap = cv2.VideoCapture(str(path))
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        yield frame
    cap.release()


# ---------------------------------------------------------------------------
# ไฟล์ MOT: frame,id,x,y,w,h,not_ignored,class_id,visibility  (frame เริ่มที่ 1)
# ---------------------------------------------------------------------------
def write_mot(path, rows, cvat=False):
    """rows: [(frame, id, x1, y1, x2, y2, score)]"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        for fr, tid, x1, y1, x2, y2, s in rows:
            tail = "1,1,1.0" if cvat else f"{s:.3f},-1,-1"   # CVAT: class_id 1 = บรรทัดแรกของ labels.txt (person)
            f.write(f"{fr},{tid},{x1:.2f},{y1:.2f},{x2 - x1:.2f},{y2 - y1:.2f},{tail}\n")


def read_mot(path):
    """คืน {frame: [(id, x1, y1, x2, y2)]} ข้ามแถวที่ not_ignored = 0"""
    out = {}
    for line in Path(path).read_text().splitlines():
        p = line.strip().split(",")
        if len(p) < 6:
            continue
        if len(p) >= 7 and p[6].strip() in ("0", "0.0"):
            continue
        fr, tid = int(float(p[0])), int(float(p[1]))
        x, y, w, h = map(float, p[2:6])
        out.setdefault(fr, []).append((tid, x, y, x + w, y + h))
    return out


def read_ignore(path=IGNORE_FILE):
    """{clip: [[first, last], ...]} เลขเฟรมเริ่มที่ 1 รวมปลายทั้งสองข้าง คีย์ที่ขึ้นต้นด้วย _ เป็นหมายเหตุ"""
    if not Path(path).exists():
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {k: [tuple(r) for r in v] for k, v in data.items() if not k.startswith("_")}


def drop_frames(frames, ranges):
    """ตัดเฟรมที่อยู่ในช่วง ranges ออกจาก {frame: [...]}"""
    return {f: v for f, v in frames.items() if not any(a <= f <= b for a, b in ranges)}


# ---------------------------------------------------------------------------
# CLEAR MOT
# ---------------------------------------------------------------------------
def iou_matrix(a, b):
    a, b = np.asarray(a, float).reshape(-1, 4), np.asarray(b, float).reshape(-1, 4)
    ix1 = np.maximum(a[:, None, 0], b[None, :, 0])
    iy1 = np.maximum(a[:, None, 1], b[None, :, 1])
    ix2 = np.minimum(a[:, None, 2], b[None, :, 2])
    iy2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    aa = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    ab = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = aa[:, None] + ab[None, :] - inter
    return np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)


def _assign(cost):
    """จับคู่ต้นทุนรวมต่ำสุด ได้จำนวนคู่ที่ใช้ได้มากที่สุดก่อน (คู่ที่ใช้ไม่ได้มีต้นทุน _BIG)"""
    import lap
    n, m = cost.shape
    if n == 0 or m == 0:
        return []
    # เติมให้เป็นเมทริกซ์จัตุรัสเอง: lapjv(extend_cost=True) กับเมทริกซ์ไม่จัตุรัสที่มีต้นทุน _BIG
    # ให้ผลไม่ต่ำสุด (ตกคู่ที่ใช้ได้) ดู test_assign_rectangular_regression
    k = max(n, m)
    sq = np.full((k, k), _BIG)
    sq[:n, :m] = cost
    _, x, _ = lap.lapjv(sq)
    return [(i, int(x[i])) for i in range(n) if x[i] < m and cost[i, x[i]] < _BIG]


def clear_mot(gt, pred, iou_th=IOU_TH):
    """gt, pred: {frame: [(id, x1, y1, x2, y2)]} -> dict GT, FN, FP, IDSW, TP, MOTA
    แต่ละเฟรม: (1) คงคู่เดิมไว้ถ้ายัง IoU >= เกณฑ์ (2) จับคู่ที่เหลือด้วย Hungarian บน 1 - IoU
    (3) IDSW เมื่อวัตถุจริงได้หมายเลขแทร็กต่างจากครั้งล่าสุดที่จับคู่ได้ (แม้มีช่วงหายไปคั่น)"""
    last = {}   # gt id -> pred id ที่จับคู่ล่าสุด
    n_gt = fn = fp = idsw = tp = 0
    for fr in sorted(set(gt) | set(pred)):
        g, p = gt.get(fr, []), pred.get(fr, [])
        n_gt += len(g)
        if not g or not p:
            fn += len(g)
            fp += len(p)
            continue
        iou = iou_matrix([b[1:] for b in g], [b[1:] for b in p])
        cost = np.where(iou >= iou_th, 1.0 - iou, _BIG)
        gi_free, pj_free, pairs = set(range(len(g))), set(range(len(p))), []
        pid_idx = {b[0]: j for j, b in enumerate(p)}
        for i, b in enumerate(g):
            j = pid_idx.get(last.get(b[0]))
            if j is not None and j in pj_free and cost[i, j] < _BIG:
                pairs.append((i, j))
                gi_free.discard(i)
                pj_free.discard(j)
        gi, pj = sorted(gi_free), sorted(pj_free)
        if gi and pj:
            for a, c in _assign(cost[np.ix_(gi, pj)]):
                i, j = gi[a], pj[c]
                gid, hid = g[i][0], p[j][0]
                if gid in last and last[gid] != hid:
                    idsw += 1
                pairs.append((i, j))
        for i, j in pairs:
            last[g[i][0]] = p[j][0]
        tp += len(pairs)
        fn += len(g) - len(pairs)
        fp += len(p) - len(pairs)
    mota = 1.0 - (fn + fp + idsw) / n_gt if n_gt else float("nan")
    return {"GT": n_gt, "FN": fn, "FP": fp, "IDSW": idsw, "TP": tp, "MOTA": mota}


def add_counts(rows):
    s = {k: sum(r[k] for r in rows) for k in ("GT", "FN", "FP", "IDSW", "TP")}
    s["MOTA"] = 1.0 - (s["FN"] + s["FP"] + s["IDSW"]) / s["GT"] if s["GT"] else float("nan")
    return s


# ---------------------------------------------------------------------------
# คำสั่ง
# ---------------------------------------------------------------------------
def run_tracker(model, path, tracker, conf, classes=None):
    model.predictor = None  # รีเซ็ต tracker ต่อคลิป เหมือน Pipeline.run_video
    rows = []
    for k, frame in enumerate(read_frames(path), start=1):
        r = model.track(frame, persist=True, tracker=tracker, conf=conf, classes=classes, verbose=False)[0]
        if r.boxes is None or r.boxes.id is None:
            continue
        for b, c, s, tid in zip(r.boxes.xyxy.tolist(), r.boxes.cls.int().tolist(), r.boxes.conf.tolist(),
                                r.boxes.id.int().tolist()):
            if c == 0:  # person ทั้ง COCO และแบบจำลองของเรา
                rows.append((k, tid, *b, s))
    return rows


def cmd_prepare(a):
    import cv2
    from ultralytics import YOLO
    model = YOLO(a.pregt_weights)
    for set_name, paths in clip_sets().items():
        for path in paths:
            d = MOT_DIR / path.stem
            img_dir = d / "images"
            img_dir.mkdir(parents=True, exist_ok=True)
            n = 0
            for n, frame in enumerate(read_frames(path), start=1):
                cv2.imwrite(str(img_dir / f"{n:06d}.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
            with zipfile.ZipFile(d / f"{path.stem}_images.zip", "w", zipfile.ZIP_STORED) as z:
                for p in sorted(img_dir.glob("*.jpg")):
                    z.write(p, p.name)
            rows = run_tracker(model, path, a.pregt_tracker, a.pregt_conf, classes=[0])
            write_mot(d / "gt" / "gt.txt", rows, cvat=True)
            (d / "gt" / "labels.txt").write_text("person\n")
            with zipfile.ZipFile(d / f"{path.stem}_pregt_mot.zip", "w", zipfile.ZIP_DEFLATED) as z:
                z.write(d / "gt" / "gt.txt", "gt/gt.txt")
                z.write(d / "gt" / "labels.txt", "gt/labels.txt")
            ids = len({r[1] for r in rows})
            print(f"{set_name:8s} {path.stem:12s} frames={n:4d} pregt_boxes={len(rows):5d} ids={ids}", flush=True)


def cmd_track(a):
    from pipeline import Pipeline  # noqa: F401  (ยืนยันว่าใช้ไฟล์เดียวกับการทดลอง)
    import inspect
    from ultralytics import YOLO
    conf = inspect.signature(Pipeline.__init__).parameters["conf"].default if a.conf is None else a.conf
    model = YOLO(a.weights)
    out = ROOT / "results" / a.name / "tracking" / "pred"
    for paths in clip_sets().values():
        for path in paths:
            rows = run_tracker(model, path, "bytetrack.yaml", conf)
            write_mot(out / f"{path.stem}.txt", rows)
            print(f"{path.stem:12s} boxes={len(rows):5d} ids={len({r[1] for r in rows})}", flush=True)
    (out.parent / "track_config.json").write_text(json.dumps(
        {"weights": Path(a.weights).resolve().relative_to(ROOT).as_posix() if Path(a.weights).resolve().is_relative_to(ROOT)
         else Path(a.weights).name, "tracker": "bytetrack.yaml (ค่าเริ่มต้น Ultralytics)", "conf": conf,
         "class": "person"}, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_eval(a):
    pred_dir = ROOT / "results" / a.name / "tracking" / "pred"
    per, by_set, missing = [], {}, []
    ignore = read_ignore()
    for set_name, paths in clip_sets().items():
        for path in paths:
            g, p = GT_DIR / f"{path.stem}.txt", pred_dir / f"{path.stem}.txt"
            if not g.exists() or not p.exists():
                missing.append(path.stem)
                continue
            rng = ignore.get(path.stem, [])
            r = clear_mot(drop_frames(read_mot(g), rng), drop_frames(read_mot(p), rng))
            per.append({"set": set_name, "clip": path.stem, **r})
            by_set.setdefault(set_name, []).append(r)
    if missing:
        print("ยังไม่มีเฉลยหรือผลติดตาม:", ", ".join(missing))
        if not a.partial:
            sys.exit(1)
    if not per:
        print("ยังไม่มีเฉลยสักคลิปใน", GT_DIR)
        sys.exit(1)
    table = [{"set": s, "clips": len(v), **add_counts(v)} for s, v in by_set.items()]
    table.append({"set": "total", "clips": len(per), **add_counts(per)})
    out = pred_dir.parent
    with open(out / "per_clip.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(per[0].keys()))
        w.writeheader()
        w.writerows(per)
    (out / "summary.json").write_text(json.dumps(
        {"iou_threshold": IOU_TH, "ignored_frames": ignore, "table_4_18": table, "missing": missing}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    for t in table:
        print(f"{t['set']:8s} clips={t['clips']:2d} GT={t['GT']:5d} FN={t['FN']:4d} FP={t['FP']:4d} "
              f"IDSW={t['IDSW']:3d} MOTA={t['MOTA']:.3f}")


def cmd_check(a):
    """ตรวจไฟล์ที่ CVAT export (ยังไม่แก้อะไร) ว่าตรงกับกรอบตั้งต้นทุกกรอบ: เลขเฟรม, คอลัมน์ และป้ายถูกต้อง"""
    import tempfile
    with zipfile.ZipFile(MOT_DIR / a.clip / f"{a.clip}_pregt_mot.zip") as z, tempfile.TemporaryDirectory() as td:
        ref = read_mot(z.extract("gt/gt.txt", td))
    r = clear_mot(read_mot(a.exported), ref)
    n_ref = sum(len(v) for v in ref.values())
    ok = r["GT"] == n_ref and r["FN"] == r["FP"] == r["IDSW"] == 0
    print(f"exported={r['GT']} pregt={n_ref} FN={r['FN']} FP={r['FP']} IDSW={r['IDSW']} ->",
          "ผ่าน ใช้ CVAT ทำเฉลยได้" if ok else "ไม่ผ่าน: เลขเฟรมหรือรูปแบบไฟล์ไม่ตรง ห้ามเริ่มทำเฉลย")
    sys.exit(0 if ok else 1)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="แตกเฟรม + สร้างกรอบตั้งต้นสำหรับ CVAT")
    p.add_argument("--pregt-weights", default=str(ROOT / "weights" / "yolo11x.pt"))
    p.add_argument("--pregt-tracker", default="botsort.yaml")
    p.add_argument("--pregt-conf", type=float, default=0.25)
    t = sub.add_parser("track", help="รันแบบจำลองที่ถูกวัด")
    t.add_argument("--weights", default=str(ROOT / "runs" / "compare" / "YOLO26l" / "weights" / "best.pt"))
    t.add_argument("--name", default="YOLO26l")
    t.add_argument("--conf", type=float, default=None, help="ค่าเริ่มต้น = conf ของ Pipeline")
    e = sub.add_parser("eval", help="คำนวณ MOTA")
    e.add_argument("--name", default="YOLO26l")
    e.add_argument("--partial", action="store_true", help="คำนวณเฉพาะคลิปที่มีเฉลยแล้ว")
    c = sub.add_parser("check", help="ตรวจไฟล์ export จาก CVAT ก่อนเริ่มทำเฉลย")
    c.add_argument("--clip", default="climb_074")
    c.add_argument("exported", help="gt/gt.txt ที่ export จาก CVAT โดยยังไม่แก้")
    a = ap.parse_args()
    {"prepare": cmd_prepare, "track": cmd_track, "eval": cmd_eval, "check": cmd_check}[a.cmd](a)


if __name__ == "__main__":
    main()
