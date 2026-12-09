# ระบบตรวจจับผู้บุกรุกด้วยปัญญาประดิษฐ์ (AI-Based Home Intruder Detection System)

ปริญญานิพนธ์ ภาควิชาวิศวกรรมคอมพิวเตอร์ คณะวิศวกรรมศาสตร์ มทร.ธัญบุรี

YOLO (ตรวจจับ 5 คลาส) + ByteTrack + Qwen3-VL ผ่าน Ollama (จำแนกพฤติกรรม) → ระดับเหตุการณ์ ปกติ / น่าสงสัย / ผู้บุกรุก
เปรียบเทียบ YOLOv8l, YOLOv9c, YOLOv10l, YOLO11l, YOLO12l, YOLO26l (50 epochs) กับ qwen3-vl:8b-instruct และ qwen3-vl:4b-instruct

## ทีมและการแบ่งงาน

| ส่วน | ผู้รับผิดชอบ |
|---|---|
| โมเดล AI + การทดลอง | wissarut-29 |
| รูปเล่มปริญญานิพนธ์ | fffalafair |
| ระบบหลังบ้าน (dashboard) และอุปกรณ์ (ESP32/ตู้ควบคุม) | SoSick41 |

## วิธีทำงานร่วมกัน

**branch หลัก**

- `main` = เวอร์ชันที่ใช้งานได้ สำหรับเดโม/ส่งงาน รับ merge จาก `develop` เท่านั้น
- `develop` = branch ที่ทุกคนทำงานร่วมกัน (เป็น default branch ของ repo)

**กฎ**

- งานหนึ่งอย่างต่อหนึ่ง branch แตกจาก `develop` ตั้งชื่อแบบ `<ชื่อเล่น>/<เรื่องที่ทำ>`
  ใช้ตัวพิมพ์เล็กภาษาอังกฤษ คั่นคำด้วย `-` ตัวอย่าง: `peem/login-page`, `supawit/fix-navbar`
- ทำเสร็จแล้ว push branch แล้วเปิด Pull Request เข้า `develop`
- พอ `develop` พร้อม ค่อยเปิด Pull Request จาก `develop` เข้า `main`
- ห้าม push ตรงเข้า `main` หรือ `develop` (ตั้ง branch protection ไว้แล้ว push ตรงจะถูกปฏิเสธ)
- ห้าม commit ไฟล์ `.env` (repo นี้เป็น public ทุกคนเห็นได้) — `.env` อยู่ใน `.gitignore` แล้ว

**ตัวอย่างคำสั่ง**

```bash
git clone https://github.com/wissarut-29/final-project-cctv.git
cd final-project-cctv
git switch develop
git pull
git switch -c peem/login-page
# ... เขียนโค้ด ...
git add . && git commit -m "เพิ่มหน้า login"
git push -u origin peem/login-page
# แล้วเปิด Pull Request เข้า develop บน GitHub
```

## เทรนบนเซิร์ฟเวอร์

เทรนบนเซิร์ฟเวอร์ของทีม (เข้าผ่าน Tailscale) ซิงก์กับเครื่องตัวเองด้วย [scripts/sync_server.ps1](scripts/sync_server.ps1)
ตั้งที่อยู่เซิร์ฟเวอร์ในตัวแปรก่อน (ไม่เก็บไว้ใน repo เพราะเป็น public):

```powershell
$env:CCTV_SERVER = "<user>@<ip ของเซิร์ฟเวอร์>"
powershell -ExecutionPolicy Bypass -File scripts\sync_server.ps1 status   # หรือ push / pull / results / dataset
```

## ข้อมูลอยู่ที่ไหน

| ที่เก็บ | เนื้อหา |
|---|---|
| **GitHub (repo นี้)** | โค้ด `scripts/` `src/`, ไฟล์สรุปผล (.xlsx), รูปเล่มใน `thesis-book/` (fffalafair ดูแล), ผลการทดลองที่เป็นตัวเลข (`runs/compare/*/results.json`, `results/**/summary*.json`), log |
| **Google Drive** | ไฟล์ zip ด้านล่าง (ภาพ วิดีโอ น้ำหนักโมเดล) |

ไฟล์ zip บน Google Drive (แตกไฟล์ที่โฟลเดอร์โปรเจกต์ โครงสร้างโฟลเดอร์จะเข้าที่เอง):

