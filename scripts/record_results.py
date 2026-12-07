"""
รวมผลทุกรุ่นที่รันเสร็จแล้วลงไฟล์ "Model Comparisons.xlsx" (ที่โฟลเดอร์โปรเจกต์)
รูปแบบคอลัมน์ตามไฟล์ตัวอย่าง + คอลัมน์เพิ่ม (test set, FPS, ผลจำแนกพฤติกรรม)

    python scripts/record_results.py
"""
import csv
import json
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs" / "compare"
RES = ROOT / "results"
OUT = ROOT / "Model Comparisons.xlsx"
ORDER = ["YOLOv8l", "YOLOv9c", "YOLOv10l", "YOLO11l", "YOLO12l", "YOLO26l"]
LEVEL_TH = {"normal": "ปกติ", "suspicious": "น่าสงสัย", "intruder": "ผู้บุกรุก"}
BEH_TH = {"delivery": "ส่งพัสดุ/อาหาร", "passing": "เดินผ่าน", "loitering": "เดินวนเวียน",
          "fence_climbing": "ปีนรั้ว/ข้ามแนวรั้ว", "face_covered": "สวมหมวกนิรภัย/ปิดหน้า",
          "unclear": "ไม่ชัดเจน", "no_person": "ไม่พบบุคคล"}
LEVEL_FILL = {"normal": "C6EFCE", "suspicious": "FFEB9C", "intruder": "FFC7CE"}
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")


def header(ws, cols, widths=None):
    ws.append(cols)
    for i, c in enumerate(ws[1], 1):
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD_FILL
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(i, 16)
    ws.row_dimensions[1].height = 45
    ws.freeze_panes = "B2"


def r4(x):
    return round(float(x), 4) if x is not None else None


def dataset_info():
    p = ROOT / "data" / "dataset" / "stats.csv"
    rows = list(csv.reader(p.open(encoding="utf-8-sig"))) if p.exists() else []
    n = {r[0]: int(r[1]) for r in rows[1:4]} if rows else {}
    return rows, n


