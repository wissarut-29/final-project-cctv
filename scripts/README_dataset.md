# เตรียม Dataset สำหรับฝึก YOLO (5 คลาส)

| id | คลาส | แหล่งข้อมูลหลัก |
|---|---|---|
| 0 | person | COCO 2017, Roboflow (delivery / rider) |
| 1 | helmet | Roboflow: helmet_mapua, helmet_cs173 |
| 2 | masked_face | Roboflow: face_hiding_univ, intruder_face_cover, face_hiding_thune |
| 3 | parcel_foodbag | Roboflow: packages, hd_delivery, delivery_man, delivery_det |
| 4 | motorcycle | COCO 2017 |

## ติดตั้ง

```bash
pip install roboflow pyyaml pillow
```

`ultralytics` ใช้เฉพาะคำสั่ง `autolabel` และตอนฝึกโมเดล

## ขั้นตอน (รันที่โฟลเดอร์โปรเจกต์)

1. สมัคร Roboflow (ฟรี) แล้วคัดลอก API Key จากเมนู Settings > API Keys

```bash
$env:ROBOFLOW_API_KEY="ใส่คีย์ของคุณ"
```

2. ดาวน์โหลด (COCO ใช้พื้นที่ประมาณ 1.5–2 GB สำหรับภาพ 6,000 ภาพ)

```bash
python scripts/prepare_dataset.py download
```

3. ตรวจตารางจับคู่คลาส (บันทึกไว้ใน `data/class_mapping.csv`) ถ้ามีคลาสที่จับคู่ผิด ให้แก้ `overrides` ใน `ROBOFLOW_DATASETS` เช่น
   `RFDataset("hd_delivery", ..., overrides={"bag": 3, "delivery person": 0})`

```bash
python scripts/prepare_dataset.py inspect
```

4. รวมชุดข้อมูลแล้วแบ่งเป็น 70/15/15 ผลลัพธ์อยู่ที่ `data/merged/data.yaml` และ `data/merged/stats.csv`

```bash
python scripts/prepare_dataset.py merge
```

5. (แนะนำ) เติมกล่อง person/motorcycle ให้ภาพจากชุดที่ไม่ได้ label สองคลาสนี้ไว้

```bash
python scripts/prepare_dataset.py autolabel
```

6. ฝึกโมเดล

```bash
yolo detect train data=data/merged/data.yaml model=yolo11n.pt epochs=100 imgsz=640
```

## เพิ่มภาพที่เก็บเอง / ชุดที่ต้องโหลดมือ

วางไฟล์ไว้ที่ `data/raw/manual/<ชื่อชุด>/` ในโครงสร้างแบบ YOLO (`images/`, `labels/` และ `data.yaml` หรือ `classes.txt`) แล้วรัน `inspect` กับ `merge` ใหม่ ตัวอย่างที่ควรเพิ่ม:

- ภาพจากกล้องหน้าบ้านจริง โดยเฉพาะไรเดอร์ Grab / LINE MAN และกระเป๋าอาหาร (ไม่มีใน Dataset สาธารณะ)
- EdgeVision (หมวกนิรภัย 2,392 ภาพ): https://data.mendeley.com/datasets/j82bnw7gsr (เลือก export แบบ YOLO)

## ข้อควรระวัง

- **Label ไม่ครบ**: Dataset แต่ละชุด label ไว้ไม่ครบทุกคลาส เช่น ภาพ COCO มีคนสวมหมวกนิรภัยแต่ไม่มีกล่อง helmet ทำให้โมเดลเรียนรู้ผิด ควรรัน `autolabel` และสุ่มตรวจด้วย CVAT, Roboflow หรือ labelImg
- `medicine mask` (หน้ากากอนามัย) ถูกตั้งให้**ทิ้ง** เพราะไม่ถือเป็นการปิดบังใบหน้าเพื่อก่อเหตุ ถ้าต้องการนับรวม ให้แก้ใน `map_class()`
- `Rider_with_helmet` จะถูกจับคู่เป็น helmet ให้ตรวจใน `inspect` ว่ากล่องครอบแค่หมวกหรือครอบทั้งตัวคน
- ตรวจ license ของแต่ละชุดใน Roboflow ส่วนใหญ่เป็น CC BY 4.0 ต้องอ้างอิงที่มาในเล่ม
