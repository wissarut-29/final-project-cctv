"""ตรวจการนับ CLEAR MOT ใน scripts/eval_tracking.py ด้วยลำดับเฟรมเล็ก ๆ ที่คำนวณด้วยมือ"""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from eval_tracking import add_counts, clear_mot, drop_frames, read_ignore, read_mot, write_mot  # noqa: E402


def box(tid, x, y=0, w=10, h=20):
    return (tid, x, y, x + w, y + h)


def test_perfect():
    gt = {f: [box(1, f), box(2, 50 + f)] for f in range(1, 6)}
    pred = {f: [box(7, f), box(8, 50 + f)] for f in range(1, 6)}
    r = clear_mot(gt, pred)
    assert (r["GT"], r["FN"], r["FP"], r["IDSW"], r["MOTA"]) == (10, 0, 0, 0, 1.0)


def test_one_miss_one_false_positive():
    gt = {1: [box(1, 0)], 2: [box(1, 1)], 3: [box(1, 2)]}
    pred = {1: [box(5, 0)], 2: [], 3: [box(5, 2), box(6, 80)]}  # เฟรม 2 หาย, เฟรม 3 มีกรอบเกิน
    r = clear_mot(gt, pred)
    assert (r["GT"], r["FN"], r["FP"], r["IDSW"]) == (3, 1, 1, 0)
    assert r["MOTA"] == pytest.approx(1 - 2 / 3)


def test_low_iou_is_miss_and_false_positive():
    gt = {1: [box(1, 0)]}
    pred = {1: [box(5, 6)]}  # IoU = 4*20 / (2*200 - 80) = 0.25 < 0.5
    r = clear_mot(gt, pred)
    assert (r["FN"], r["FP"], r["TP"]) == (1, 1, 0)


def test_id_switch_counted_once():
    gt = {f: [box(1, 0)] for f in range(1, 5)}
    pred = {1: [box(5, 0)], 2: [box(5, 0)], 3: [box(9, 0)], 4: [box(9, 0)]}
    r = clear_mot(gt, pred)
    assert (r["FN"], r["FP"], r["IDSW"]) == (0, 0, 1)
    assert r["MOTA"] == pytest.approx(0.75)


def test_id_switch_after_gap():
    # หายไป 1 เฟรมแล้วกลับมาด้วยหมายเลขใหม่ ยังนับเป็นการเปลี่ยนหมายเลข
    gt = {1: [box(1, 0)], 2: [box(1, 0)], 3: [box(1, 0)]}
    pred = {1: [box(5, 0)], 3: [box(6, 0)]}
    r = clear_mot(gt, pred)
    assert (r["FN"], r["FP"], r["IDSW"]) == (1, 0, 1)


def test_swap_between_two_people():
    gt = {1: [box(1, 0), box(2, 40)], 2: [box(1, 0), box(2, 40)]}
    pred = {1: [box(5, 0), box(6, 40)], 2: [box(6, 0), box(5, 40)]}
    r = clear_mot(gt, pred)
    assert r["IDSW"] == 2 and r["FN"] == 0 and r["FP"] == 0


def test_keeps_previous_match_when_still_valid():
    # เฟรม 2 กรอบหมายเลขใหม่ทับดีกว่า แต่คู่เดิมยัง IoU >= 0.5 จึงคงคู่เดิม ไม่นับ IDSW
    gt = {1: [box(1, 0)], 2: [box(1, 0)]}
    pred = {1: [box(5, 0)], 2: [box(5, 2), box(9, 0)]}
    r = clear_mot(gt, pred)
    assert (r["IDSW"], r["FP"]) == (0, 1)


def test_hungarian_maximises_matches():
    # ถ้าจับคู่แบบโลภ (IoU สูงสุดก่อน) จะได้แค่ 1 คู่ แบบที่ถูกต้องได้ 2 คู่
    gt = {1: [(1, 0, 0, 10, 10), (2, 4, 0, 14, 10)]}
    pred = {1: [(5, 2, 0, 12, 10), (6, -3, 0, 7, 10)]}
    r = clear_mot(gt, pred)
    assert r["TP"] == 2


def test_assign_rectangular_regression():
    # กรณีจริงที่ lapjv(extend_cost=True) ตกคู่ (0, 0) ทั้งที่เป็นคู่เดียวที่ใช้ได้
    import numpy as np
    from eval_tracking import _BIG, _assign
    c = np.full((3, 4), _BIG)
    c[0, 0] = 0.4375
    assert _assign(c) == [(0, 0)]
    assert _assign(c.T.copy()) == [(0, 0)]


