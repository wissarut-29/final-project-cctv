# AI-IDS: แดชบอร์ดระบบตรวจจับผู้บุกรุกด้วยปัญญาประดิษฐ์

ส่วน Backend + Dashboard ของโครงงาน (แผน B) ตามสเปก `../Dashboard_Spec_SmartHome.md`

| โฟลเดอร์ | คืออะไร |
|---|---|
| `backend/` | FastAPI + SQLAlchemy (SQLite ตอนพัฒนา, PostgreSQL ตอนติดตั้ง) · REST `/api/v1`, WebSocket `/ws`, ทางเข้าอุปกรณ์ `/internal/*` |
| `web/` | หน้าเว็บที่ Backend ส่งเอง (same-origin) ดึงข้อมูลจริงจาก API |
| `simulator/` | ตัวจำลอง pipeline/ESP32 ส่งข้อมูลผ่าน HTTP เหมือนอุปกรณ์จริง |
| `mockup/` | ต้นแบบหน้าจอไฟล์เดียว ไม่ต้องมีเซิร์ฟเวอร์ (ใช้ถ่ายภาพลงเล่ม / สำรองตอนนำเสนอ) |

## รันบนเครื่อง (ไม่ต้องใช้ Docker)

```bash
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

เปิด http://localhost:8000 · บัญชีสาธิต `owner` / `member` · รหัสผ่านและ PIN ตั้งที่ `DEMO_PASSWORD`, `DEMO_PIN` (ไม่ตั้ง = สุ่มให้ ดูที่ `backend/data/demo_accounts.txt`) · `DEMO_SHOW_ACCOUNTS=1` ให้หน้าเข้าสู่ระบบแสดงบัญชี (เครื่องสาธิตเท่านั้น)

## เล่นฉากสาธิต (ตารางที่ 3.21)

ในหน้าเว็บกด "แผงนำเสนอ" หรือปุ่ม `1`–`5` (`0` ล้างข้อมูล, `P` ซ่อนแผง) · หรือยิงจากภายนอกด้วยตัวจำลอง:

```bash
backend/.venv/Scripts/python simulator/simulate.py 1
```

| ฉาก | ผลที่คาดหวัง |
|---|---|
| 1 ผู้บุกรุกข้ามรั้วตอนกลางคืน | น่าสงสัย → ผู้บุกรุก + ไซเรน + แจ้งเตือน + ผล VLM |
| 2 ประตูหลังเปิดขณะไม่อยู่บ้าน | นับถอยหลัง 15 วินาที · ปลดโหมดทัน = ปิดเรื่องเป็นผู้อยู่อาศัย · ไม่ทัน = ผู้บุกรุก + ไซเรน |
| 3 คนส่งพัสดุ | น่าสงสัยระดับเบา ไม่เปิดไซเรน ส่ง Telegram |
| 4 กล้องหลุด | เฝ้าบางส่วน + ระบบขัดข้อง → กลับมาเอง |
| 5 LINE ส่งไม่ได้ | LINE ล้มเหลว → ส่ง Telegram แทนอัตโนมัติ |

ถ้ายังไม่ใส่ token ของ LINE/Telegram ระบบจะบันทึกเป็น "จำลองการส่ง" (dry_run) แต่ทุกขั้นตอนอื่นทำงานจริง

## เทสต์

```bash
cd backend && .venv/Scripts/python -m pytest -q
```

ครอบคลุม: จัดกลุ่ม incident (รวมทุกแหล่งตอน away/night), ระดับขึ้นอย่างเดียว, FAIL_SAFE แยกเรื่อง, idempotency, PIN + ล็อก 5 ครั้ง, สิทธิ์ viewer, API key, LINE→Telegram, ฉากทดสอบไม่ใช้โควตา LINE, ปิดอัตโนมัติ 120 วินาที, ปลดโหมดระหว่างนับถอยหลัง

## Docker

```bash
cp env/db.env.example env/db.env && cp env/api.env.example env/api.env   # แก้รหัสผ่านก่อน
docker compose up -d --build
```

## ปรับตามเล่มบทที่ 1 (กิ่ง `feature/book-ch1`, 2 ธ.ค. 2569)

- 2 โหมด (อยู่บ้าน / ไม่อยู่บ้าน) · ไม่มีเซ็นเซอร์ กล้องเป็นแหล่งข้อมูลเดียว · แจ้งเตือน LINE อย่างเดียว (ตัด Telegram)
- การตอบสนองตามระดับ × โหมดอยู่ที่ `backend/app/policy.py` · Backend เป็นผู้ตัดสินเปิด LED / ไซเรนเอง ไม่ใช้ `actions` จาก pipeline
- ผู้บุกรุก: LED ทันที → รอ VLM ≤ 10 วิ → LINE → ไซเรนหลังหน่วง 30 วิ (ไม่อยู่บ้านเท่านั้น) · ยกเลิกด้วย `POST /api/v1/alarm/cancel` + PIN หรือเปลี่ยนเป็นอยู่บ้าน · VLM ตอบว่าไม่ใช่ → ยกเลิกไซเรน ลดเป็นน่าสงสัย (`vlm_not_intrusion`)
- ใหม่: `camera_blocked` (มีสิ่งบดบังหน้ากล้อง) · วัตถุ 5 ประเภทใน `/internal/config` → `object_classes` (มีรถจักรยานยนต์) · LINE แจ้งเมื่อเครื่องแม่ข่ายกลับมาหลังหยุดเกิน 2 นาที
- ฉากสาธิต 7 ฉาก: ปีนรั้ว, VLM บอกไม่ใช่, ส่งพัสดุ, วนเวียน, หมวก/ปิดหน้า, กล้องถูกบัง, กล้องหลุด

## สิ่งที่ยังไม่ได้ทำ (เทียบสเปก)

- LINE ยังส่งแค่ข้อความ (ยังไม่มีภาพนิ่ง + วิดีโอหลักฐาน) · ไซเรนในตัวกล้องสำรองยังไม่ได้ทำ (ต้องมี pytapo + ack จาก ESP32) · ตัวตรวจจับกล้องถูกบังอยู่ฝั่ง pipeline
- `mockup/index.html` (เดโมสอบหัวข้อ 14 ต.ค.) ยังเป็นแบบเก่า มีโหมดกลางคืน เซ็นเซอร์ และ Telegram

- แยก listener `:3001` (internal) / `:3443` (LAN) / Hook Gateway `:8080` · ตอนนี้อยู่ app เดียว แต่ `/internal/*` บังคับ API key
- MQTT + เฟิร์มแวร์ ESP32 (ตอนนี้สถานะไซเรนอยู่ใน backend), go2rtc + ภาพ/คลิปจริง, ตาราง `media`, `test_runs`, `zones`
- ตรวจ Cloudflare Access JWT, Caddy, tailscale serve, janitor, สำรองข้อมูล
- หน้า รั้วเสมือน / ตารางโหมด / ผู้ใช้ ยังเป็นต้นแบบ
- หน้าเว็บเป็น JavaScript ธรรมดา (ยังไม่ใช่ React + Vite ตามสเปก)