| ไฟล์ | เนื้อหา | จำเป็นเมื่อ |
|---|---|---|
| `dataset.zip` | `data/dataset/images` + `labels` (train/val/test 70/15/15) | เทรนใหม่ / ประเมิน mAP — **สำคัญที่สุด** label บางคลาสสร้างด้วย Qwen3-VL สร้างใหม่ให้เหมือนเดิมไม่ได้ |
| `trained_weights.zip` | `runs/compare/<รุ่น>/weights/best.pt` ทั้ง 6 รุ่น | รันทดสอบพฤติกรรม/เดโมโดยไม่ต้องเทรนใหม่ (~12 ชม.) |
| `test_videos.zip` | `data/videos` (HMDB51) | รัน `src/pipeline.py` |
| `runs_plots.zip` | กราฟ/ภาพจากการเทรน `runs/` (ไม่รวม .pt) | ทำรูปในเล่ม |
| `results_media.zip` | วิดีโอ/ภาพผลลัพธ์ `results/` | ทำรูปในเล่ม/สไลด์ |
| `fence_results_media.zip` | วิดีโอ/ภาพผลการทดสอบปีนรั้ว `results/YOLO11l/fence/` (รวมภาพที่ส่งให้ VLM ใน `diag/`) | ทำรูปในเล่ม/สไลด์ |
| `raw_sources.zip` | ภาพดิบแยกแหล่ง (Person, Motorcycle, Helmet, ...) + `data/autolabel_preview` | สร้างชุดข้อมูลใหม่เท่านั้น |

โมเดลตั้งต้น (`weights/*.pt`) ไม่ได้เก็บไว้ ดาวน์โหลดใหม่ได้จาก Ultralytics (เช่น `yolo11l.pt`) แล้ววางใน `weights/`

## ติดตั้งบนเครื่องใหม่

```bash
git clone https://github.com/wissarut-29/final-project-cctv.git
cd final-project-cctv
pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements.txt
```

1. ดาวน์โหลด zip จาก Google Drive แล้วแตกไฟล์ที่โฟลเดอร์โปรเจกต์
2. แก้บรรทัด `path:` ใน `data/dataset/data.yaml` ให้เป็นตำแหน่งโฟลเดอร์ `data/dataset` บนเครื่องใหม่
3. ติดตั้ง [Ollama](https://ollama.com/download) แล้วดึงโมเดล

```bash
ollama pull qwen3-vl:8b-instruct
ollama pull qwen3-vl:4b-instruct
```

## คำสั่งหลัก

| คำสั่ง | ทำอะไร |
|---|---|
| `python scripts/train_all.py` | เทรน 6 รุ่น + ประเมิน test set (ข้ามรุ่นที่มี `results.json` แล้ว) |
| `python scripts/run_experiments.py` | เทรน → ทดสอบ YOLO + Qwen3-VL 8B → บันทึก Excel |
| `python scripts/run_experiments_4b.py` | ทดสอบ YOLO + Qwen3-VL 4B (ใช้ best.pt ชุดเดิม) → บันทึก Excel |
| `python src/pipeline.py --weights runs/compare/YOLO26l/weights/best.pt --name YOLO26l [--set holdout] [--vlm-model qwen3-vl:4b-instruct]` | ทดสอบรุ่นเดียว |
| `python scripts/record_results.py` | สร้าง `Model Comparisons.xlsx` ใหม่จากผลทั้งหมด |
| `python scripts/make_ch4_tables.py` | สร้าง `บทที่4_ตารางผลการทดลอง.docx` ไว้ตรวจผล (ไม่เก็บใน repo ส่งให้ fffalafair) |
| `python scripts/make_ch5.py` | สร้าง `บทที่5_สรุปและข้อเสนอแนะ.docx` ไว้ตรวจผล (ไม่เก็บใน repo, **เขียนทับ** ไฟล์เดิม) |

ผลการทดลองเก็บที่ `runs/compare/<รุ่น>/` (เทรน) และ `results/<รุ่น>/`, `results/qwen3-vl-4b/<รุ่น>/` (ทดสอบพฤติกรรม, `holdout/` = ชุดทดสอบเพิ่ม)

## ข้อควรระวัง

- repo นี้เป็น **Public** ห้ามใส่ภาพ/วิดีโอจาก Roboflow / HMDB51 ลง repo (มีเงื่อนไขการใช้งานของแต่ละแหล่ง) เก็บใน Google Drive เท่านั้น
- อย่า commit คีย์ใด ๆ — Roboflow key อ่านจากตัวแปร `ROBOFLOW_API_KEY` เท่านั้น
- เก็บ `dataset.zip` ไว้อย่างน้อย 2 ที่
