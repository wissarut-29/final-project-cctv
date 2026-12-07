"""
สร้างตารางผลการทดลองสำหรับบทที่ 4 (.docx) ตามรูปแบบปริญญานิพนธ์ มทร.ธัญบุรี (คู่มือ พ.ศ. 2560)
ดึงตัวเลขจาก runs/compare/*/results.json และ results/*/(holdout/)summary*.json โดยตรง

    python scripts/make_ch4_tables.py
ผลลัพธ์: บทที่4_ตารางผลการทดลอง.docx (โฟลเดอร์โปรเจกต์)
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(__file__).resolve().parent.parent
RUNS, RES = ROOT / "runs" / "compare", ROOT / "results"
OUT = ROOT / "บทที่4_ตารางผลการทดลอง.docx"
FIG = RES / "figures_ch4"  # รูปที่สร้างขึ้นใหม่สำหรับบทที่ 4
MODELS = ["YOLOv8l", "YOLOv9c", "YOLOv10l", "YOLO11l", "YOLO12l", "YOLO26l"]
FONT = "TH Sarabun New"
BODY_PT, TABLE_PT = 16, 14
BEH_TH = {"delivery": "ส่งพัสดุ/อาหาร", "passing": "เดินผ่าน", "loitering": "เดินวนเวียน",
          "fence_climbing": "ปีนรั้ว/ข้ามแนวรั้ว", "face_covered": "สวมหมวกนิรภัย/ปิดบังใบหน้า",
          "unclear": "ไม่ชัดเจน", "no_person": "ไม่พบบุคคล"}
# สรุปเหตุผลของ Qwen3-VL เป็นภาษาไทย (กรณีที่ Qwen ตีความต่างจากคำตอบจริง)
REASON_TH = {"walk_340": "มองว่าเป็นพนักงานส่งของ เนื่องจากสวมเสื้อกั๊กและหมวกแก๊ป",
             "walk_468": "มองว่ายืนและขยับอยู่หน้าบ้านโดยไม่มีจุดประสงค์ชัดเจน (เดินวนเวียน)"}
SHORT = {"fence_climbing": "ปีน/ข้ามรั้ว", "passing": "เดินผ่าน", "loitering": "เดินวนเวียน",
         "delivery": "ส่งของ", "face_covered": "ปิดหน้า", "unclear": "ไม่ชัดเจน", "no_person": "ไม่พบบุคคล"}
LEVEL_TH = {"normal": "ปกติ", "suspicious": "น่าสงสัย", "intruder": "ผู้บุกรุก"}
CLASSES = ["person", "helmet", "masked_face", "parcel_foodbag", "motorcycle"]
CLASS_TH = {"person": "บุคคล", "helmet": "หมวกนิรภัย", "masked_face": "ใบหน้าถูกปิดบัง",
            "parcel_foodbag": "พัสดุ/ถุงอาหาร", "motorcycle": "รถจักรยานยนต์"}


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def f3(x):
    return f"{x:.3f}"


# ---------------------------------------------------------------- รูปแบบเอกสาร
def set_font(run, size, bold=False):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), FONT)
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:val"), "th-TH")
    lang.set(qn("w:bidi"), "th-TH")  # ให้ Word ตัดคำภาษาไทยด้วยพจนานุกรม (ไม่ยืดตัวอักษร)
    for tag in ("w:szCs",):
        el = rpr.find(qn(tag))
        if el is None:
            el = OxmlElement(tag)
            rpr.append(el)
        el.set(qn("w:val"), str(size * 2))
    if bold:
        b = rpr.find(qn("w:bCs"))
        if b is None:
            rpr.append(OxmlElement("w:bCs"))


def setup(doc):
    s = doc.sections[0]
    s.page_width, s.page_height = Cm(21.0), Cm(29.7)
    s.top_margin, s.left_margin = Cm(3.81), Cm(3.81)
    s.bottom_margin, s.right_margin = Cm(2.54), Cm(2.54)
    s.header_distance = Cm(1.9)
    st = doc.styles["Normal"]
    st.font.name, st.font.size = FONT, Pt(BODY_PT)
    rpr = st.element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), FONT)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), str(BODY_PT * 2))
    rpr.append(szcs)
    lang = OxmlElement("w:lang")
    lang.set(qn("w:val"), "th-TH")
    lang.set(qn("w:bidi"), "th-TH")
    rpr.append(lang)
    pf = st.paragraph_format
    pf.space_before = pf.space_after = Pt(0)


def para(doc, text, size=BODY_PT, bold=False, align=None, indent_cm=None):
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    if indent_cm is not None:
        p.paragraph_format.first_line_indent = Cm(indent_cm)
    set_font(p.add_run(text), size, bold)
    return p


def caption(doc, num, title):
    """ตารางที่ 4.x␣␣ชื่อตาราง  (คำว่า 'ตารางที่' + เลข ตัวหนา, ชิดซ้าย, อยู่บนตาราง)"""
    doc.add_paragraph()  # เว้น 1 บรรทัดก่อนแทรกตาราง
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.keep_with_next = True
    set_font(p.add_run(f"ตารางที่  4.{num}"), BODY_PT, bold=True)
    set_font(p.add_run(f"  {title}"), BODY_PT)


def note(doc, text, indent=2.0):
    return para(doc, text, size=BODY_PT, align=WD_ALIGN_PARAGRAPH.THAI_JUSTIFY, indent_cm=indent)


def lead(doc, text, indent=2.0):
    """ย่อหน้าเนื้อความ จัดแบบกระจาย; ใต้หัวข้อรอง x.y.z ย่อหน้า 2 ซม. ใต้หัวข้อสำคัญ x.y ย่อหน้า 1 ซม. (คู่มือ น.10)"""
    return para(doc, text, align=WD_ALIGN_PARAGRAPH.THAI_JUSTIFY, indent_cm=indent)


def _head(doc, text, num_at):
    """เลขหัวข้ออยู่ที่ num_at ซม. ชื่อหัวข้ออยู่ถัดไป 1 ซม. ตัวหนา (คู่มือ น.10 รูปที่ 2.1)"""
    num, title = text.split("  ", 1)
    p = para(doc, f"{num}\t{title}", bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
    p.paragraph_format.left_indent = Cm(num_at + 1.0)
    p.paragraph_format.first_line_indent = Cm(-1.0)
    p.paragraph_format.keep_with_next = True
    return p


def h1(doc, text):  # หัวข้อสำคัญ 4.x (เว้น 1 บรรทัดก่อนขึ้นหัวข้อสำคัญใหม่)
    doc.add_paragraph()
    return _head(doc, text, 0.0)


def h2(doc, text):  # หัวข้อรอง 4.x.y
    return _head(doc, text, 1.0)


def page_number(doc):
    hp = doc.sections[0].header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = hp.add_run()
    set_font(r, BODY_PT)
    for kind, txt in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = txt
        r._r.append(el)


def repeat_header(row):
    trpr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    trpr.append(el)
    cant = OxmlElement("w:cantSplit")
    trpr.append(cant)


def table(doc, head, rows, widths_cm, size=TABLE_PT, left_cols=(0,), keep=True):
    t = doc.add_table(rows=1, cols=len(head))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for i, h in enumerate(head):
        c = t.rows[0].cells[i]
        c.text = ""
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_font(p.add_run(h), size, bold=True)
    repeat_header(t.rows[0])
    for r in rows:
        cells = t.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if i in left_cols else WD_ALIGN_PARAGRAPH.CENTER
            set_font(p.add_run("" if v is None else str(v)), size)
    for k, row in enumerate(t.rows):
        for i, w in enumerate(widths_cm):
            row.cells[i].width = Cm(w)
            if keep and k < len(t.rows) - 1:  # ตารางสั้นไม่ให้ขาดข้ามหน้า
                for pp in row.cells[i].paragraphs:
                    pp.paragraph_format.keep_with_next = True
    doc.add_paragraph()  # เว้น 1 บรรทัดหลังตาราง
    return t


def _no_borders(t):
    tblpr = t._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:val"), "nil")
        b.append(e)
    tblpr.append(b)


def figure(doc, num, title, items, width_cm=14.0, cols=1):
    """แทรกรูปจัดกึ่งกลาง + คำบรรยายใต้รูป 'รูปที่ 4.x␣␣ชื่อรูป' (คู่มือ น.13)
    items = [(path, คำบรรยายย่อย หรือ None), ...]; หลายภาพจัดเป็นตารางไม่มีเส้นขอบ"""
    doc.add_paragraph()  # เว้น 1 บรรทัดก่อนแทรกรูป
    if len(items) == 1:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(items[0][0]), width=Cm(width_cm))
    else:
        rows = (len(items) + cols - 1) // cols
        t = doc.add_table(rows=rows, cols=cols)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _no_borders(t)
        w = width_cm / cols - 0.3
        for i, (path, sub) in enumerate(items):
            cell = t.rows[i // cols].cells[i % cols]
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(str(path), width=Cm(w))
            if sub:
                q = cell.add_paragraph()
                q.alignment = WD_ALIGN_PARAGRAPH.CENTER
                q.paragraph_format.keep_with_next = True
                set_font(q.add_run(sub), TABLE_PT)
        for row in t.rows:
            trpr = row._tr.get_or_add_trPr()
            trpr.append(OxmlElement("w:cantSplit"))
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(p.add_run(f"รูปที่  4.{num}"), BODY_PT, bold=True)
    set_font(p.add_run(f"  {title}"), BODY_PT)
    doc.add_paragraph()  # เว้น 1 บรรทัดหลังรูป


def training_curves():
    """กราฟ mAP@50 และ mAP@50-95 บนชุดตรวจสอบตามรอบการฝึกของ YOLO ทั้ง 6 รุ่น (จาก results.csv)"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIG.mkdir(parents=True, exist_ok=True)
    curves = {}
    for m in MODELS:
        rows = list(csv.DictReader((RUNS / m / "results.csv").open(encoding="utf-8")))
        curves[m] = {k: [float(r[k]) for r in rows] for k in ("epoch", "metrics/mAP50(B)", "metrics/mAP50-95(B)")}
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), dpi=200)
    for ax, key, lab in ((axes[0], "metrics/mAP50(B)", "(a) mAP@50"), (axes[1], "metrics/mAP50-95(B)", "(b) mAP@50-95")):
        for m in MODELS:
            ax.plot(curves[m]["epoch"], curves[m][key], label=m, linewidth=1.6 if m == "YOLO26l" else 1.1)
        ax.set_xlabel("Epoch")
        ax.set_ylabel(lab.split(" ", 1)[1] + " (validation)")
        ax.set_title(lab)
        ax.grid(alpha=0.3)
    axes[1].legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    out = FIG / "training_curves.png"
    fig.savefig(out)
    plt.close(fig)
    return out, curves


