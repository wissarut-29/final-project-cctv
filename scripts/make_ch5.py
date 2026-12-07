"""
สร้างบทที่ 5 สรุปและข้อเสนอแนะ (.docx) ตามรูปแบบปริญญานิพนธ์ มทร.ธัญบุรี (คู่มือ พ.ศ. 2560)
ตัวเลขทั้งหมดดึงจาก runs/compare/*/results.json และ results/(qwen3-vl-4b/)*/(holdout/)summary.json
ส่วนที่ยังไม่มีผลการทดลอง จะเว้นเป็นข้อความไฮไลต์สีเหลือง [รอเติม: ...] ให้ผู้จัดทำเติมเอง

    python scripts/make_ch5.py
ผลลัพธ์: บทที่5_สรุปและข้อเสนอแนะ.docx (โฟลเดอร์โปรเจกต์)
"""
import csv
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.shared import Cm

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_ch4_tables import (BODY_PT, MODELS, RES, ROOT, RUNS, load, page_number, para,  # noqa: E402
                             set_font, setup, table)

OUT = ROOT / "บทที่5_สรุปและข้อเสนอแนะ.docx"


def f3(x):
    return f"{x:.3f}"


def rng(vals, fmt="{:.3f}"):
    lo, hi = fmt.format(min(vals)), fmt.format(max(vals))
    return f"{lo} ทุกรุ่น" if lo == hi else f"{lo} ถึง {hi}"


def mean(v):
    v = list(v)
    return sum(v) / len(v)