def _load(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _wrong_list(ss, k=None):
    w = [r for r in ss["rows"] if not r["correct"]]
    return ", ".join(f"{Path(r['source']).stem}→{BEH_TH.get(r['pred_behavior'], r['pred_behavior'])}"
                     for r in (w[:k] if k else w)) or "-"


def _detail_row(name, tag, r):
    vid = r["type"] == "video"
    return [name, tag, "วิดีโอ" if vid else "ภาพ", r["source"], r["resolution"], r["frames"],
            r.get("source_fps", "-"), r.get("duration_s", "-"),
            r["yolo_track_fps"] if vid else r["yolo_fps"], r["end_to_end_fps"],
            r["processing_seconds"] if vid else r["end_to_end_s"], r["vlm_calls"],
            r["vlm_mean_latency_s"] if vid else (round(r["vlm_latency_s"] / r["vlm_calls"], 2) if r["vlm_calls"] else 0),
            BEH_TH[r["gt_behavior"]], BEH_TH.get(r["pred_behavior"], r["pred_behavior"]), r["decided_by"],
            LEVEL_TH[r["gt_level"]], LEVEL_TH[r["pred_level"]], "✔" if r["correct"] else "✘",
            r["vlm_reason"], r["output_video"] if vid else r["output_image"]]


DETAIL_COLS = ["Model", "ชุดทดสอบ", "ชนิด", "ไฟล์ทดสอบ", "ความละเอียด", "จำนวนเฟรม", "FPS ต้นฉบับ", "ความยาว (s)",
               "FPS YOLO(+ByteTrack)", "FPS YOLO+Qwen3-VL", "เวลาประมวลผล (s)", "เรียก Qwen (ครั้ง)",
               "Qwen เวลา/ครั้ง (s)", "พฤติกรรมจริง", "พฤติกรรมที่ทำนาย", "ตัดสินโดย", "ระดับจริง",
               "ระดับที่ทำนาย", "ถูก/ผิด", "เหตุผลจาก Qwen3-VL", "ไฟล์ผลลัพธ์"]


def add_4b_sheets(wb, done):
    """ตารางผล YOLO + qwen3-vl:4b-instruct (results/qwen3-vl-4b/<รุ่น>) และตารางเทียบ 8B กับ 4B"""
    ws = wb.create_sheet("YOLO+Qwen3-VL 4B")
    header(ws, ["Model", "VLM", "YOLO Test mAP@50", "YOLO Test mAP@50-95", "วิดีโอ: FPS YOLO+ByteTrack",
                "วิดีโอ: FPS YOLO+Qwen3-VL 4B", "ภาพ: FPS YOLO", "ภาพ: FPS YOLO+Qwen3-VL 4B (วินาที/ภาพ)",
                "Qwen3-VL 4B เวลาต่อครั้ง (s)", "พฤติกรรม Accuracy", "พฤติกรรม Precision", "พฤติกรรม Recall",
                "พฤติกรรม F1", "ระดับเหตุการณ์ Accuracy", "Holdout Accuracy", "Holdout Precision", "Holdout F1",
                "Note", "คอลัมน์ 1", "Mapped Folder"], {1: 14, 2: 22, 18: 60, 19: 20, 20: 30})
    wsc = wb.create_sheet("Compare 8B vs 4B")
    header(wsc, ["Model",
                 "ชุดเดิม Accuracy 8B", "ชุดเดิม Accuracy 4B", "ชุดเดิม F1 8B", "ชุดเดิม F1 4B",
                 "ชุดเดิม ระดับเหตุการณ์ Acc 8B", "ชุดเดิม ระดับเหตุการณ์ Acc 4B",
                 "Holdout Accuracy 8B", "Holdout Accuracy 4B", "Holdout Accuracy ผลต่าง (4B−8B)",
                 "Holdout Precision 8B", "Holdout Precision 4B", "Holdout F1 8B", "Holdout F1 4B",
                 "Holdout ระดับเหตุการณ์ Acc 8B", "Holdout ระดับเหตุการณ์ Acc 4B",
                 "Holdout: Qwen เวลา/ครั้ง 8B (s)", "Holdout: Qwen เวลา/ครั้ง 4B (s)", "Qwen เร็วขึ้น (%)",
                 "Holdout: วิดีโอ FPS รวม 8B", "Holdout: วิดีโอ FPS รวม 4B",
                 "Holdout: ภาพนิ่ง วินาที/ภาพ 8B", "Holdout: ภาพนิ่ง วินาที/ภาพ 4B"], {1: 14})
    wsd = wb.create_sheet("Per Video-Image 4B")
    header(wsd, DETAIL_COLS, {4: 30, 20: 60, 21: 45})
    behavior_rows = []
    for name in done:
        d = RES / "qwen3-vl-4b" / name
        s, hs = _load(d / "summary.json"), _load(d / "holdout" / "summary.json")
        if not s and not hs:
            continue
        t = _load(RUNS / name / "results.json")
        b, hb = (s or {}).get("behavior_all"), (hs or {}).get("behavior_all")
        note = label = ""
        if s:
            rows = s["rows"]
            note = (f"จำแนกถูก {sum(r['correct'] for r in rows)}/{len(rows)} "
                    f"(วิดีโอ {sum(r['correct'] for r in rows if r['type'] == 'video')}/"
                    f"{sum(r['type'] == 'video' for r in rows)}, ภาพ "
                    f"{sum(r['correct'] for r in rows if r['type'] == 'image')}/"
                    f"{sum(r['type'] == 'image' for r in rows)}); ผิด: " + _wrong_list(s, 6))
            label = "ผ่านเกณฑ์ ≥80%" if b["accuracy"] >= 0.8 and b["macro_precision"] >= 0.8 else "ต่ำกว่าเกณฑ์ 80%"
        if hs:
            note += ("; " if note else "") + "holdout ผิด: " + _wrong_list(hs, 6)
        ws.append([name, "qwen3-vl:4b-instruct", r4(t["test_map50"]), r4(t["test_map50_95"]),
                   s and s["video_yolo_fps_mean"], s and s["video_e2e_fps_mean"], s and s["image_yolo_fps_mean"],
                   s and f"{s['image_e2e_fps_mean']} ({1 / s['image_e2e_fps_mean']:.2f} s)",
                   s and s["vlm_latency_mean_s"],
                   b and r4(b["accuracy"]), b and r4(b["macro_precision"]), b and r4(b["macro_recall"]),
                   b and r4(b["macro_f1"]), b and r4(b["level_accuracy"]),
                   hb and r4(hb["accuracy"]), hb and r4(hb["macro_precision"]), hb and r4(hb["macro_f1"]),
                   note, label, f"runs/compare/{name} | results/qwen3-vl-4b/{name}"])
        s8, h8 = _load(RES / name / "summary.json"), _load(RES / name / "holdout" / "summary.json")

        def g(ss, scope, k):
            return r4(ss[scope][k]) if ss else None

        def v(ss, k):
            return ss[k] if ss else None

        def diff(a, b):
            return round(a - b, 4) if a is not None and b is not None else None

        def spi(ss):  # วินาทีต่อภาพนิ่ง
            return round(1 / ss["image_e2e_fps_mean"], 2) if ss else None

        l8, l4 = v(h8, "vlm_latency_mean_s"), v(hs, "vlm_latency_mean_s")
        wsc.append([name,
                    g(s8, "behavior_all", "accuracy"), g(s, "behavior_all", "accuracy"),
                    g(s8, "behavior_all", "macro_f1"), g(s, "behavior_all", "macro_f1"),
                    g(s8, "behavior_all", "level_accuracy"), g(s, "behavior_all", "level_accuracy"),
                    g(h8, "behavior_all", "accuracy"), g(hs, "behavior_all", "accuracy"),
                    diff(hs and hs["behavior_all"]["accuracy"], h8 and h8["behavior_all"]["accuracy"]),
                    g(h8, "behavior_all", "macro_precision"), g(hs, "behavior_all", "macro_precision"),
                    g(h8, "behavior_all", "macro_f1"), g(hs, "behavior_all", "macro_f1"),
                    g(h8, "behavior_all", "level_accuracy"), g(hs, "behavior_all", "level_accuracy"),
                    l8, l4, round((1 - l4 / l8) * 100, 1) if l8 and l4 else None,
                    v(h8, "video_e2e_fps_mean"), v(hs, "video_e2e_fps_mean"), spi(h8), spi(hs)])
        for tag, ss in (("original", s), ("holdout", hs)):
            if not ss:
                continue
            for scope in ("behavior_all", "behavior_video", "behavior_image"):
                m = ss[scope]
                behavior_rows.append([name, f"{tag}/" + scope.replace("behavior_", ""), m["n"], r4(m["accuracy"]),
                                      r4(m["macro_precision"]), r4(m["macro_recall"]), r4(m["macro_f1"]),
                                      r4(m["level_accuracy"])])
            for r in ss["rows"]:
                wsd.append(_detail_row(name, tag, r))
                wsd.cell(row=wsd.max_row, column=18).fill = PatternFill("solid", fgColor=LEVEL_FILL[r["pred_level"]])
    for w_ in (ws, wsc):
        for row in w_.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    # เฉลี่ยทุกรุ่น + ระบายสีผลต่าง
    nrow = wsc.max_row
    if nrow >= 2:
        wsc.append(["เฉลี่ย"] + [f"=ROUND(AVERAGE({get_column_letter(c)}2:{get_column_letter(c)}{nrow}),4)"
                                 for c in range(2, wsc.max_column + 1)])
        for c in wsc[wsc.max_row]:
            c.font = Font(bold=True)
        for r in range(2, nrow + 1):
            c = wsc.cell(row=r, column=10)
            if c.value is not None:
                c.fill = PatternFill("solid", fgColor="C6EFCE" if c.value > 0 else "FFC7CE" if c.value < 0 else "FFFFFF")
    wsc.append([])
    for t_ in ["8B = qwen3-vl:8b-instruct, 4B = qwen3-vl:4b-instruct (Ollama, RTX 4070) ใช้น้ำหนัก YOLO ชุดเดียวกัน (50 epochs)",
               "ชุดเดิม 23 รายการ (วิดีโอ 8 ภาพ 15), Holdout 42 รายการ (วิดีโอ 14 ภาพ 28); Precision/F1 = Macro",
               "ผลต่าง: เขียว = 4B ดีกว่า, แดง = 4B ต่ำกว่า; ตรงกับตารางที่ 4.13-4.14 ในบทที่ 4"]:
        wsc.append(["", t_])
    ws.append([])
    ws.append(["", "ใช้น้ำหนัก YOLO ชุดเดียวกับชุด 8B (เทรน 50 epochs, runs/compare/<รุ่น>/weights/best.pt) "
                   "ต่างกันเฉพาะ VLM: qwen3-vl:4b-instruct ผ่าน Ollama บน RTX 4070 ใช้กฎ/prompt/ชุดทดสอบเดียวกัน"])
    ws.append([])
    ws.append(["พฤติกรรมแยกชุด (4B)"])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    ws.append(["Model", "ชุดทดสอบ", "จำนวน", "Accuracy", "Macro Precision", "Macro Recall", "Macro F1",
               "ระดับเหตุการณ์ Accuracy"])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for r in behavior_rows:
        ws.append(r)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    stat_rows, n = dataset_info()
    total = sum(n.values())
    ds_text = f"{total} images (train {n.get('train')} / val {n.get('val')} / test {n.get('test')})" if n else ""

    wb = Workbook()
    ws = wb.active
    ws.title = "Model Comparisons"
    cols = ["New Model Name", "Dataset Count", "imgsz (Train ➔ Export)", "Key Hyperparameters",
            "Data Augmentations", "Max Precision", "Max Recall", "Max mAP@50", "Max mAP@50-95",
            "Min Box Loss", "Test Precision", "Test Recall", "Test mAP@50", "Test mAP@50-95",
            "YOLO FPS (ภาพ test, ms/ภาพ)", "วิดีโอ: FPS YOLO+ByteTrack", "วิดีโอ: FPS YOLO+Qwen3-VL",
            "ภาพ: FPS YOLO", "ภาพ: FPS YOLO+Qwen3-VL (วินาที/ภาพ)", "Qwen3-VL เวลาต่อครั้ง (s)",
            "พฤติกรรม Accuracy", "พฤติกรรม Precision", "พฤติกรรม Recall", "พฤติกรรม F1",
            "ระดับเหตุการณ์ Accuracy", "Holdout Accuracy (ชุดใหม่)", "Holdout Precision (ชุดใหม่)",
            "Holdout F1 (ชุดใหม่)", "Test Video", "Note", "คอลัมน์ 1", "Mapped Folder",
            "Time Spent Training"]
    header(ws, cols, {1: 22, 2: 26, 4: 40, 5: 40, 29: 34, 30: 45, 31: 22, 32: 30})
    behavior_rows, detail_rows, done = [], [], []
    for name in ORDER:
        rj = RUNS / name / "results.json"
        if not rj.exists():
            continue
        t = json.loads(rj.read_text(encoding="utf-8"))
        sj = RES / name / "summary.json"
        s = json.loads(sj.read_text(encoding="utf-8")) if sj.exists() else None
        hj = RES / name / "holdout" / "summary.json"
        hs = json.loads(hj.read_text(encoding="utf-8")) if hj.exists() else None
        hb = hs["behavior_all"] if hs else None
        done.append(name)
        hyp, aug = t["hyp"], t["aug"]
        hyp_s = (f"epochs={hyp['epochs']}, batch={hyp['batch']}, device=0 (RTX 4070), optimizer='{hyp['optimizer']}', "
                 f"lr0={hyp['lr0']}, cos_lr={hyp['cos_lr']}, amp={hyp['amp']}, seed={hyp['seed']}")
        aug_s = ", ".join(f"{k}={v}" for k, v in aug.items())
        note = label = vids = ""
        b = s["behavior_all"] if s else None
        if s:
            wrong = [r for r in s["rows"] if not r["correct"]]
            vids = ", ".join(Path(r["output_video"]).name for r in s["rows"] if r["type"] == "video")
            note = (f"จำแนกถูก {sum(r['correct'] for r in s['rows'])}/{len(s['rows'])} "
                    f"(วิดีโอ {sum(r['correct'] for r in s['rows'] if r['type'] == 'video')}/"
                    f"{sum(r['type'] == 'video' for r in s['rows'])}, ภาพ "
                    f"{sum(r['correct'] for r in s['rows'] if r['type'] == 'image')}/"
                    f"{sum(r['type'] == 'image' for r in s['rows'])})")
            if wrong:
                note += "; ผิด: " + ", ".join(
                    f"{Path(r['source']).stem}→{BEH_TH.get(r['pred_behavior'], r['pred_behavior'])}" for r in wrong[:6])
            label = "ผ่านเกณฑ์ ≥80%" if b["accuracy"] >= 0.8 and b["macro_precision"] >= 0.8 else "ต่ำกว่าเกณฑ์ 80%"
        ws.append([
            f"{name}-640px-{total}DS-50ep", ds_text, "640 ➔ 640", hyp_s, aug_s,
            r4(t["max_precision"]), r4(t["max_recall"]), r4(t["max_map50"]), r4(t["max_map50_95"]),
            r4(t["min_box_loss"]), r4(t["test_precision"]), r4(t["test_recall"]), r4(t["test_map50"]),
            r4(t["test_map50_95"]), f"{t['test_fps']} ({t['test_ms_per_image']} ms)",
            s and s["video_yolo_fps_mean"], s and s["video_e2e_fps_mean"], s and s["image_yolo_fps_mean"],
            s and f"{s['image_e2e_fps_mean']} ({1 / s['image_e2e_fps_mean']:.2f} s)",
            s and s["vlm_latency_mean_s"],
            b and r4(b["accuracy"]), b and r4(b["macro_precision"]), b and r4(b["macro_recall"]),
            b and r4(b["macro_f1"]), b and r4(b["level_accuracy"]),
            hb and r4(hb["accuracy"]), hb and r4(hb["macro_precision"]), hb and r4(hb["macro_f1"]), vids, note, label,
            f"runs/compare/{name} | results/{name}", round(t["train_seconds"] / 60, 2),
        ])
        for tag, ss in (("original", s), ("holdout", hs)):
            if not ss:
                continue
            for scope in ("behavior_all", "behavior_video", "behavior_image"):
                m = ss[scope]
                behavior_rows.append([name, f"{tag}/" + scope.replace("behavior_", ""), m["n"], r4(m["accuracy"]),
                                      r4(m["macro_precision"]), r4(m["macro_recall"]), r4(m["macro_f1"]),
                                      r4(m["level_accuracy"])] +
                                     [f"P={v['precision']:.2f} R={v['recall']:.2f} F1={v['f1']:.2f} (n={v['support']})"
                                      for k, v in sorted(m["per_class"].items())] )
            for r in ss["rows"]:
                detail_rows.append((name, tag, r))
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.cell(row=ws.max_row + 2, column=1, value="หมายเหตุ").font = Font(bold=True)
    notes = [
        "Max Precision/Recall/mAP และ Min Box Loss = ค่าสูงสุด/ต่ำสุดตลอด 50 epochs บน validation set (results.csv)",
        "Test Precision/Recall/mAP = ประเมิน best.pt บน test set 15% ที่ไม่ได้ใช้เทรน",
        "Time Spent Training หน่วยเป็นนาที; FPS วัดบน RTX 4070 12GB (Qwen3-VL 8B รันผ่าน Ollama บน GPU เดียวกัน)",
        "YOLOv9: Ultralytics ไม่มีไซซ์ l จึงใช้ yolov9c (ขนาด/ความซับซ้อนใกล้เคียง L)",
        "label ของ helmet / masked_face / parcel_foodbag สร้างอัตโนมัติด้วย qwen3-vl:8b-instruct + person/motorcycle ด้วย yolo11x (ยังไม่ได้ตรวจด้วยคน)",
        "กรอบ: เขียว = ปกติ, เหลือง = น่าสงสัย, แดง = ผู้บุกรุก",
    ]
    for t_ in notes:
        ws.append(["", t_])

    # ---- Behavior
    wsb = wb.create_sheet("Behavior (YOLO+Qwen3-VL)")
    classes = ["delivery", "face_covered", "fence_climbing", "passing"]
    header(wsb, ["Model", "ชุดทดสอบ", "จำนวน", "Accuracy", "Macro Precision", "Macro Recall", "Macro F1",
                 "ระดับเหตุการณ์ Accuracy"] + [f"{c} ({BEH_TH[c]})" for c in classes],
           {9: 30, 10: 30, 11: 30, 12: 30})
    for r in behavior_rows:
        wsb.append(r)

    # ---- รายละเอียดต่อวิดีโอ/ภาพ
    wsd = wb.create_sheet("Per Video-Image")
    header(wsd, ["Model", "ชุดทดสอบ", "ชนิด", "ไฟล์ทดสอบ", "ความละเอียด", "จำนวนเฟรม", "FPS ต้นฉบับ", "ความยาว (s)",
                 "FPS YOLO(+ByteTrack)", "FPS YOLO+Qwen3-VL", "เวลาประมวลผล (s)", "เรียก Qwen (ครั้ง)",
                 "Qwen เวลา/ครั้ง (s)", "พฤติกรรมจริง", "พฤติกรรมที่ทำนาย", "ตัดสินโดย", "ระดับจริง",
                 "ระดับที่ทำนาย", "ถูก/ผิด", "เหตุผลจาก Qwen3-VL", "ไฟล์ผลลัพธ์"],
           {4: 30, 20: 60, 21: 45})
    for name, tag, r in detail_rows:
        vid = r["type"] == "video"
        wsd.append([name, tag, "วิดีโอ" if vid else "ภาพ", r["source"], r["resolution"], r["frames"],
                    r.get("source_fps", "-"), r.get("duration_s", "-"),
                    r["yolo_track_fps"] if vid else r["yolo_fps"], r["end_to_end_fps"],
                    r["processing_seconds"] if vid else r["end_to_end_s"], r["vlm_calls"],
                    r["vlm_mean_latency_s"] if vid else (round(r["vlm_latency_s"] / r["vlm_calls"], 2) if r["vlm_calls"] else 0),
                    BEH_TH[r["gt_behavior"]], BEH_TH.get(r["pred_behavior"], r["pred_behavior"]), r["decided_by"],
                    LEVEL_TH[r["gt_level"]], LEVEL_TH[r["pred_level"]], "✔" if r["correct"] else "✘",
                    r["vlm_reason"], r["output_video"] if vid else r["output_image"]])
        wsd.cell(row=wsd.max_row, column=18).fill = PatternFill("solid", fgColor=LEVEL_FILL[r["pred_level"]])

    # ---- ก่อน/หลังแก้กฎ + prompt (ชุดเดิม) และผลชุด holdout
    wsf = wb.create_sheet("Before-After Fix")
    header(wsf, ["Model", "ชุดเดิม ก่อนแก้: Accuracy", "ชุดเดิม ก่อนแก้: Precision", "ชุดเดิม ก่อนแก้: ผิด",
                 "ชุดเดิม หลังแก้: Accuracy", "ชุดเดิม หลังแก้: Precision", "ชุดเดิม หลังแก้: ผิด",
                 "Holdout (ชุดใหม่): Accuracy", "Holdout: Precision", "Holdout: F1", "Holdout: ผิด"],
           {4: 40, 7: 40, 11: 60})

    def _wrong(ss):
        return ", ".join(f"{Path(r['source']).stem}→{BEH_TH.get(r['pred_behavior'], r['pred_behavior'])}"
                         for r in ss["rows"] if not r["correct"]) or "-"

    for name in done:
        row = [name]
        for f in (RES / name / "summary_before_fix2.json", RES / name / "summary.json"):
            if f.exists():
                ss = json.loads(f.read_text(encoding="utf-8"))
                row += [r4(ss["behavior_all"]["accuracy"]), r4(ss["behavior_all"]["macro_precision"]), _wrong(ss)]
            else:
                row += [None, None, None]
        f = RES / name / "holdout" / "summary.json"
        if f.exists():
            ss = json.loads(f.read_text(encoding="utf-8"))
            m = ss["behavior_all"]
            row += [r4(m["accuracy"]), r4(m["macro_precision"]), r4(m["macro_f1"]), _wrong(ss)]
        wsf.append(row)
    for row in wsf.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    wsf.append([])
    wsf.append(["", "การแก้ไข (ไม่ได้เทรน YOLO ใหม่): 1) กฎ: ถ้ามีพัสดุ/มอเตอร์ไซค์แต่ใบหน้าถูกปิด -> 'ไม่ชัดเจน' (น่าสงสัย) "
                    "ให้ Qwen ตัดสิน  2) prompt Qwen: ไม่ต้องเห็นรั้ว/บ้านก็ตัดสินได้, ภาพนิ่งห้ามตอบเดินวนเวียน, "
                    "ไรเดอร์ใส่หมวก/ผ้าปิดหน้ายังเป็นการส่งของ"])
    wsf.append(["", "Holdout = วิดีโอ HMDB51 14 คลิป (ปีน/ข้ามกำแพง-รั้ว 6, เดินผ่าน 8) + ภาพ test set 28 ภาพที่ไม่เคยใช้ระหว่างปรับแก้"])

    add_4b_sheets(wb, done)

    # ---- Dataset
    wss = wb.create_sheet("Dataset")
    for r in stat_rows:
        wss.append(r)
    wss.append([])
    wss.append(["คลาส: 0 person (บุคคลทั่วไป), 1 helmet (หมวกนิรภัย), 2 masked_face (ใบหน้าที่มีสิ่งปิดบัง), "
                "3 parcel_foodbag (กล่องพัสดุ/ถุงอาหาร), 4 motorcycle (รถจักรยานยนต์)"])
    wss.append(["แบ่ง train/val/test = 70/15/15 แยกตามโฟลเดอร์ต้นทาง (seed=42)"])

    # ---- Per-class mAP
    wsc = wb.create_sheet("Per-class mAP50-95 (test)")
    names = ["person", "helmet", "masked_face", "parcel_foodbag", "motorcycle"]
    header(wsc, ["Model"] + names)
    for name in done:
        t = json.loads((RUNS / name / "results.json").read_text(encoding="utf-8"))
        wsc.append([name] + [t["test_map50_95_per_class"].get(c) for c in names])

    # ---- ภาพตัวอย่างผลลัพธ์
    wsi = wb.create_sheet("Result Images")
    wsi.column_dimensions["A"].width = 14
    row = 1
    for name in done:
        d = RES / name
        if not d.exists():
            continue
        # ข้ามไฟล์ thumbnail "_xl_*" ที่สคริปต์นี้สร้างไว้เอง ไม่งั้นรันซ้ำแล้วชื่อไฟล์จะซ้อน _xl__xl_... ไปเรื่อย ๆ
        snaps = [p for p in sorted(d.glob("*_snapshot.jpg")) if not p.name.startswith("_xl_")][:4] + \
                [p for p in sorted(d.glob("*_result.jpg")) if not p.name.startswith("_xl_")][:4]
        wsi.cell(row=row, column=1, value=name).font = Font(bold=True, size=14)
        col = 2
        for k, p in enumerate(snaps):
            thumb = d / ("_xl_" + p.name)
            im = Image.open(p)
            im.thumbnail((320, 240))
            im.save(thumb)
            xl = XLImage(str(thumb))
            wsi.add_image(xl, f"{get_column_letter(col)}{row + 1}")
            wsi.cell(row=row, column=col, value=p.name)
            col += 6
            if k == 3:
                row += 14
                col = 2
        row += 15
    wb.save(OUT)
    print(f"saved {OUT}  models: {done}")


if __name__ == "__main__":
    main()