# ---------------------------------------------------------------- ข้อมูล
def main():
    sys.stdout.reconfigure(encoding="utf-8")
    R = {m: load(RUNS / m / "results.json") for m in MODELS}
    S = {m: load(RES / m / "summary.json") for m in MODELS}
    B = {m: load(RES / m / "summary_before_fix2.json") for m in MODELS}
    H = {m: load(RES / m / "holdout" / "summary.json") for m in MODELS}
    stats = list(csv.reader((ROOT / "data" / "dataset" / "stats.csv").open(encoding="utf-8-sig")))

    doc = Document()
    setup(doc)
    page_number(doc)
    doc.sections[0].different_first_page_header_footer = True  # หน้าแรกของบทไม่พิมพ์เลขหน้า แต่นับ (คู่มือ น.8)
    # หัวบท (กึ่งกลาง ตัวหนา 16 pt) + คำนำเข้าสู่บท
    for t in ("บทที่ 4", "ผลการดำเนินงานและการวิเคราะห์"):
        para(doc, t, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_paragraph()
    lead(doc, "บทนี้นำเสนอผลการดำเนินงานตามวิธีการในบทที่ 3 ประกอบด้วยรายละเอียดของชุดข้อมูล ค่าพารามิเตอร์ที่ใช้ฝึก"
              "โมเดล ผลการตรวจจับวัตถุของ YOLO ทั้ง 6 รุ่น ผลการจำแนกพฤติกรรมด้วย YOLO ร่วมกับ Qwen3-VL "
              "ผลก่อนและหลังการปรับกฎและคำสั่ง ความเร็วในการประมวลผล รายการที่จำแนกผิด และผลการเปรียบเทียบ "
              "Qwen3-VL ขนาด 8B และ 4B พร้อมรูปตัวอย่างผลการทำงานของระบบ แล้วจึงอภิปรายผลการทดลอง "
              "และสรุปผลเทียบกับวัตถุประสงค์ของโครงงานในตอนท้ายของบท", indent=1.0)
    n = nf = 0
    T, F = {}, {}  # เลขตาราง/รูปตามชื่ออ้างอิง ใช้ในอภิปรายผลแทนการพิมพ์เลขเอง
    h1(doc, "4.1  ผลการดำเนินงาน")
    lead(doc, "ผลการดำเนินงานแบ่งออกเป็น 6 ส่วน ได้แก่ ชุดข้อมูลและการฝึกโมเดล ผลการตรวจจับวัตถุ "
              "ผลการจำแนกพฤติกรรม ความเร็วในการประมวลผล ผลรายคลิปและข้อผิดพลาด "
              "และการเปรียบเทียบขนาดของ Qwen3-VL ดังนี้", indent=1.0)
    h2(doc, "4.1.1  ชุดข้อมูลและการฝึกโมเดล")

    def cap(title, text, key=None):
        nonlocal n
        n += 1
        if key:
            T[key] = n
        lead(doc, text.replace("{T}", f"ตารางที่ 4.{n}"))
        caption(doc, n, title)

    def fig(title, text, items, key, width_cm=14.0, cols=1):
        nonlocal nf
        nf += 1
        F[key] = nf
        lead(doc, text.replace("{F}", f"รูปที่ 4.{nf}"))
        figure(doc, nf, title, items, width_cm, cols)

    # 4.1 ชุดข้อมูลแยกตามแหล่ง
    src = [r for r in stats if r and r[0] in {"Person", "Helmet", "face_covered", "parcel_foodbag", "Motorcycle"}]
    src_th = {"Person": "บุคคล (Person)", "Helmet": "หมวกนิรภัย (Helmet)", "face_covered": "ปิดบังใบหน้า (face_covered)",
              "parcel_foodbag": "พัสดุ/ถุงอาหาร (parcel_foodbag)", "Motorcycle": "รถจักรยานยนต์ (Motorcycle)"}
    tot = [sum(int(r[i]) for r in src) for i in (1, 2, 3, 4)]
    cap("จำนวนภาพในชุดข้อมูลแยกตามแหล่งข้อมูล", f"ชุดข้อมูลที่ใช้ฝึกและทดสอบโมเดลตรวจจับวัตถุมีทั้งหมด {tot[0]:,} ภาพ แบ่งเป็นชุดฝึก (Train) ชุดตรวจสอบ (Validation) และชุดทดสอบ (Test) ในสัดส่วนร้อยละ 70 : 15 : 15 โดยแบ่งแยกตามแหล่งข้อมูลแต่ละแหล่ง ดังแสดงใน{{T}}")
    table(doc, ["แหล่งข้อมูล", "ทั้งหมด", "Train", "Validation", "Test"],
          [[src_th[r[0]], f"{int(r[1]):,}", f"{int(r[2]):,}", f"{int(r[3]):,}", f"{int(r[4]):,}"] for r in src]
          + [["รวม", *[f"{v:,}" for v in tot]]], [5.6, 2.2, 2.2, 2.4, 2.2])

    # 4.2 จำนวนวัตถุแยกตามคลาส
    inst = {r[0]: r for r in stats if r and r[0] in {"train", "val", "test"}}
    cap("จำนวนวัตถุที่กำกับในชุดข้อมูลแยกตามคลาส", "จำนวนวัตถุ (Instance) ที่กำกับกรอบไว้ในชุดข้อมูลทั้ง 5 คลาส แสดงใน{T} คลาสบุคคลและรถจักรยานยนต์มีจำนวนมาก ส่วนคลาสใบหน้าถูกปิดบังและพัสดุหรือถุงอาหารมีจำนวนน้อยกว่าคลาสอื่นอย่างชัดเจน")
    hdr = stats[0]
    rows = []
    for c in CLASSES:
        k = hdr.index(c)
        v = [int(inst[s][k]) for s in ("train", "val", "test")]
        rows.append([f"{CLASS_TH[c]} ({c})", *[f"{x:,}" for x in v], f"{sum(v):,}"])
    table(doc, ["คลาส", "Train", "Validation", "Test", "รวม"], rows, [5.6, 2.2, 2.4, 2.2, 2.2])

    # 4.3 ค่าพารามิเตอร์การฝึก
    hyp, aug = R["YOLOv8l"]["hyp"], R["YOLOv8l"]["aug"]
    cap("ค่าพารามิเตอร์ที่ใช้ฝึกโมเดล YOLO ทั้ง 6 รุ่น", "โมเดล YOLO ทั้ง 6 รุ่น ได้แก่ YOLOv8l YOLOv9c YOLOv10l YOLO11l YOLO12l และ YOLO26l ถูกฝึกด้วยค่าพารามิเตอร์ชุดเดียวกันเพื่อให้เปรียบเทียบกันได้อย่างเป็นธรรม ดังแสดงใน{T}")
    prm = [["จำนวนรอบการฝึก (Epochs)", hyp["epochs"]], ["ขนาดภาพ (Image size)", f"{hyp['imgsz']} × {hyp['imgsz']} พิกเซล"],
           ["ขนาดแบตช์ (Batch size)", hyp["batch"]], ["ตัวปรับค่าน้ำหนัก (Optimizer)", hyp["optimizer"]],
           ["อัตราการเรียนรู้เริ่มต้น (lr0)", hyp["lr0"]], ["การลดอัตราการเรียนรู้", "Cosine (cos_lr = True)"],
           ["Mixed precision (AMP)", "เปิดใช้"], ["ค่า Seed", hyp["seed"]],
           ["การเพิ่มข้อมูล (Augmentation)",
            f"Mosaic {aug['mosaic']} (ปิดใน {aug['close_mosaic']} รอบสุดท้าย), Scale {aug['scale']}, "
            f"Flip LR {aug['fliplr']}, Translate {aug['translate']}, HSV ({aug['hsv_h']}, {aug['hsv_s']}, {aug['hsv_v']})"],
           ["น้ำหนักตั้งต้น (Pretrained)", "COCO ของ Ultralytics"],
           ["ฮาร์ดแวร์", "NVIDIA GeForce RTX 4070 12 GB"]]
    table(doc, ["พารามิเตอร์", "ค่าที่ใช้"], prm, [5.8, 8.8], left_cols=(0, 1))

    # รูป: กราฟการฝึก
    png, cv = training_curves()
    k95 = {}
    for m in MODELS:
        ys = cv[m]["metrics/mAP50-95(B)"]
        k95[m] = next(int(cv[m]["epoch"][i]) for i, y in enumerate(ys) if y >= 0.95 * max(ys))
    vmax = {m: max(cv[m]["metrics/mAP50-95(B)"]) for m in MODELS}
    fig("ค่า mAP บนชุดตรวจสอบตามรอบการฝึกของโมเดล YOLO ทั้ง 6 รุ่น",
        f"การเปลี่ยนแปลงของค่า mAP@50 และ mAP@50-95 บนชุดตรวจสอบตลอด {hyp['epochs']} รอบการฝึกแสดงใน{{F}} "
        f"ทุกรุ่นมีค่า mAP เพิ่มขึ้นเร็วในช่วงแรกและเข้าใกล้ค่าคงที่ในช่วงท้าย โดยค่า mAP@50-95 ถึงร้อยละ 95 "
        f"ของค่าสูงสุดภายในรอบที่ {min(k95.values())} ถึง {max(k95.values())} และค่าสูงสุดบนชุดตรวจสอบอยู่ระหว่าง "
        f"{min(vmax.values()):.3f} ถึง {max(vmax.values()):.3f} แสดงว่าจำนวนรอบการฝึกที่ใช้เพียงพอให้โมเดลลู่เข้า",
        [(png, None)], "train", width_cm=14.5)

    # 4.4 ผลการตรวจจับวัตถุ
    h2(doc, "4.1.2  ผลการตรวจจับวัตถุ")
    b_map = max(MODELS, key=lambda m: R[m]['test_map50_95'])
    b_fps = max(MODELS, key=lambda m: R[m]['test_fps'])
    who = (f"{b_map} ให้ทั้งค่า mAP@50-95 และความเร็วในการตรวจจับสูงสุด" if b_map == b_fps
           else f"{b_map} ให้ค่า mAP@50-95 สูงสุด และ {b_fps} มีความเร็วในการตรวจจับสูงสุด")
    cap("ผลการตรวจจับวัตถุ 5 คลาสบนชุดทดสอบ", f"ผลการประเมินโมเดลที่ดีที่สุด (best.pt) ของแต่ละรุ่นบนชุดทดสอบ 1,127 ภาพ แสดงใน{{T}} โดย {who}", "det")
    rows = [[m, f"{R[m]['train_seconds'] / 60:.1f}", f3(R[m]["test_precision"]), f3(R[m]["test_recall"]),
             f3(R[m]["test_map50"]), f3(R[m]["test_map50_95"]), f"{R[m]['test_fps']:.1f}",
             f"{R[m]['test_ms_per_image']:.1f}"] for m in MODELS]
    table(doc, ["โมเดล", "เวลาฝึก (นาที)", "Precision", "Recall", "mAP@50", "mAP@50-95", "FPS", "ms/ภาพ"],
          rows, [2.2, 1.8, 1.8, 1.7, 1.8, 2.0, 1.5, 1.7])
    note(doc, "หมายเหตุ  YOLOv9 ใช้ขนาด c เนื่องจาก Ultralytics ไม่มีขนาด l;  FPS และ ms/ภาพ วัดจาก YOLO เพียงอย่างเดียว "
              "(รวม preprocess, inference, postprocess)")

    # 4.5 mAP รายคลาส
    cap("ค่า mAP@50-95 รายคลาสบนชุดทดสอบ", "ค่า mAP@50-95 ของแต่ละคลาสแสดงใน{T} ทุกรุ่นตรวจจับคลาสใบหน้าถูกปิดบังและพัสดุหรือถุงอาหารได้ต่ำกว่าคลาสอื่น ซึ่งสอดคล้องกับจำนวนวัตถุที่น้อยกว่าในชุดข้อมูล", "cls")
    rows = [[m, *[f3(R[m]["test_map50_95_per_class"][c]) for c in CLASSES]] for m in MODELS]
    table(doc, ["โมเดล", "บุคคล", "หมวกนิรภัย", "ใบหน้าถูกปิดบัง", "พัสดุ/ถุงอาหาร", "รถจักรยานยนต์"],
          rows, [2.4, 2.2, 2.3, 2.7, 2.6, 2.6])

    # รูป: Confusion matrix / PR curve / ตัวอย่างการตรวจจับ ของรุ่นที่ได้ mAP@50-95 สูงสุด
    # ค่าตัวเลขในข้อความอ่านจากรูป confusion_matrix_normalized.png และ BoxPR_curve.png ของ Ultralytics (YOLO26l)
    assert b_map == "YOLO26l", "ตัวเลขที่อ่านจากรูปเป็นของ YOLO26l — ถ้ารุ่นที่ดีที่สุดเปลี่ยนต้องอ่านค่าจากรูปใหม่"
    tdir = RUNS / b_map / "test"
    fig(f"เมทริกซ์ความสับสนแบบนอร์มัลไลซ์ของ {b_map} บนชุดทดสอบ",
        f"เมทริกซ์ความสับสนแบบนอร์มัลไลซ์ (Normalized Confusion Matrix) ของ {b_map} บนชุดทดสอบแสดงใน{{F}} "
        "แกนนอนคือคลาสจริงและแกนตั้งคือคลาสที่โมเดลทำนาย ค่าบนแนวทแยงอยู่ระหว่าง 0.87 ถึง 0.97 "
        "คู่คลาสที่สับสนกันมากที่สุดคือใบหน้าถูกปิดบังกับหมวกนิรภัย (ใบหน้าถูกปิดบังถูกทำนายเป็นหมวกนิรภัย 0.06 "
        "และหมวกนิรภัยถูกทำนายเป็นใบหน้าถูกปิดบัง 0.04) รองลงมาคือพัสดุหรือถุงอาหารถูกทำนายเป็นใบหน้าถูกปิดบัง 0.05 "
        "ส่วนกรอบที่โมเดลตรวจพบบนพื้นหลัง (False Positive) ร้อยละ 55 ถูกทำนายเป็นบุคคล และร้อยละ 33 ถูกทำนายเป็นรถจักรยานยนต์",
        [(tdir / "confusion_matrix_normalized.png", None)], "cm", width_cm=13.0)
    fig(f"กราฟความแม่นยำและค่าความไว (Precision-Recall Curve) ของ {b_map} บนชุดทดสอบ",
        f"กราฟความแม่นยำเทียบกับค่าความไว (Precision-Recall Curve) ของ {b_map} แสดงใน{{F}} "
        "คลาสบุคคลและรถจักรยานยนต์มีพื้นที่ใต้กราฟมากที่สุด (mAP@50 เท่ากับ 0.870 และ 0.863) "
        "รองลงมาคือหมวกนิรภัย (0.798) พัสดุหรือถุงอาหาร (0.614) และใบหน้าถูกปิดบัง (0.544) "
        "โดยกราฟของคลาสใบหน้าถูกปิดบังลดลงตั้งแต่ค่าความไวประมาณ 0.3 แสดงว่าเมื่อต้องการตรวจพบวัตถุคลาสนี้ให้ครบมากขึ้น "
        f"จะเกิดการตรวจจับผิดเพิ่มขึ้นอย่างรวดเร็ว ค่า mAP@50 รวมทุกคลาสเท่ากับ {R[b_map]['test_map50']:.3f} ตรงกับตารางที่ 4.{T['det']}",
        [(tdir / "BoxPR_curve.png", None)], "pr", width_cm=13.0)
    fig(f"ตัวอย่างผลการตรวจจับวัตถุของ {b_map} บนภาพชุดทดสอบ",
        f"ตัวอย่างผลการตรวจจับวัตถุของ {b_map} บนภาพชุดทดสอบเทียบกับกรอบที่กำกับไว้แสดงใน{{F}} "
        "ตัวเลขบนกรอบที่โมเดลทำนายคือค่าความเชื่อมั่น (Confidence) ของแต่ละกรอบ",
        [(tdir / "val_batch0_labels.jpg", "(ก) กรอบวัตถุที่กำกับไว้"),
         (tdir / "val_batch0_pred.jpg", "(ข) กรอบวัตถุที่โมเดลทำนาย")], "batch", width_cm=14.5, cols=1)

    # 4.6 สื่อทดสอบพฤติกรรม
    def media(s):
        out = defaultdict(list)
        for r in s["rows"]:
            out[(r["type"], r["gt_behavior"])].append(Path(r["source"]).stem)
        return out

    h2(doc, "4.1.3  ผลการจำแนกพฤติกรรม")
    cap("วิดีโอและภาพที่ใช้ทดสอบการจำแนกพฤติกรรม", "การทดสอบการจำแนกพฤติกรรมใช้วิดีโอจากชุดข้อมูล HMDB51 ร่วมกับภาพนิ่งจากชุดทดสอบ แบ่งเป็นชุดเดิมที่ใช้ระหว่างพัฒนากฎและคำสั่ง (Prompt) และชุด Holdout ที่ไม่ได้ใช้ระหว่างพัฒนา ดังแสดงใน{T}")
    rows = []
    for tag, s in (("ชุดเดิม", S["YOLOv8l"]), ("Holdout", H["YOLOv8l"])):
        for (typ, gt), names in media(s).items():
            src_ = "HMDB51" if typ == "video" else "Test set"
            rows.append([tag, f"{'วิดีโอ' if typ == 'video' else 'ภาพนิ่ง'} ({src_})", BEH_TH[gt],
                         LEVEL_TH[{"delivery": "normal", "passing": "normal", "face_covered": "suspicious",
                                   "fence_climbing": "intruder"}[gt]], len(names),
                         ", ".join(names) if typ == "video" else f"{names[0]} ถึง {names[-1]}"])
    table(doc, ["ชุด", "ชนิด", "พฤติกรรมจริง", "ระดับ", "จำนวน", "ไฟล์"], rows,
          [1.7, 2.6, 2.6, 1.6, 1.3, 4.9], size=12, left_cols=(0, 1, 2, 5))
    note(doc, "หมายเหตุ  ชุด Holdout ไม่ได้ใช้ระหว่างปรับกฎและ prompt จึงใช้เป็นผลหลักในการประเมิน")

    # 4.7 ผลจำแนกพฤติกรรม holdout
    cap("ผลการจำแนกพฤติกรรมด้วย YOLO ร่วมกับ Qwen3-VL บนชุด Holdout", f"ผลการจำแนกพฤติกรรมบนชุด Holdout จำนวน 42 รายการ แสดงใน{{T}} ทุกรุ่นมีค่าความถูกต้อง (Accuracy) อยู่ระหว่าง {min(H[m]['behavior_all']['accuracy'] for m in MODELS):.3f} ถึง {max(H[m]['behavior_all']['accuracy'] for m in MODELS):.3f} และค่าความแม่นยำ (Precision) อยู่ระหว่าง {min(H[m]['behavior_all']['macro_precision'] for m in MODELS):.3f} ถึง {max(H[m]['behavior_all']['macro_precision'] for m in MODELS):.3f} ซึ่งผ่านเกณฑ์ร้อยละ 80 ทุกรุ่น", "beh")
    rows = []
    for m in MODELS:
        b = H[m]["behavior_all"]
        ok = sum(r["correct"] for r in H[m]["rows"])
        rows.append([m, f"{ok}/{b['n']}", f3(b["accuracy"]), f3(b["macro_precision"]), f3(b["macro_recall"]),
                     f3(b["macro_f1"]), f3(b["level_accuracy"])])
    table(doc, ["โมเดล", "ถูก/ทั้งหมด", "Accuracy", "Precision", "Recall", "F1-score", "ระดับเหตุการณ์ถูก"],
          rows, [2.3, 2.0, 2.0, 2.0, 1.8, 2.0, 2.5])
    note(doc, "หมายเหตุ  Precision, Recall และ F1-score เป็นค่าเฉลี่ยแบบ Macro ของ 4 พฤติกรรม;  "
              "เกณฑ์ตามขอบเขตโครงงาน คือ Accuracy และ Precision ไม่ต่ำกว่า 0.80")

    # 4.8 F1 รายพฤติกรรม holdout
    beh = ["delivery", "passing", "fence_climbing", "face_covered"]
    cap("ค่า F1-score รายพฤติกรรมบนชุด Holdout", "ค่า F1-score ของแต่ละพฤติกรรมบนชุด Holdout แสดงใน{T}", "f1")
    sup = H["YOLOv8l"]["behavior_all"]["per_class"]
    rows = [[m, *[f3(H[m]["behavior_all"]["per_class"][c]["f1"]) for c in beh]] for m in MODELS]
    table(doc, ["โมเดล", *[f"{BEH_TH[c]} (n={sup[c]['support']})" for c in beh]], rows,
          [2.4, 3.0, 3.0, 3.1, 3.1])

    # เมทริกซ์ความสับสนของพฤติกรรมและระดับเหตุการณ์ (รุ่นที่ได้ mAP@50-95 สูงสุด, ชุด Holdout)
    bm = b_map
    hr = H[bm]["rows"]
    pcols = ["delivery", "passing", "loitering", "fence_climbing", "face_covered", "no_person"]
    pcols += sorted({r["pred_behavior"] for r in hr} - set(pcols))
    cnt = defaultdict(int)
    for r in hr:
        cnt[(r["gt_behavior"], r["pred_behavior"])] += 1
    ok_b = {g: cnt[(g, g)] for g in beh}
    tot_b = {g: sum(cnt[(g, p)] for p in pcols) for g in beh}
    worst = min(beh, key=lambda g: ok_b[g] / tot_b[g])
    cap(f"เมทริกซ์ความสับสนของการจำแนกพฤติกรรมด้วย {bm} ร่วมกับ Qwen3-VL บนชุด Holdout",
        f"เมทริกซ์ความสับสน (Confusion Matrix) ของการจำแนกพฤติกรรมด้วย {bm} ร่วมกับ Qwen3-VL บนชุด Holdout แสดงใน{{T}} "
        f"แถวคือพฤติกรรมจริงและหลักคือผลที่ระบบตัดสิน ระบบจำแนกถูก {sum(ok_b.values())} จาก {len(hr)} รายการ "
        f"พฤติกรรมที่จำแนกถูกน้อยที่สุดคือ{BEH_TH[worst]} ({ok_b[worst]} จาก {tot_b[worst]} รายการ) "
        f"โดยรายการที่ผิดทั้งหมดของพฤติกรรมนี้อยู่ในหลักไม่พบบุคคล" if all(
            p in (worst, "no_person") for (g, p), c in cnt.items() if g == worst and c) else
        f"เมทริกซ์ความสับสน (Confusion Matrix) ของการจำแนกพฤติกรรมด้วย {bm} ร่วมกับ Qwen3-VL บนชุด Holdout แสดงใน{{T}} "
        f"แถวคือพฤติกรรมจริงและหลักคือผลที่ระบบตัดสิน ระบบจำแนกถูก {sum(ok_b.values())} จาก {len(hr)} รายการ", "cmb")
    rows = [[BEH_TH[g], *[cnt[(g, p)] or "–" for p in pcols], tot_b[g]] for g in beh]
    rows.append(["รวม", *[sum(cnt[(g, p)] for g in beh) or "–" for p in pcols], len(hr)])
    table(doc, ["พฤติกรรมจริง", *[SHORT.get(p, p) for p in pcols], "รวม"], rows,
          [3.6] + [1.6] * len(pcols) + [1.2], size=12)
    note(doc, "หมายเหตุ  ไม่พบบุคคล หมายถึง YOLO ตรวจไม่พบบุคคลในภาพ ระบบจึงไม่ได้ส่งภาพให้ Qwen3-VL วิเคราะห์")

    levels = ["normal", "suspicious", "intruder"]
    lc = defaultdict(int)
    for r in hr:
        lc[(r["gt_level"], r["pred_level"])] += 1
    miss_i = sum(lc[("intruder", p)] for p in levels if p != "intruder")
    false_s = sum(lc[("normal", p)] for p in levels if p != "normal")
    cap(f"เมทริกซ์ความสับสนของระดับเหตุการณ์ด้วย {bm} ร่วมกับ Qwen3-VL บนชุด Holdout",
        f"เมื่อพิจารณาเป็นระดับเหตุการณ์ซึ่งเป็นผลที่ใช้สั่งงานการแจ้งเตือนและอุปกรณ์เตือนภัย ผลแสดงใน{{T}} "
        f"ระบบจัดระดับถูก {sum(lc[(l, l)] for l in levels)} จาก {len(hr)} รายการ มีเหตุการณ์ผู้บุกรุกที่ถูกจัดเป็นระดับต่ำกว่าจริง "
        f"{miss_i} รายการ และเหตุการณ์ปกติที่ถูกยกระดับเป็นน่าสงสัยหรือผู้บุกรุก {false_s} รายการ", "cml")
    rows = [[LEVEL_TH[g], *[lc[(g, p)] or "–" for p in levels], sum(lc[(g, p)] for p in levels)] for g in levels]
    table(doc, ["ระดับจริง", *[f"ระบบ: {LEVEL_TH[p]}" for p in levels], "รวม"], rows, [3.2, 2.8, 2.8, 2.8, 1.6])

    # ตัวอย่างเหตุผลที่ Qwen3-VL ตอบ (ข้อความต้นฉบับจาก summary.json + สรุปภาษาไทย)
    EX = {"jump_016": "บุคคลกำลังปีนข้ามกำแพงจากฝั่งหนึ่งไปอีกฝั่งหนึ่ง",
          "walk_001": "บุคคลเดินผ่านหน้ากล้องบนถนนโดยไม่หยุดและไม่ได้ข้องเกี่ยวกับตัวบ้าน",
          "parcel_foodbag_096": "บุคคลถือกล่องพัสดุ Amazon และกำลังส่งพัสดุ",
          "face_covered_031": "บุคคลสวมหมวกไหมพรมคลุมหน้าสีดำ ไม่ได้สวมชุดหรือหมวกของพนักงานส่งของ",
          "walk_468": "บุคคลยืนและขยับตัวเล็กน้อยใกล้บ้านโดยไม่มีจุดประสงค์ชัดเจนและไม่มีของที่จะส่ง"}
    byname = {Path(r["source"]).stem: r for r in hr}
    cap("ตัวอย่างเหตุผลประกอบการตัดสินของ Qwen3-VL บนชุด Holdout",
        f"Qwen3-VL ตอบผลการจำแนกพร้อมเหตุผลประกอบเป็นข้อความสั้น ตัวอย่างจากการทดสอบ {bm} บนชุด Holdout "
        "พฤติกรรมละ 1 รายการ และรายการที่ตีความต่างจากคำตอบจริง 1 รายการ แสดงใน{T}", "vlm")
    rows = []
    for k, th in EX.items():
        r = byname[k]
        rows.append([k, SHORT[r["gt_behavior"]], SHORT.get(r["pred_behavior"], r["pred_behavior"]),
                     r["vlm_reason"], th])
    table(doc, ["ไฟล์", "พฤติกรรมจริง", "ผลที่ได้", "เหตุผลที่ Qwen3-VL ตอบ (ต้นฉบับ)", "ความหมายโดยสรุป"], rows,
          [3.2, 1.6, 1.6, 4.2, 4.0], size=11, left_cols=(0, 3, 4), keep=False)

    hd = RES / bm / "holdout"
    fig(f"ตัวอย่างผลการจำแนกพฤติกรรมด้วย {bm} ร่วมกับ Qwen3-VL",
        f"ตัวอย่างภาพผลลัพธ์ของระบบสำหรับพฤติกรรมทั้ง 4 รูปแบบแสดงใน{{F}} กรอบสีแดง สีเหลือง และสีเขียว แทนระดับผู้บุกรุก "
        "น่าสงสัย และปกติ ตามลำดับ ข้อความบนกรอบบุคคลประกอบด้วยหมายเลขแทร็ก ค่าความเชื่อมั่น พฤติกรรม และวิธีที่ใช้ตัดสิน "
        "(VLM หรือ rule) ส่วนด้านล่างของภาพแสดงระดับเหตุการณ์และความเร็วในการประมวลผล",
        [(hd / "jump_016_snapshot.jpg", "(ก) ปีนรั้ว/ข้ามแนวรั้ว (jump_016)"),
         (hd / "walk_001_snapshot.jpg", "(ข) เดินผ่าน (walk_001)"),
         (hd / "parcel_foodbag_096_result.jpg", "(ค) ส่งพัสดุ/อาหาร (parcel_foodbag_096)"),
         (hd / "face_covered_031_result.jpg", "(ง) ปิดบังใบหน้า (face_covered_031)")], "ex", width_cm=14.0, cols=2)

    # 4.9 ก่อน/หลังแก้
    cap("เปรียบเทียบผลการจำแนกพฤติกรรมก่อนและหลังปรับกฎและคำสั่ง", "หลังการทดสอบครั้งแรกได้ปรับกฎการตัดสินและคำสั่ง (Prompt) ของ Qwen3-VL โดยไม่ได้ฝึกโมเดล YOLO ใหม่ ผลก่อนและหลังการปรับแสดงใน{T}", "fix")
    rows = []
    for m in MODELS:
        b0, b1, h = B[m]["behavior_all"], S[m]["behavior_all"], H[m]["behavior_all"]
        rows.append([m, f3(b0["accuracy"]), f3(b0["macro_precision"]), f3(b1["accuracy"]),
                     f3(b1["macro_precision"]), f3(h["accuracy"]), f3(h["macro_precision"])])
    table(doc, ["โมเดล", "ชุดเดิม ก่อนแก้ Accuracy", "ชุดเดิม ก่อนแก้ Precision", "ชุดเดิม หลังแก้ Accuracy",
                "ชุดเดิม หลังแก้ Precision", "Holdout Accuracy", "Holdout Precision"],
          rows, [2.2, 2.1, 2.1, 2.1, 2.1, 2.0, 2.0], size=12)
    note(doc, "หมายเหตุ  ชุดเดิม 23 รายการ (วิดีโอ 8 ภาพ 15) ถูกใช้ระหว่างปรับแก้ ผลหลังแก้จึงอาจสูงกว่าความเป็นจริง;  "
              "ไม่ได้ฝึกโมเดล YOLO ใหม่")

    # 4.10 ความเร็ว
    h2(doc, "4.1.4  ความเร็วในการประมวลผล")
    cap("ความเร็วในการประมวลผลของระบบบนชุด Holdout", "ความเร็วในการประมวลผลของระบบทั้งกรณีวิดีโอและภาพนิ่งแสดงใน{T} การเรียกใช้ Qwen3-VL ทำให้ความเร็วโดยรวมลดลงจากการใช้ YOLO เพียงอย่างเดียวอย่างชัดเจน", "speed")
    rows = []
    for m in MODELS:
        h = H[m]
        rows.append([m, f"{h['video_yolo_fps_mean']:.1f}", f"{h['video_e2e_fps_mean']:.2f}",
                     f"{h['image_e2e_fps_mean']:.3f}", f"{1 / h['image_e2e_fps_mean']:.2f}",
                     f"{h['vlm_latency_mean_s']:.2f}"])
    table(doc, ["โมเดล", "วิดีโอ: YOLO+ByteTrack (FPS)", "วิดีโอ: YOLO+Qwen3-VL (FPS)",
                "ภาพนิ่ง: YOLO+Qwen3-VL (ภาพ/วินาที)", "ภาพนิ่ง (วินาที/ภาพ)", "Qwen3-VL (วินาที/ครั้ง)"],
          rows, [2.3, 2.6, 2.6, 2.6, 2.2, 2.3], size=12)
    note(doc, "หมายเหตุ  วัดบน RTX 4070 12 GB โดย YOLO และ Qwen3-VL (qwen3-vl:8b-instruct ผ่าน Ollama) ใช้ GPU เดียวกัน;  "
              "วิดีโอเป็นค่าเฉลี่ยรายคลิป, ภาพนิ่งคิดจากจำนวนภาพหารเวลารวม;  Qwen3-VL ถูกเรียกเฉพาะบุคคล 2 คนที่ใหญ่ที่สุด "
              "ทุก 2 วินาที")

    # 4.11 รายคลิป (โมเดลที่ได้ mAP สูงสุด)
    best = max(MODELS, key=lambda m: R[m]["test_map50_95"])
    h2(doc, "4.1.5  ผลรายคลิปวิดีโอและรายการที่จำแนกผิด")
    cap(f"ผลการทดสอบรายคลิปวิดีโอของ {best} ร่วมกับ Qwen3-VL", f"ผลการทดสอบรายคลิปวิดีโอของ {best} ซึ่งให้ค่า mAP@50-95 สูงสุด แสดงจำนวนเฟรม ความเร็ว และผลการจำแนกของแต่ละคลิปใน{{T}}", "clip")
    rows = []
    for tag, s in (("เดิม", S[best]), ("Holdout", H[best])):
        for r in s["rows"]:
            if r["type"] != "video":
                continue
            rows.append([tag, Path(r["source"]).stem, r["frames"], f"{r['source_fps']:.0f}",
                         f"{r['yolo_track_fps']:.1f}", f"{r['end_to_end_fps']:.2f}", r["vlm_calls"],
                         SHORT.get(r["gt_behavior"]), SHORT.get(r["pred_behavior"], r["pred_behavior"]),
                         "✓" if r["correct"] else "✗"])
    table(doc, ["ชุด", "คลิป", "เฟรม", "FPS ต้นฉบับ", "FPS YOLO", "FPS รวม Qwen", "เรียก Qwen (ครั้ง)",
                "พฤติกรรมจริง", "ผลที่ได้", "ถูก"],
          rows, [1.6, 1.7, 1.1, 1.4, 1.2, 1.3, 1.3, 2.0, 2.0, 0.8], size=11, left_cols=(0, 1), keep=False)

    # 4.12 ข้อผิดพลาด holdout
    cap("รายการที่จำแนกผิดบนชุด Holdout และสาเหตุ", "รายการที่ระบบจำแนกผิดบนชุด Holdout พร้อมสาเหตุแสดงใน{T}", "err")
    wrong = defaultdict(list)
    info = {}
    for m in MODELS:
        for r in H[m]["rows"]:
            if not r["correct"]:
                k = (Path(r["source"]).stem, r["gt_behavior"], r["pred_behavior"], r["decided_by"])
                wrong[k].append(m)
                info[k] = r

    def cause(k):
        _, gt, pred, by = k
        if pred == "no_person":
            return "YOLO ตรวจไม่พบบุคคล (ภาพมืด/วัตถุเล็ก/มีสัญญาณรบกวน) จึงไม่ได้ส่งให้ Qwen3-VL"
        if by == "rule":
            return "ตัดสินด้วยกฎ เนื่องจาก Qwen3-VL ยังไม่ได้ยืนยันหรือตอบไม่ชัดเจน"
        return "Qwen3-VL ตีความต่างจากคำตอบจริง: " + REASON_TH.get(k[0], info[k]["vlm_reason"])

    rows = [[k[0], BEH_TH[k[1]], BEH_TH.get(k[2], k[2]), ", ".join(ms), cause(k)]
            for k, ms in sorted(wrong.items(), key=lambda kv: -len(kv[1]))]
    table(doc, ["ไฟล์", "พฤติกรรมจริง", "ผลที่ได้", "โมเดลที่ผิด", "สาเหตุ"], rows,
          [3.1, 2.2, 2.0, 3.0, 4.3], size=11, left_cols=(0, 3, 4), keep=False)

    fig("ตัวอย่างกรณีที่ระบบจำแนกพฤติกรรมผิดบนชุด Holdout",
        "ตัวอย่างกรณีที่ระบบจำแนกผิดตามสาเหตุในตารางที่ 4." + str(T["err"]) + " แสดงใน{F} "
        "(ก) YOLO ตรวจพบกล่องพัสดุแต่ไม่พบบุคคลเนื่องจากภาพมีสัญญาณรบกวนจากการเพิ่มข้อมูล จึงไม่ได้ส่งภาพให้ Qwen3-VL "
        "(ข) บุคคลอยู่ในมุมมองด้านข้างของราวสะพานและตรวจพบด้วยค่าความเชื่อมั่นต่ำ ระบบจึงตัดสินด้วยกฎเป็นเดินผ่าน "
        "(ค) บุคคลเคลื่อนที่เร็วจนได้หมายเลขแทร็กใหม่ (ID3) และยังไม่มีแทร็กใดยาวพอจะเรียก Qwen3-VL "
        "(ง) Qwen3-VL ตีความบุคคลที่ยืนอยู่หน้าบ้านว่าเดินวนเวียน",
        [(RES / best / "holdout" / "parcel_foodbag_102_result.jpg", "(ก) parcel_foodbag_102 ({})".format(best)),
         (RES / best / "holdout" / "climb_098_snapshot.jpg", "(ข) climb_098 ({})".format(best)),
         (RES / "YOLO12l" / "holdout" / "jump_046_snapshot.jpg", "(ค) jump_046 (YOLO12l)"),
         (RES / best / "holdout" / "walk_468_snapshot.jpg", "(ง) walk_468 ({})".format(best))], "err_ex", width_cm=14.0, cols=2)

    # 4.13-4.14 เปรียบเทียบขนาดของ Qwen3-VL (8B กับ 4B) โดยใช้น้ำหนัก YOLO ชุดเดียวกัน
    S4 = {m: load(RES / "qwen3-vl-4b" / m / "summary.json") for m in MODELS}
    H4 = {m: load(RES / "qwen3-vl-4b" / m / "holdout" / "summary.json") for m in MODELS}
    h2(doc, "4.1.6  การเปรียบเทียบ Qwen3-VL ขนาด 8B และ 4B")
    cap("เปรียบเทียบผลการจำแนกพฤติกรรมระหว่าง Qwen3-VL ขนาด 8B และ 4B",
        f"ผลในตารางที่ 4.{T['beh']} ถึงตารางที่ 4.{T['err']} ใช้ qwen3-vl:8b-instruct เพื่อศึกษาผลของขนาดโมเดลภาษาและภาพ "
        "จึงทดสอบซ้ำด้วย qwen3-vl:4b-instruct โดยใช้น้ำหนัก YOLO ที่ฝึก 50 รอบชุดเดียวกัน รวมถึงกฎการตัดสิน คำสั่ง "
        "และชุดทดสอบเดียวกันทุกประการ ผลการจำแนกพฤติกรรมแสดงใน{T}", "q8v4")
    rows = []
    for m in MODELS:
        a8, a4, h8, h4 = S[m]["behavior_all"], S4[m]["behavior_all"], H[m]["behavior_all"], H4[m]["behavior_all"]
        rows.append([m, f3(a8["accuracy"]), f3(a4["accuracy"]), f3(h8["accuracy"]), f3(h4["accuracy"]),
                     f3(h8["macro_precision"]), f3(h4["macro_precision"]), f3(h8["macro_f1"]), f3(h4["macro_f1"])])
    table(doc, ["โมเดล", "ชุดเดิม Accuracy 8B", "ชุดเดิม Accuracy 4B", "Holdout Accuracy 8B", "Holdout Accuracy 4B",
                "Holdout Precision 8B", "Holdout Precision 4B", "Holdout F1 8B", "Holdout F1 4B"],
          rows, [2.2] + [1.55] * 8, size=12)
    note(doc, "หมายเหตุ  8B = qwen3-vl:8b-instruct, 4B = qwen3-vl:4b-instruct ผ่าน Ollama;  ชุดเดิม 23 รายการ, "
              "ชุด Holdout 42 รายการ;  Precision และ F1-score เป็นค่าเฉลี่ยแบบ Macro")

    cap("เปรียบเทียบความเร็วในการประมวลผลระหว่าง Qwen3-VL ขนาด 8B และ 4B บนชุด Holdout",
        "ความเร็วในการประมวลผลของระบบเมื่อใช้ Qwen3-VL ขนาด 8B และ 4B แสดงใน{T}", "q8v4s")
    rows = []
    for m in MODELS:
        h8, h4 = H[m], H4[m]
        rows.append([m, f"{h8['vlm_latency_mean_s']:.2f}", f"{h4['vlm_latency_mean_s']:.2f}",
                     f"{h8['video_e2e_fps_mean']:.2f}", f"{h4['video_e2e_fps_mean']:.2f}",
                     f"{1 / h8['image_e2e_fps_mean']:.2f}", f"{1 / h4['image_e2e_fps_mean']:.2f}"])
    table(doc, ["โมเดล", "Qwen3-VL 8B (วินาที/ครั้ง)", "Qwen3-VL 4B (วินาที/ครั้ง)", "วิดีโอ: FPS รวม 8B",
                "วิดีโอ: FPS รวม 4B", "ภาพนิ่ง 8B (วินาที/ภาพ)", "ภาพนิ่ง 4B (วินาที/ภาพ)"],
          rows, [2.2] + [2.07] * 6, size=12)
    note(doc, f"หมายเหตุ  วัดบน RTX 4070 12 GB ด้วยเงื่อนไขเดียวกับตารางที่ 4.{T['speed']}")

    discussion(doc, R, S, B, H, stats, best, S4, H4, T, F)
    summary(doc, R, H, H4, T, F)
    doc.save(OUT)
    print(f"saved {OUT}  tables: {n}  figures: {nf}  best={best}")


# ---------------------------------------------------------------- อภิปรายผล
def rng(vals, fmt="{:.3f}"):
    return fmt.format(min(vals)), fmt.format(max(vals))


def between(vals, fmt="{:.3f}"):
    """ช่วงค่า: "a ถึง b" หรือ "a ทุกรุ่น" เมื่อเท่ากัน"""
    lo, hi = rng(vals, fmt)
    return f"{lo} ทุกรุ่น" if lo == hi else f"{lo} ถึง {hi}"


def discussion(doc, R, S, B, H, stats, best, S4, H4, T, F):
    """เขียนอภิปรายผลจากตัวเลขจริงทั้งหมด (ไม่พิมพ์ตัวเลขเอง)"""
    def P(text):
        lead(doc, text)

    def head(text):
        h1(doc, "4.2  " + text)

    def sub(text):  # "1)  ชื่อ" -> หัวข้อรอง 4.2.1
        k, title = text.split(")", 1)
        h2(doc, f"4.2.{k}  {title.strip()}")

    n_tab = max(T.values())
    M = MODELS
    mp = {m: R[m]["test_map50_95"] for m in M}
    rank = sorted(M, key=lambda m: -mp[m])
    second = rank[1]
    fast = max(M, key=lambda m: R[m]["test_fps"])
    slow = min(M, key=lambda m: R[m]["test_fps"])
    long_ = max(M, key=lambda m: R[m]["train_seconds"])
    short = min(M, key=lambda m: R[m]["train_seconds"])
    others = [m for m in M if m != best]
    pc = {c: [R[m]["test_map50_95_per_class"][c] for m in M] for c in CLASSES}
    hdr = stats[0]
    inst = {r[0]: r for r in stats if r and r[0] in {"train", "val", "test"}}
    n_inst = {c: sum(int(inst[s][hdr.index(c)]) for s in ("train", "val", "test")) for c in CLASSES}
    hb = {m: H[m]["behavior_all"] for m in M}
    acc = {m: hb[m]["accuracy"] for m in M}
    top = [m for m in M if acc[m] == max(acc.values())]
    low = min(M, key=lambda m: acc[m])
    f1 = {c: [hb[m]["per_class"][c]["f1"] for m in M] for c in ["delivery", "passing", "fence_climbing", "face_covered"]}
    n_hold = hb[M[0]]["n"]
    perfect_before = [m for m in M if B[m]["behavior_all"]["accuracy"] == 1.0]
    p_after_1 = [m for m in M if S[m]["behavior_all"]["macro_precision"] == 1.0]
    vy = [H[m]["video_yolo_fps_mean"] for m in M]
    ve = [H[m]["video_e2e_fps_mean"] for m in M]
    ie = [H[m]["image_e2e_fps_mean"] for m in M]
    lat = [H[m]["vlm_latency_mean_s"] for m in M]
    no_person = sorted({Path(r["source"]).stem for m in M for r in H[m]["rows"] if r["pred_behavior"] == "no_person"})

    head("อภิปรายผล")
    lead(doc, f"จากผลการทดลองในตารางที่ 4.1 ถึงตารางที่ 4.{n_tab} และรูปที่ 4.1 ถึงรูปที่ 4.{max(F.values())} สามารถอภิปรายผลการดำเนินงานได้เป็น 7 ประเด็น ได้แก่ "
      "ประสิทธิภาพการตรวจจับวัตถุ ความแตกต่างระหว่างคลาส ประสิทธิภาพการจำแนกพฤติกรรม ผลของการปรับกฎและคำสั่ง "
      "ความเร็วในการประมวลผล ข้อผิดพลาดกับข้อจำกัดของการทดลอง และผลของขนาดโมเดล Qwen3-VL ดังนี้", indent=1.0)

    sub("1)  ประสิทธิภาพการตรวจจับวัตถุ")
    P(f"จากตารางที่ 4.{T['det']} โมเดลทั้ง 6 รุ่นให้ค่า mAP@50-95 บนชุดทดสอบอยู่ระหว่าง {min(mp.values()):.3f} ถึง {max(mp.values()):.3f} "
      f"โดย {best} ให้ค่าสูงที่สุดทั้ง mAP@50 ({R[best]['test_map50']:.3f}) mAP@50-95 ({mp[best]:.3f}) และค่าความไว (Recall) "
      f"({R[best]['test_recall']:.3f}) ซึ่งสูงกว่ารุ่นที่ดีรองลงมาคือ {second} ({mp[second]:.3f}) อยู่ {mp[best] - mp[second]:.3f} "
      f"ขณะที่รุ่นอื่นอีก 5 รุ่นมีค่า mAP@50-95 ใกล้เคียงกันมาก (ต่างกันไม่เกิน "
      f"{max(mp[m] for m in others) - min(mp[m] for m in others):.3f}) แสดงว่าการเปลี่ยนรุ่นของ YOLO ตั้งแต่ YOLOv8 ถึง YOLO12 "
      f"ภายใต้ชุดข้อมูลและค่าพารามิเตอร์เดียวกันไม่ได้ทำให้ความแม่นยำในการตรวจจับเพิ่มขึ้นอย่างมีนัยสำคัญ")
    P(f"ในด้านความเร็ว {fast} ตรวจจับได้เร็วที่สุด {R[fast]['test_fps']:.1f} ภาพต่อวินาที ส่วน {slow} ช้าที่สุด "
      f"{R[slow]['test_fps']:.1f} ภาพต่อวินาที และ {long_} ใช้เวลาฝึกนานที่สุด {R[long_]['train_seconds'] / 60:.1f} นาที "
      f"เทียบกับ {short} ที่ใช้เวลาน้อยที่สุด {R[short]['train_seconds'] / 60:.1f} นาที โดยไม่ได้ให้ความแม่นยำสูงกว่า "
      f"เมื่อพิจารณาทั้งความแม่นยำและความเร็วร่วมกัน {best} จึงเหมาะสมที่สุดสำหรับใช้เป็นโมเดลตรวจจับวัตถุของระบบ "
      f"นอกจากนี้ทุกรุ่นมีค่าความไว ({min(R[m]['test_recall'] for m in M):.3f} ถึง {max(R[m]['test_recall'] for m in M):.3f}) "
      f"ต่ำกว่าค่าความแม่นยำ ({min(R[m]['test_precision'] for m in M):.3f} ถึง {max(R[m]['test_precision'] for m in M):.3f}) "
      f"หมายความว่าข้อผิดพลาดส่วนใหญ่เกิดจากการตรวจไม่พบวัตถุมากกว่าการตรวจจับผิดคลาส")

    sub("2)  ความแตกต่างของประสิทธิภาพระหว่างคลาส")
    P(f"จากตารางที่ 4.{T['cls']} และรูปที่ 4.{F['pr']} คลาสใบหน้าถูกปิดบังมีค่า mAP@50-95 ต่ำที่สุด ({rng(pc['masked_face'])[0]} ถึง {rng(pc['masked_face'])[1]}) "
      f"รองลงมาคือคลาสพัสดุหรือถุงอาหาร ({rng(pc['parcel_foodbag'])[0]} ถึง {rng(pc['parcel_foodbag'])[1]}) ในขณะที่คลาสบุคคล "
      f"({rng(pc['person'])[0]} ถึง {rng(pc['person'])[1]}) และรถจักรยานยนต์ ({rng(pc['motorcycle'])[0]} ถึง {rng(pc['motorcycle'])[1]}) "
      f"มีค่าสูงกว่า ซึ่งสอดคล้องกับจำนวนวัตถุในตารางที่ 4.2 ที่คลาสใบหน้าถูกปิดบังมีเพียง {n_inst['masked_face']:,} วัตถุ "
      f"และคลาสพัสดุหรือถุงอาหารมีเพียง {n_inst['parcel_foodbag']:,} วัตถุ เทียบกับคลาสบุคคล {n_inst['person']:,} วัตถุ "
      f"อีกปัจจัยหนึ่งคือกรอบวัตถุของคลาสหมวกนิรภัย ใบหน้าถูกปิดบัง และพัสดุหรือถุงอาหาร สร้างขึ้นโดยอัตโนมัติด้วย Qwen3-VL "
      f"และยังไม่ได้ตรวจทานโดยผู้จัดทำ ความคลาดเคลื่อนของกรอบจึงส่งผลต่อทั้งการฝึกและการประเมิน ทั้งนี้ {best} "
      f"ตรวจจับคลาสพัสดุหรือถุงอาหารได้ดีกว่ารุ่นอื่นชัดเจน ({R[best]['test_map50_95_per_class']['parcel_foodbag']:.3f} "
      f"เทียบกับไม่เกิน {max(R[m]['test_map50_95_per_class']['parcel_foodbag'] for m in others):.3f})")
    P(f"เมื่อพิจารณาเมทริกซ์ความสับสนในรูปที่ 4.{F['cm']} คลาสใบหน้าถูกปิดบังสับสนกับคลาสหมวกนิรภัยมากกว่าคู่คลาสอื่น "
      f"เนื่องจากหมวกนิรภัยแบบเต็มใบปิดใบหน้าบางส่วน และกรอบของทั้งสองคลาสอยู่บริเวณศีรษะเดียวกัน "
      f"ความสับสนนี้ไม่กระทบผลการจำแนกพฤติกรรมมากนัก เพราะระบบนำทั้งสองคลาสไปพิจารณาร่วมกับวัตถุประกอบอื่น "
      f"และให้ Qwen3-VL ตัดสินจากภาพอีกครั้ง ส่วนกรอบที่ตรวจพบผิดบนพื้นหลังซึ่งส่วนใหญ่เป็นคลาสบุคคล "
      f"อาจทำให้ระบบเรียกใช้ Qwen3-VL โดยไม่จำเป็น แต่ Qwen3-VL ยังช่วยกรองกรณีดังกล่าวได้ในขั้นตอนถัดไป")

    sub("3)  ประสิทธิภาพการจำแนกพฤติกรรม")
    P(f"จากตารางที่ 4.{T['beh']} เมื่อทดสอบบนชุด Holdout จำนวน {n_hold} รายการ ระบบที่ใช้ YOLO ทุกรุ่นร่วมกับ Qwen3-VL มีค่าความถูกต้อง "
      f"{rng(acc.values())[0]} ถึง {rng(acc.values())[1]} และค่าความแม่นยำเฉลี่ย "
      f"{rng([hb[m]['macro_precision'] for m in M])[0]} ถึง {rng([hb[m]['macro_precision'] for m in M])[1]} ซึ่งผ่านเกณฑ์ร้อยละ 80 "
      f"ตามขอบเขตของโครงงานทุกรุ่น และจัดระดับเหตุการณ์ได้ถูกต้อง "
      f"{rng([hb[m]['level_accuracy'] for m in M])[0]} ถึง {rng([hb[m]['level_accuracy'] for m in M])[1]} "
      f"ค่าความแม่นยำที่สูงกว่าค่าความไวแสดงว่าเมื่อระบบตัดสินว่าเป็นพฤติกรรมใด ผลมักถูกต้อง "
      f"แต่ยังมีบางเหตุการณ์ที่ระบบตรวจไม่พบหรือตัดสินไม่ได้")
    P(f"ผลการจำแนกพฤติกรรมไม่ได้เรียงตามความแม่นยำในการตรวจจับวัตถุ โดย {', '.join(top)} ได้ค่าความถูกต้องสูงสุดเท่ากัน "
      f"({max(acc.values()):.3f}) ในขณะที่ {best} ซึ่งตรวจจับวัตถุได้ดีที่สุดได้ {acc[best]:.3f} สาเหตุคือการจำแนกพฤติกรรมส่วนใหญ่ "
      f"ตัดสินโดย Qwen3-VL ส่วน YOLO ทำหน้าที่ระบุตำแหน่งบุคคลและวัตถุประกอบ ประกอบกับชุดทดสอบมีขนาดเล็ก การจำแนกผิดเพียง "
      f"1 รายการทำให้ค่าความถูกต้องเปลี่ยนไปถึง {1 / n_hold:.3f} ความแตกต่างระหว่างรุ่นในตารางที่ 4.{T['beh']} "
      f"จึงไม่เพียงพอที่จะสรุปว่ารุ่นใดจำแนกพฤติกรรมได้ดีกว่ากันอย่างแท้จริง")
    P(f"เมื่อพิจารณารายพฤติกรรมในตารางที่ 4.{T['f1']} และตารางที่ 4.{T['cmb']} พฤติกรรมสวมหมวกนิรภัยหรือปิดบังใบหน้าได้ค่า F1-score "
      f"{between(f1['face_covered'])} ซึ่งสูงที่สุด เนื่องจากลักษณะการปิดบังใบหน้ามองเห็นได้ชัดจากภาพนิ่ง "
      f"พฤติกรรมเดินผ่านได้ {between(f1['passing'])} พฤติกรรมปีนรั้วหรือข้ามแนวรั้วได้ "
      f"{between(f1['fence_climbing'])} และพฤติกรรมส่งพัสดุหรืออาหารได้ต่ำที่สุด "
      f"{between(f1['delivery'])} ซึ่งความผิดพลาดของพฤติกรรมส่งพัสดุทั้งหมดเกิดจาก YOLO ตรวจไม่พบบุคคล"
      f"ในภาพ จึงไม่มีการส่งภาพให้ Qwen3-VL วิเคราะห์ แสดงว่าความผิดพลาดของขั้นตอนตรวจจับส่งผลต่อเนื่องไปยังขั้นตอนจำแนกพฤติกรรมโดยตรง")
    hr = H[best]["rows"]
    lv_ok = sum(r["gt_level"] == r["pred_level"] for r in hr)
    miss_i = sum(r["gt_level"] == "intruder" and r["pred_level"] != "intruder" for r in hr)
    P(f"ในด้านระดับเหตุการณ์ซึ่งเป็นผลที่ใช้สั่งงานการแจ้งเตือน จากตารางที่ 4.{T['cml']} ระบบที่ใช้ {best} จัดระดับถูก "
      f"{lv_ok} จาก {len(hr)} รายการ แม้พฤติกรรมส่งพัสดุบางรายการจะจำแนกผิดเป็นไม่พบบุคคล แต่ระดับเหตุการณ์ยังเป็นปกติตรงกับคำตอบจริง "
      f"ข้อผิดพลาดที่สำคัญต่อการใช้งานจึงเหลือเพียงกรณีผู้บุกรุกที่ถูกจัดเป็นระดับต่ำกว่าจริง ({miss_i} รายการ) "
      f"ซึ่งทำให้ระบบไม่แจ้งเตือนเมื่อเกิดเหตุจริง และควรลดลงด้วยการปรับปรุงขั้นตอนตรวจจับและติดตามบุคคล")

    sub("4)  ผลของการปรับกฎการตัดสินและคำสั่งของ Qwen3-VL")
    P(f"จากตารางที่ 4.{T['fix']} หลังปรับกฎการตัดสินและคำสั่งของ Qwen3-VL โดยไม่ได้ฝึกโมเดล YOLO ใหม่ ค่าความแม่นยำบนชุดทดสอบเดิม"
      f"เพิ่มขึ้นเป็น 1.000 จำนวน {len(p_after_1)} รุ่น และไม่มีรุ่นใดมีค่าความถูกต้องลดลง การปรับคำสั่งให้ Qwen3-VL "
      f"ตัดสินจากลักษณะของบุคคลได้แม้ไม่ปรากฏรั้วหรือตัวบ้านในภาพ ทำให้ภาพนิ่งที่เดิมถูกตัดสินด้วยกฎเปลี่ยนมาตัดสินด้วย Qwen3-VL "
      f"แสดงว่าความถูกต้องของระบบขึ้นอยู่กับการออกแบบคำสั่ง (Prompt Design) อย่างมีนัยสำคัญ อย่างไรก็ตามการปรับดังกล่าวทำโดย"
      f"พิจารณาจากชุดทดสอบเดิม ผลของชุดเดิมหลังปรับจึงอาจสูงกว่าความเป็นจริง ดังเห็นได้จาก "
      f"{', '.join(perfect_before) if perfect_before else '-'} ที่มีค่าความถูกต้อง 1.000 บนชุดเดิม แต่ได้เพียง "
      f"{min(acc[m] for m in perfect_before) if perfect_before else 0:.3f} บนชุด Holdout "
      f"การสรุปประสิทธิภาพของระบบจึงใช้ผลจากชุด Holdout เป็นหลัก")

    sub("5)  ความเร็วในการประมวลผล")
    P(f"จากตารางที่ 4.{T['det']} และตารางที่ 4.{T['speed']} YOLO เพียงอย่างเดียวประมวลผลภาพทดสอบได้ "
      f"{min(R[m]['test_fps'] for m in M):.1f} ถึง {max(R[m]['test_fps'] for m in M):.1f} ภาพต่อวินาที "
      f"และเมื่อรวมการติดตามวัตถุด้วย ByteTrack บนวิดีโอได้ {rng(vy, '{:.1f}')[0]} ถึง {rng(vy, '{:.1f}')[1]} เฟรมต่อวินาที "
      f"แต่เมื่อรวมการเรียก Qwen3-VL ความเร็วลดลงเหลือ {rng(ve, '{:.2f}')[0]} ถึง {rng(ve, '{:.2f}')[1]} เฟรมต่อวินาทีสำหรับวิดีโอ "
      f"และ {rng(ie)[0]} ถึง {rng(ie)[1]} ภาพต่อวินาทีสำหรับภาพนิ่ง (ประมาณ {1 / max(ie):.1f} ถึง {1 / min(ie):.1f} วินาทีต่อภาพ) "
      f"เนื่องจาก Qwen3-VL ใช้เวลาเฉลี่ย {rng(lat, '{:.2f}')[0]} ถึง {rng(lat, '{:.2f}')[1]} วินาทีต่อครั้ง "
      f"Qwen3-VL จึงเป็นคอขวดหลักของระบบ ไม่ใช่ YOLO ความแตกต่างของความเร็วระหว่างรุ่นของ YOLO จึงแทบไม่มีผลต่อความเร็วโดยรวม "
      f"การออกแบบให้เรียก Qwen3-VL เฉพาะบุคคล 2 คนที่ใหญ่ที่สุดทุก 2 วินาทีช่วยลดภาระได้ระดับหนึ่ง แต่หากต้องการแสดงผลแบบ"
      f"เวลาจริง (Real Time) ควรแยกการทำงานของ Qwen3-VL ออกจากการตรวจจับและติดตามวัตถุให้ทำงานแบบไม่รอกัน (Asynchronous) "
      f"โดยให้ YOLO และ ByteTrack แสดงผลกรอบวัตถุต่อเนื่อง แล้วปรับระดับเหตุการณ์เมื่อได้ผลจาก Qwen3-VL")

    sub("6)  ข้อผิดพลาดและข้อจำกัดของการทดลอง")
    P(f"จากตารางที่ 4.{T['err']} และรูปที่ 4.{F['err_ex']} ข้อผิดพลาดบนชุด Holdout แบ่งได้เป็น 3 กลุ่ม กลุ่มแรกคือ YOLO ตรวจไม่พบบุคคลหรือพบเพียงบางเฟรม "
      f"({', '.join(no_person)}) ซึ่งเป็นภาพหรือวิดีโอที่บุคคลมีขนาดเล็ก อยู่ในที่มืด หรือมีสัญญาณรบกวนจากการเพิ่มข้อมูล "
      f"(Data Augmentation) กลุ่มที่สองคือบุคคลเคลื่อนที่เร็วจนตัวติดตามวัตถุกำหนดหมายเลขใหม่หลายครั้ง (ID Switch) "
      f"เช่น คลิป jump_046 ซึ่งในรุ่นที่จำแนกผิด บุคคลเดียวถูกแยกเป็น 3 ถึง 4 แทร็ก ทำให้ไม่มีแทร็กใดมีจำนวนเฟรมถึงเกณฑ์"
      f"ที่จะเรียก Qwen3-VL ระบบจึงตัดสินด้วยกฎและได้ผลเป็นเดินผ่าน กลุ่มที่สามคือ Qwen3-VL ตีความต่างจากคำตอบจริง เช่น คลิป walk_340 ที่บุคคลสวมเสื้อกั๊กและหมวกแก๊ป"
      f"ถูกตีความเป็นพนักงานส่งของ และคลิป walk_468 ที่บุคคลเดินอยู่ในลานหน้าบ้านถูกตีความเป็นเดินวนเวียน "
      f"ซึ่งเป็นกรณีที่ตัดสินได้ยากแม้โดยมนุษย์เมื่อไม่ทราบขอบเขตของพื้นที่")
    P("การทดลองนี้มีข้อจำกัดที่ควรพิจารณาร่วมด้วย ได้แก่ ชุดทดสอบพฤติกรรมมีขนาดเล็ก วิดีโอจาก HMDB51 ไม่ได้ถ่ายจากกล้อง"
      "วงจรปิดหน้าบ้านจริง คลิปปีนหรือข้ามรั้วบางส่วนเป็นการกระโดดข้ามกำแพงแบบปาร์กัวร์ ไม่มีวิดีโอทดสอบพฤติกรรมเดินวนเวียน "
      "พฤติกรรมส่งพัสดุและปิดบังใบหน้าทดสอบด้วยภาพนิ่งเท่านั้น และ YOLO กับ Qwen3-VL ใช้หน่วยประมวลผลกราฟิกตัวเดียวกัน"
      "ระหว่างวัดความเร็ว ผลการทดลองจึงแสดงความเป็นไปได้ของแนวทางการใช้ YOLO ร่วมกับ Qwen3-VL ได้ดี "
      "แต่ควรทดสอบเพิ่มเติมกับวิดีโอจากกล้องวงจรปิดในสภาพการใช้งานจริงก่อนนำไปใช้งาน")

    # ---- 7) ขนาดของ Qwen3-VL
    t1, t2 = T["q8v4"], T["q8v4s"]
    a8 = {m: H[m]["behavior_all"]["accuracy"] for m in M}
    a4 = {m: H4[m]["behavior_all"]["accuracy"] for m in M}
    p4 = [H4[m]["behavior_all"]["macro_precision"] for m in M]
    o8 = {m: S[m]["behavior_all"]["accuracy"] for m in M}
    o4 = {m: S4[m]["behavior_all"]["accuracy"] for m in M}
    mean8, mean4 = sum(a8.values()) / len(M), sum(a4.values()) / len(M)
    better = [m for m in M if a4[m] > a8[m] + 1e-9]
    equal = [m for m in M if abs(a4[m] - a8[m]) < 1e-9]
    worse = [m for m in M if a4[m] < a8[m] - 1e-9]
    l8 = [H[m]["vlm_latency_mean_s"] for m in M]
    l4 = [H4[m]["vlm_latency_mean_s"] for m in M]
    v8 = [H[m]["video_e2e_fps_mean"] for m in M]
    v4 = [H4[m]["video_e2e_fps_mean"] for m in M]
    red = (1 - (sum(l4) / len(M)) / (sum(l8) / len(M))) * 100
    best4 = [m for m in M if a4[m] == max(a4.values())]
    dmax = max(abs(sum(r["correct"] for r in H[m]["rows"]) - sum(r["correct"] for r in H4[m]["rows"])) for m in M)
    pass4 = all(a4[m] >= 0.8 for m in M) and min(p4) >= 0.8
    sub("7)  ผลของขนาดโมเดล Qwen3-VL (8B และ 4B)")

    def th(xs):
        return xs[0] if len(xs) == 1 else " ".join(xs[:-1]) + " และ " + xs[-1]

    cmp_ = []
    if better:
        cmp_.append(f"{th(better)} ได้ผลดีขึ้นเมื่อใช้ 4B")
    if equal:
        cmp_.append(f"{th(equal)} ได้ผลเท่าเดิม")
    if worse:
        cmp_.append(("ส่วน " if cmp_ else "") + f"{th(worse)} ได้ผลลดลง")
    best4 = [th(best4)]
    P(f"จากตารางที่ 4.{t1} เมื่อเปลี่ยนจาก qwen3-vl:8b-instruct เป็น qwen3-vl:4b-instruct โดยใช้น้ำหนัก YOLO ชุดเดียวกัน "
      f"ค่าความถูกต้องบนชุด Holdout เปลี่ยนจาก {between(list(a8.values()))} (เฉลี่ย {mean8:.3f}) เป็น "
      f"{between(list(a4.values()))} (เฉลี่ย {mean4:.3f}) โดย {' '.join(cmp_)} "
      f"และบนชุดทดสอบเดิมได้ {between(list(o4.values()))} เทียบกับ {between(list(o8.values()))} ของขนาด 8B "
      f"ผลต่างของแต่ละรุ่นมีขนาดไม่เกิน {dmax} รายการ ({dmax / n_hold:.3f}) ซึ่งอยู่ในช่วงความแปรปรวน"
      f"ของชุดทดสอบขนาดเล็ก "
      + (f"ทั้งนี้ระบบที่ใช้ขนาด 4B ยังผ่านเกณฑ์ค่าความถูกต้องและค่าความแม่นยำไม่ต่ำกว่าร้อยละ 80 ทุกรุ่น "
         f"(ค่าความแม่นยำ {between(p4)}) " if pass4 else "ทั้งนี้ระบบที่ใช้ขนาด 4B มีบางรุ่นต่ำกว่าเกณฑ์ร้อยละ 80 ")
      + f"และเมื่อใช้ร่วมกับขนาด 4B {', '.join(best4)} ให้ค่าความถูกต้องบนชุด Holdout สูงสุดที่ {max(a4.values()):.3f}")
    P(f"ในด้านความเร็ว จากตารางที่ 4.{t2} Qwen3-VL ขนาด 4B ใช้เวลาเฉลี่ย {rng(l4, '{:.2f}')[0]} ถึง {rng(l4, '{:.2f}')[1]} "
      f"วินาทีต่อครั้ง เทียบกับ {rng(l8, '{:.2f}')[0]} ถึง {rng(l8, '{:.2f}')[1]} วินาทีของขนาด 8B หรือลดลงประมาณร้อยละ "
      f"{red:.0f} ทำให้ความเร็วโดยรวมของวิดีโอเพิ่มจาก {rng(v8, '{:.2f}')[0]} ถึง {rng(v8, '{:.2f}')[1]} เป็น "
      f"{rng(v4, '{:.2f}')[0]} ถึง {rng(v4, '{:.2f}')[1]} เฟรมต่อวินาที อีกทั้งขนาด 4B ใช้หน่วยความจำกราฟิกน้อยกว่า "
      f"(ไฟล์โมเดลประมาณ 3.3 GB เทียบกับ 6.2 GB) จึงเหลือหน่วยความจำให้ YOLO มากขึ้นเมื่อทำงานบน GPU เดียวกัน "
      f"เมื่อพิจารณาความถูกต้องที่ใกล้เคียงกันร่วมกับความเร็วที่สูงกว่า Qwen3-VL ขนาด 4B จึงเป็นทางเลือกที่เหมาะสม"
      f"สำหรับฮาร์ดแวร์ที่มีทรัพยากรจำกัด ส่วนขนาด 8B เหมาะเมื่อให้ความสำคัญกับความถูกต้องและมีทรัพยากรเพียงพอ")


# ---------------------------------------------------------------- สรุปผลเทียบวัตถุประสงค์
PENDING = "[รอผลการทดสอบ]"


def summary(doc, R, H, H4, T, F):
    """4.3 ตารางสรุปผลเทียบวัตถุประสงค์และเกณฑ์ในบทที่ 1; ข้อที่ยังไม่มีผลทดสอบใส่ PENDING ไว้ให้เติม"""
    M = MODELS
    best = max(M, key=lambda m: R[m]["test_map50_95"])
    acc = [H[m]["behavior_all"]["accuracy"] for m in M]
    prc = [H[m]["behavior_all"]["macro_precision"] for m in M]
    acc4 = [H4[m]["behavior_all"]["accuracy"] for m in M]
    prc4 = [H4[m]["behavior_all"]["macro_precision"] for m in M]
    vy = [H[m]["video_yolo_fps_mean"] for m in M]
    fps = [R[m]["test_fps"] for m in M]
    ok = min(acc + prc + acc4 + prc4) >= 0.8
    h1(doc, "4.3  สรุปผลการดำเนินงานเทียบกับวัตถุประสงค์")
    lead(doc, "ผลการดำเนินงานเมื่อเทียบกับวัตถุประสงค์และเกณฑ์การประเมินที่กำหนดไว้ในบทที่ 1 สรุปได้ดังตารางที่ "
              f"4.{max(T.values()) + 1}", indent=1.0)
    n = max(T.values()) + 1
    caption(doc, n, "สรุปผลการดำเนินงานเทียบกับวัตถุประสงค์และเกณฑ์การประเมินของโครงงาน")
    rows = [
        ["1.2.1 ตรวจจับและติดตามบุคคลแบบเวลาจริงด้วย YOLO ร่วมกับการติดตามวัตถุ",
         f"YOLO ตรวจจับได้ {min(fps):.1f} ถึง {max(fps):.1f} ภาพต่อวินาที และ YOLO ร่วมกับ ByteTrack บนวิดีโอได้ "
         f"{min(vy):.1f} ถึง {max(vy):.1f} เฟรมต่อวินาที (ตารางที่ 4.{T['det']} และ 4.{T['speed']})", "บรรลุ"],
        ["1.3.4 (2) ประเมินประสิทธิภาพการติดตามวัตถุด้วย ByteTrack",
         f"{PENDING} ยังไม่ได้วัดค่าตัวชี้วัดการติดตามวัตถุ (เช่น MOTA, IDF1 และจำนวน ID Switch)", "ยังไม่บรรลุ"],
        ["1.2.2 จำแนกพฤติกรรม 4 รูปแบบด้วย YOLO ร่วมกับ VLM",
         f"จำแนกได้ทั้ง 4 รูปแบบ ค่าความถูกต้องบนชุด Holdout {min(acc):.3f} ถึง {max(acc):.3f} (ตารางที่ 4.{T['beh']}) "
         "แต่ยังไม่มีวิดีโอทดสอบพฤติกรรมเดินวนเวียน", "บรรลุบางส่วน"],
        ["1.3.4 (3) ค่าเฉลี่ยความถูกต้องและความแม่นยำไม่น้อยกว่าร้อยละ 80",
         f"Qwen3-VL 8B: Accuracy {min(acc):.3f} ถึง {max(acc):.3f}, Precision {min(prc):.3f} ถึง {max(prc):.3f}; "
         f"Qwen3-VL 4B: Accuracy {min(acc4):.3f} ถึง {max(acc4):.3f}, Precision {min(prc4):.3f} ถึง {max(prc4):.3f}",
         "ผ่านเกณฑ์ทุกรุ่น" if ok else "ไม่ผ่านบางรุ่น"],
        ["1.3.4 (1) เปรียบเทียบ YOLO 6 รุ่นด้วย Precision, Recall, mAP และ FPS",
         f"{best} ให้ค่า mAP@50-95 สูงสุด ({R[best]['test_map50_95']:.3f}) "
         + (f"และเร็วที่สุด ({R[best]['test_fps']:.1f} ภาพต่อวินาที) " if R[best]["test_fps"] == max(fps) else "")
         + f"(ตารางที่ 4.{T['det']})", "บรรลุ"],
        ["1.2.3 เปิดไฟและไซเรนเตือนภัยอัตโนมัติตามโหมดการทำงาน",
         f"{PENDING} ผลการทดสอบสั่งงานไฟ LED ไซเรนในตัวกล้อง และไซเรนภายนอก รวมถึงเวลาตอบสนองและการหน่วงเวลา 30 วินาที",
         "ยังไม่บรรลุ"],
        ["1.2.4 แจ้งเตือนผ่านแอปพลิเคชันไลน์และเว็บแดชบอร์ด",
         f"{PENDING} ผลการทดสอบการแจ้งเตือนพร้อมภาพและวิดีโอ เวลาที่ใช้ส่ง และภาพหน้าจอเว็บแดชบอร์ด", "ยังไม่บรรลุ"],
        ["1.3.3 (3) ทดสอบกับวิดีโอสถานการณ์จำลองจากกล้องในพื้นที่ใช้งานจริง",
         f"{PENDING} ปัจจุบันทดสอบด้วยวิดีโอจาก HMDB51 และภาพนิ่งจากชุดทดสอบแทน", "ยังไม่บรรลุ"],
    ]
    table(doc, ["วัตถุประสงค์/เกณฑ์ (บทที่ 1)", "ผลที่ได้", "สถานะ"], rows, [4.8, 7.0, 2.8],
          size=12, left_cols=(0, 1), keep=False)
    lead(doc, f"จากตารางที่ 4.{n} ระบบบรรลุวัตถุประสงค์ด้านการตรวจจับวัตถุ การเปรียบเทียบ YOLO ทั้ง 6 รุ่น "
              "และการจำแนกพฤติกรรมด้วย YOLO ร่วมกับ Qwen3-VL ซึ่งผ่านเกณฑ์ค่าความถูกต้องและค่าความแม่นยำไม่น้อยกว่าร้อยละ 80 "
              f"ส่วนรายการที่ระบุว่า {PENDING} ต้องเพิ่มผลการทดสอบก่อนสรุปผลในบทที่ 5")


if __name__ == "__main__":
    main()