def th(xs):
    return xs[0] if len(xs) == 1 else " ".join(xs[:-1]) + " และ " + xs[-1]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    R = {m: load(RUNS / m / "results.json") for m in MODELS}
    H8 = {m: load(RES / m / "holdout" / "summary.json") for m in MODELS}
    S8 = {m: load(RES / m / "summary.json") for m in MODELS}
    H4 = {m: load(RES / "qwen3-vl-4b" / m / "holdout" / "summary.json") for m in MODELS}
    S4 = {m: load(RES / "qwen3-vl-4b" / m / "summary.json") for m in MODELS}
    stats = list(csv.reader((ROOT / "data" / "dataset" / "stats.csv").open(encoding="utf-8-sig")))
    n_split = {r[0]: int(r[1]) for r in stats[1:4]}
    n_total = sum(n_split.values())

    doc = Document()
    setup(doc)
    page_number(doc)
    doc.sections[0].different_first_page_header_footer = True  # หน้าแรกของบทไม่พิมพ์เลขหน้า (คู่มือ น.8)

    J = WD_ALIGN_PARAGRAPH.THAI_JUSTIFY

    def P(text, indent=1.0):
        return para(doc, text, align=J, indent_cm=indent)

    def todo(text, indent=1.0):
        p = doc.add_paragraph()
        p.alignment = J
        p.paragraph_format.first_line_indent = Cm(indent)
        r = p.add_run(f"[รอเติม: {text}]")
        set_font(r, BODY_PT)
        r.font.highlight_color = WD_COLOR_INDEX.YELLOW
        return p

    def _head(text, num_at):  # เลขหัวข้ออยู่ที่ num_at ซม. ชื่อหัวข้ออยู่ถัดไป 1 ซม. (คู่มือ น.10)
        num, title = text.split("  ", 1)
        p = para(doc, f"{num}\t{title}", bold=True, align=WD_ALIGN_PARAGRAPH.LEFT)
        p.paragraph_format.left_indent = Cm(num_at + 1.0)
        p.paragraph_format.first_line_indent = Cm(-1.0)
        p.paragraph_format.keep_with_next = True

    def H1(text):  # หัวข้อสำคัญ 5.x
        doc.add_paragraph()
        _head(text, 0.0)

    def H2(text):  # หัวข้อรอง 5.x.y
        _head(text, 1.0)

    def item(num, text):  # ข้อย่อยระดับหัวข้อรอง: เลข 5.x.y ที่ 1 ซม. ข้อความถัดไปที่ 2 ซม. (แบบเดียวกับบทที่ 4)
        p = para(doc, f"{num}\t{text}", align=J)
        p.paragraph_format.left_indent = Cm(2.0)
        p.paragraph_format.first_line_indent = Cm(-1.0)
        return p

    # ------------------------------------------------------------ ค่าที่ใช้
    mp = {m: R[m]["test_map50_95"] for m in MODELS}
    best = max(MODELS, key=lambda m: mp[m])
    a8 = {m: H8[m]["behavior_all"]["accuracy"] for m in MODELS}
    a4 = {m: H4[m]["behavior_all"]["accuracy"] for m in MODELS}
    p8 = [H8[m]["behavior_all"]["macro_precision"] for m in MODELS]
    p4 = [H4[m]["behavior_all"]["macro_precision"] for m in MODELS]
    f8 = [H8[m]["behavior_all"]["macro_f1"] for m in MODELS]
    f4 = [H4[m]["behavior_all"]["macro_f1"] for m in MODELS]
    lv8 = [H8[m]["behavior_all"]["level_accuracy"] for m in MODELS]
    lv4 = [H4[m]["behavior_all"]["level_accuracy"] for m in MODELS]
    l8 = [H8[m]["vlm_latency_mean_s"] for m in MODELS]
    l4 = [H4[m]["vlm_latency_mean_s"] for m in MODELS]
    v8 = [H8[m]["video_e2e_fps_mean"] for m in MODELS]
    v4 = [H4[m]["video_e2e_fps_mean"] for m in MODELS]
    i8 = [1 / H8[m]["image_e2e_fps_mean"] for m in MODELS]
    i4 = [1 / H4[m]["image_e2e_fps_mean"] for m in MODELS]
    vy = [H8[m]["video_yolo_fps_mean"] for m in MODELS]
    n_hold = H8[MODELS[0]]["behavior_all"]["n"]
    pass8 = all(a >= 0.8 for a in a8.values()) and min(p8) >= 0.8
    pass4 = all(a >= 0.8 for a in a4.values()) and min(p4) >= 0.8
    best4 = [m for m in MODELS if a4[m] == max(a4.values())]
    best8 = [m for m in MODELS if a8[m] == max(a8.values())]
    red = (1 - mean(l4) / mean(l8)) * 100
    def err_by(H):  # จำนวนรายการที่ผิด แยกสาเหตุ: ขั้นตรวจจับ/ติดตาม (ไม่พบคน หรือตัดสินด้วยกฎ) กับ Qwen3-VL
        det = vlm = 0
        for m in MODELS:
            for r in H[m]["rows"]:
                if not r["correct"]:
                    if r["decided_by"] == "VLM" and r["pred_behavior"] != "no_person":
                        vlm += 1
                    else:
                        det += 1
        return det, vlm

    e8, e4 = err_by(H8), err_by(H4)
    dmax = max(abs(sum(r["correct"] for r in H8[m]["rows"]) - sum(r["correct"] for r in H4[m]["rows"]))
               for m in MODELS)

    # ------------------------------------------------------------ หัวบท
    for t in ("บทที่ 5", "สรุปและข้อเสนอแนะ"):
        p = para(doc, t, bold=True, align=WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_paragraph()
    P("บทนี้สรุปผลการดำเนินงานของระบบตรวจจับผู้บุกรุกด้วยปัญญาประดิษฐ์จากผลการทดลองในบทที่ 4 "
      "ประกอบด้วยผลการตรวจจับวัตถุด้วย YOLO ทั้ง 6 รุ่น ผลการจำแนกพฤติกรรมด้วย YOLO ร่วมกับแบบจำลองภาษาภาพ "
      "Qwen3-VL ผลการเปรียบเทียบ Qwen3-VL ขนาด 8B และ 4B และความเร็วในการประมวลผล จากนั้นกล่าวถึงข้อจำกัด"
      "ของการทดลองและข้อเสนอแนะสำหรับการพัฒนาต่อไป")

    # ------------------------------------------------------------ 5.1
    H1("5.1  สรุปผลการดำเนินงาน")
    P(f"ผลการทดลองในบทที่ 4 ครอบคลุมวัตถุประสงค์ข้อ 1.2.1 ในส่วนการตรวจจับและติดตามบุคคล ข้อ 1.2.2 ในส่วนการจำแนก"
      f"พฤติกรรมด้วยแบบจำลองภาษาภาพ ข้อ 1.2.4 ในส่วนการจัดเตรียมชุดข้อมูล และข้อ 1.2.6 ในด้านความแม่นยำและความเร็ว "
      f"โดยสรุปผลได้ดังนี้")

    H2("5.1.1  การตรวจจับวัตถุด้วย YOLO")
    P(f"คณะผู้จัดทำจัดเตรียมชุดข้อมูล {n_total:,} ภาพ 5 คลาส ได้แก่ บุคคล หมวกนิรภัย ใบหน้าถูกปิดบัง "
      f"พัสดุหรือถุงอาหาร และรถจักรยานยนต์ แบ่งเป็นชุดฝึก ชุดตรวจสอบ และชุดทดสอบในสัดส่วนร้อยละ 70 : 15 : 15 "
      f"แล้วฝึก YOLO ขนาด L จำนวน 6 รุ่น รุ่นละ {R[MODELS[0]]['epochs']} รอบด้วยค่าพารามิเตอร์ชุดเดียวกัน "
      f"ผลบนชุดทดสอบ {n_split.get('test', 0):,} ภาพ พบว่าทุกรุ่นมีค่า mAP@50-95 อยู่ระหว่าง {rng(mp.values())} "
      f"โดย {best} ให้ค่าสูงที่สุดทั้ง mAP@50 ({f3(R[best]['test_map50'])}) และ mAP@50-95 ({f3(mp[best])}) "
      f"ส่วนอีก 5 รุ่นให้ค่าใกล้เคียงกัน คลาสใบหน้าถูกปิดบังและพัสดุหรือถุงอาหารมีค่าต่ำกว่าคลาสอื่น "
      f"เนื่องจากมีจำนวนตัวอย่างน้อยและกรอบวัตถุสร้างขึ้นโดยอัตโนมัติ", indent=2.0)

    H2("5.1.2  การจำแนกพฤติกรรมด้วย YOLO ร่วมกับ Qwen3-VL")
    P(f"ระบบใช้ YOLO ร่วมกับ ByteTrack ตรวจจับและติดตามบุคคล แล้วส่งภาพของบุคคลเป้าหมายให้ Qwen3-VL "
      f"จำแนกพฤติกรรม และแปลงผลเป็นระดับเหตุการณ์ 3 ระดับ ได้แก่ ปกติ น่าสงสัย และผู้บุกรุก "
      f"เมื่อทดสอบบนชุด Holdout จำนวน {n_hold} รายการ ซึ่งไม่ได้ใช้ระหว่างปรับกฎและคำสั่ง "
      f"ระบบที่ใช้ qwen3-vl:8b-instruct มีค่าความถูกต้อง {rng(a8.values())} ค่าความแม่นยำ {rng(p8)} "
      f"และจัดระดับเหตุการณ์ถูกต้อง {rng(lv8)} "
      + ("ซึ่งผ่านเกณฑ์ค่าความถูกต้องและค่าความแม่นยำไม่ต่ำกว่าร้อยละ 80 ตามขอบเขตของโครงงานทุกรุ่น "
         if pass8 else "ซึ่งยังมีบางรุ่นต่ำกว่าเกณฑ์ร้อยละ 80 ")
      + f"เมื่อรวมรายการที่ผิดของทั้ง 6 รุ่น พบว่า {e8[0]} รายการเกิดจากขั้นตรวจจับและติดตาม ได้แก่ YOLO ตรวจไม่พบบุคคล"
        f"ในภาพที่มืดหรือบุคคลมีขนาดเล็ก และการกำหนดหมายเลขแทร็กใหม่เมื่อบุคคลเคลื่อนที่เร็ว "
        f"มีเพียง {e8[1]} รายการที่เกิดจากการตีความของ Qwen3-VL", indent=2.0)

    H2("5.1.3  การเปรียบเทียบ Qwen3-VL ขนาด 8B และ 4B")
    P(f"เมื่อทดสอบซ้ำด้วย qwen3-vl:4b-instruct โดยใช้น้ำหนัก YOLO กฎการตัดสิน คำสั่ง และชุดทดสอบเดียวกัน "
      f"สรุปผลเปรียบเทียบได้ดังตารางที่ 5.1", indent=2.0)
    cap = doc.add_paragraph()
    cap.paragraph_format.keep_with_next = True
    doc.paragraphs[-2].paragraph_format.keep_with_next = True
    set_font(cap.add_run("ตารางที่  5.1"), BODY_PT, bold=True)
    set_font(cap.add_run("  สรุปผลเปรียบเทียบ Qwen3-VL ขนาด 8B และ 4B บนชุด Holdout (เฉลี่ย 6 รุ่นของ YOLO)"), BODY_PT)
    rows = [
        ["Accuracy", f3(mean(a8.values())), f3(mean(a4.values())), f"{mean(a4.values()) - mean(a8.values()):+.3f}"],
        ["Precision (Macro)", f3(mean(p8)), f3(mean(p4)), f"{mean(p4) - mean(p8):+.3f}"],
        ["F1-score (Macro)", f3(mean(f8)), f3(mean(f4)), f"{mean(f4) - mean(f8):+.3f}"],
        ["ระดับเหตุการณ์ถูกต้อง", f3(mean(lv8)), f3(mean(lv4)), f"{mean(lv4) - mean(lv8):+.3f}"],
        ["เวลาของ Qwen3-VL (วินาที/ครั้ง)", f"{mean(l8):.2f}", f"{mean(l4):.2f}", f"ลดลงร้อยละ {red:.0f}"],
        ["วิดีโอ: ความเร็วรวม (เฟรม/วินาที)", f"{mean(v8):.2f}", f"{mean(v4):.2f}",
         f"เพิ่มขึ้นร้อยละ {(mean(v4) / mean(v8) - 1) * 100:.0f}"],
        ["ภาพนิ่ง: เวลารวม (วินาที/ภาพ)", f"{mean(i8):.2f}", f"{mean(i4):.2f}",
         f"ลดลงร้อยละ {(1 - mean(i4) / mean(i8)) * 100:.0f}"],
        ["ขนาดไฟล์โมเดล", "6.2 GB", "3.3 GB", "เล็กลงประมาณครึ่งหนึ่ง"],
    ]
    table(doc, ["รายการ", "Qwen3-VL 8B", "Qwen3-VL 4B", "ผลต่าง (4B เทียบ 8B)"], rows, [5.6, 2.6, 2.6, 3.8])
    P(f"จากตารางที่ 5.1 Qwen3-VL ขนาด 4B ให้ค่าความถูกต้องเฉลี่ยต่ำกว่าขนาด 8B เพียงเล็กน้อย "
      f"({f3(mean(a4.values()))} เทียบกับ {f3(mean(a8.values()))}) โดยผลต่างของแต่ละรุ่นไม่เกิน {dmax} รายการจาก "
      f"{n_hold} รายการ "
      + (f"และยังผ่านเกณฑ์ร้อยละ 80 ทุกรุ่น (ค่าความถูกต้อง {rng(a4.values())} ค่าความแม่นยำ {rng(p4)}) "
         if pass4 else "แต่มีบางรุ่นต่ำกว่าเกณฑ์ร้อยละ 80 ")
      + (f"รายการที่ผิดเพิ่มขึ้นทั้งหมดมาจากการตีความของ Qwen3-VL ({e8[1]} เป็น {e4[1]} รายการ) "
         f"ส่วนความผิดพลาดจากขั้นตรวจจับและติดตามยังเท่าเดิม ({e4[0]} รายการ) เนื่องจากใช้ YOLO ชุดเดียวกัน "
         if e4[0] == e8[0] and e4[1] > e8[1] else "")
      + f"ในขณะที่ใช้เวลาต่อครั้งลดลงจาก {mean(l8):.2f} เหลือ {mean(l4):.2f} วินาที และใช้หน่วยความจำกราฟิกน้อยกว่า "
        f"เมื่อใช้ร่วมกับขนาด 4B {th(best4)} ให้ค่าความถูกต้องบนชุด Holdout สูงสุด ({f3(max(a4.values()))}) "
        f"ส่วนเมื่อใช้ขนาด 8B {th(best8)} ให้ค่าสูงสุด ({f3(max(a8.values()))}) "
        f"ผลนี้สนับสนุนการเลือกใช้ Qwen3-VL ขนาด 4B บนเครื่องคอมพิวเตอร์แม่ข่ายภายในบ้านที่มีหน่วยความจำการ์ดแสดงผลจำกัด "
        f"โดยแลกกับความถูกต้องที่ลดลงเล็กน้อย", indent=2.0)

    H2("5.1.4  ความเร็วในการประมวลผล")
    P(f"YOLO ร่วมกับ ByteTrack ประมวลผลวิดีโอได้ {rng(vy, '{:.1f}')} เฟรมต่อวินาที ซึ่งเร็วพอสำหรับการทำงานแบบเวลาจริง "
      f"แต่เมื่อรวมการเรียก Qwen3-VL ความเร็วโดยรวมลดลงเหลือ {rng(v8, '{:.2f}')} เฟรมต่อวินาทีสำหรับขนาด 8B "
      f"และ {rng(v4, '{:.2f}')} เฟรมต่อวินาทีสำหรับขนาด 4B แสดงว่า Qwen3-VL เป็นคอขวดหลักของระบบ "
      f"ความแตกต่างของความเร็วระหว่างรุ่นของ YOLO จึงแทบไม่มีผลต่อความเร็วโดยรวม", indent=2.0)

    H2("5.1.5  ผลตามวัตถุประสงค์ที่ยังไม่ได้รายงานในบทที่ 4")
    todo("ผลของวัตถุประสงค์ข้อ 1.2.1 ในช่วงกลางคืน (ภาพอินฟราเรด) และ mAP50 แยกภาพกลางวัน/กลางคืน", indent=2.0)
    todo("ผลของวัตถุประสงค์ข้อ 1.2.2 ส่วนรั้วเสมือน พื้นที่เฝ้าระวัง และการจับเวลาการวนเวียนกับกล้องจริง", indent=2.0)
    todo("ผลของวัตถุประสงค์ข้อ 1.2.3 ระบบแจ้งเตือน LINE ไซเรนผ่าน ESP32 ไฟ LED ผ่าน pytapo "
         "และการยืนยันด้วยเซ็นเซอร์ประตูและ PIR", indent=2.0)
    todo("ผลของวัตถุประสงค์ข้อ 1.2.5 ระบบหลังบ้าน ฐานข้อมูล และแดชบอร์ด", indent=2.0)
    todo("ผลของวัตถุประสงค์ข้อ 1.2.6 การใช้พลังงาน จำนวนการแจ้งเตือนผิดต่อวัน และเวลาแจ้งเตือนถึงโทรศัพท์ "
         "จากการติดตั้งใช้งานจริง", indent=2.0)

    # ------------------------------------------------------------ 5.2
    H1("5.2  ข้อจำกัดของการทดลอง")
    P("ผลการทดลองในบทที่ 4 มีข้อจำกัดที่ควรพิจารณาร่วมด้วย ดังนี้")
    for k, t in enumerate([
        f"ชุดทดสอบพฤติกรรมมีขนาดเล็ก (ชุดเดิม {S8[MODELS[0]]['behavior_all']['n']} รายการ และชุด Holdout {n_hold} รายการ) "
        f"การจำแนกผิด 1 รายการทำให้ค่าความถูกต้องบนชุด Holdout เปลี่ยนไป {1 / n_hold:.3f} "
        f"ความแตกต่างระหว่างรุ่นจึงยังสรุปไม่ได้อย่างมีนัยสำคัญทางสถิติ",
        "วิดีโอทดสอบมาจากชุดข้อมูล HMDB51 ซึ่งไม่ได้ถ่ายจากกล้องวงจรปิดหน้าบ้านจริง และไม่มีวิดีโอทดสอบพฤติกรรม"
        "เดินวนเวียน ส่วนพฤติกรรมส่งพัสดุและปิดบังใบหน้าทดสอบด้วยภาพนิ่งเท่านั้น",
        "กรอบวัตถุของคลาสหมวกนิรภัย ใบหน้าถูกปิดบัง และพัสดุหรือถุงอาหาร สร้างขึ้นโดยอัตโนมัติด้วย Qwen3-VL "
        "และยังไม่ได้ตรวจทานโดยผู้จัดทำทั้งหมด",
        "YOLO และ Qwen3-VL ใช้การ์ดแสดงผลตัวเดียวกันระหว่างวัดความเร็ว และ Qwen3-VL ทำงานแบบรอผล (Synchronous) "
        "ความเร็วที่วัดได้จึงต่ำกว่าระบบที่แยกการทำงานแบบไม่รอกัน",
    ], 1):
        item(f"5.2.{k}", t)

    # ------------------------------------------------------------ 5.3
    H1("5.3  ข้อเสนอแนะ")
    P("จากผลการทดลองและข้อจำกัดข้างต้น คณะผู้จัดทำมีข้อเสนอแนะสำหรับการพัฒนาต่อไป ดังนี้")
    for k, t in enumerate([
        f"ควรใช้ {best} เป็นแบบจำลองตรวจจับวัตถุของระบบ เนื่องจากให้ค่า mAP@50-95 สูงที่สุด และใช้ Qwen3-VL ขนาด 4B "
        f"เมื่อต้องการความเร็วและประหยัดหน่วยความจำการ์ดแสดงผล หรือใช้ขนาด 8B เมื่อมีทรัพยากรเพียงพอและต้องการ"
        f"ความถูกต้องสูงสุด",
        "ควรแยกการทำงานของ Qwen3-VL ออกจากการตรวจจับและติดตามวัตถุให้ทำงานแบบไม่รอกัน (Asynchronous) "
        "เพื่อให้แสดงกรอบวัตถุได้ต่อเนื่องแบบเวลาจริง แล้วปรับระดับเหตุการณ์เมื่อได้ผลจาก Qwen3-VL",
        "ควรเก็บวิดีโอจากกล้องวงจรปิดหน้าบ้านจริงทั้งกลางวันและกลางคืน รวมถึงสถานการณ์จำลองการเดินวนเวียน การปีนรั้ว "
        "และการปิดบังใบหน้า เพื่อเพิ่มขนาดชุดทดสอบและใช้ฝึกแบบจำลองให้เหมาะกับมุมกล้องของบ้าน",
        "ควรตรวจทานกรอบวัตถุที่สร้างโดยอัตโนมัติ และเพิ่มจำนวนตัวอย่างของคลาสใบหน้าถูกปิดบังและพัสดุหรือถุงอาหาร "
        "เพื่อลดความผิดพลาดของขั้นตอนตรวจจับที่ส่งผลต่อการจำแนกพฤติกรรม",
        "ควรปรับปรุงการติดตามวัตถุให้ทนต่อการเปลี่ยนหมายเลขแทร็ก (ID Switch) เมื่อบุคคลเคลื่อนที่เร็ว เช่น "
        "ปรับค่าพารามิเตอร์ของ ByteTrack หรือรวมแทร็กที่อยู่ใกล้กันก่อนเรียก Qwen3-VL",
        "ควรทดลองแบบจำลองภาษาภาพแบบลดขนาด (Quantization) หรือรุ่นอื่นที่มีขนาดเล็กกว่า "
        "เพื่อหาจุดสมดุลระหว่างความถูกต้องกับความเร็วบนฮาร์ดแวร์ที่มีทรัพยากรจำกัด",
    ], 1):
        item(f"5.3.{k}", t)

    doc.save(OUT)
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()