def test_mot_file_roundtrip_and_ignored_rows(tmp_path):
    p = tmp_path / "gt.txt"
    write_mot(p, [(1, 3, 10.0, 20.0, 30.0, 60.0, 1.0)], cvat=True)
    with open(p, "a") as f:
        f.write("2,4,0,0,5,5,0,1,1.0\n")  # not_ignored = 0 -> ข้าม
    assert read_mot(p) == {1: [(3, 10.0, 20.0, 30.0, 60.0)]}
    assert p.read_text().splitlines()[0] == "1,3,10.00,20.00,20.00,40.00,1,1,1.0"


def test_ignored_frames_dropped_from_gt_and_pred(tmp_path):
    gt = {f: [box(1, f)] for f in range(4, 7)}
    pred = {f: [box(9, f)] for f in range(1, 7)}  # เฟรม 1-3 เป็นภาพละลาย ไม่มีเฉลย แต่แบบจำลองมีกรอบ
    assert clear_mot(gt, pred)["FP"] == 3
    p = tmp_path / "ignore_frames.json"
    p.write_text('{"_note": "x", "clip_a": [[1, 3]]}', encoding="utf-8")
    rng = read_ignore(p)
    assert rng == {"clip_a": [(1, 3)]}
    r = clear_mot(drop_frames(gt, rng["clip_a"]), drop_frames(pred, rng["clip_a"]))
    assert (r["GT"], r["FN"], r["FP"], r["IDSW"], r["MOTA"]) == (3, 0, 0, 0, 1.0)
    assert read_ignore(tmp_path / "missing.json") == {}


def test_add_counts():
    rows = [{"GT": 10, "FN": 1, "FP": 1, "IDSW": 0, "TP": 9}, {"GT": 10, "FN": 2, "FP": 0, "IDSW": 1, "TP": 8}]
    s = add_counts(rows)
    assert s["GT"] == 20 and s["MOTA"] == pytest.approx(1 - 5 / 20)


def _random_seq(rng, n_frames=60, n_people=4):
    gt, pred, next_id = {}, {}, 1000  # หมายเลขใหม่ต้องไม่ชนกับหมายเลขเดิม 100-103
    hyp = {k: k + 100 for k in range(n_people)}
    for f in range(1, n_frames + 1):
        gt[f], pred[f] = [], []
        for k in range(n_people):
            if rng.random() < 0.1:
                continue
            x, y = 30 * k + f * 0.5, 10 + k
            gt[f].append((k, x, y, x + 20, y + 40))
            if rng.random() < 0.15:
                continue  # ตรวจไม่พบ
            if rng.random() < 0.05:
                next_id += 1
                hyp[k] = next_id  # เปลี่ยนหมายเลข
            j = rng.uniform(-8, 8)
            pred[f].append((hyp[k], x + j, y + j, x + 20 + j, y + 40 + j))
        if rng.random() < 0.2:
            pred[f].append((999, 300, 300, 320, 340))
    return gt, pred


def test_matches_py_motmetrics():
    mm = pytest.importorskip("motmetrics")
    import numpy as np
    if not hasattr(np, "asfarray"):  # motmetrics 1.4.0 ยังเรียก np.asfarray ที่ numpy 2 ตัดออก (เฉพาะในเทสต์นี้)
        np.asfarray = lambda a, dtype=float: np.asarray(a, dtype=dtype)
    rng = random.Random(0)
    for _ in range(200):
        gt, pred = _random_seq(rng)
        acc = mm.MOTAccumulator(auto_id=True)
        for f in sorted(gt):
            g, p = gt[f], pred[f]
            gb = [[b[1], b[2], b[3] - b[1], b[4] - b[2]] for b in g]
            pb = [[b[1], b[2], b[3] - b[1], b[4] - b[2]] for b in p]
            acc.update([b[0] for b in g], [b[0] for b in p], mm.distances.iou_matrix(gb, pb, max_iou=0.5))
        ref = mm.metrics.create().compute(acc, metrics=["num_objects", "num_misses", "num_false_positives",
                                                        "num_switches", "mota"], name="x")
        r = clear_mot(gt, pred)
        assert r["GT"] == ref["num_objects"]["x"]
        assert r["FN"] == ref["num_misses"]["x"]
        assert r["FP"] == ref["num_false_positives"]["x"]
        assert r["IDSW"] == ref["num_switches"]["x"]
        assert r["MOTA"] == pytest.approx(ref["mota"]["x"])
