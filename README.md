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

เปิด http://localhost:8000 · บัญชีสาธิต `owner` / `demo1234` · PIN `246810` (ตั้งได้ที่ `DEMO_PASSWORD`, `DEMO_PIN`)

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

## สิ่งที่ยังไม่ได้ทำ (เทียบสเปก)

- แยก listener `:3001` (internal) / `:3443` (LAN) / Hook Gateway `:8080` · ตอนนี้อยู่ app เดียว แต่ `/internal/*` บังคับ API key
- MQTT + เฟิร์มแวร์ ESP32 (ตอนนี้สถานะไซเรนอยู่ใน backend), go2rtc + ภาพ/คลิปจริง, ตาราง `media`, `test_runs`, `zones`
- ตรวจ Cloudflare Access JWT, Caddy, tailscale serve, janitor, สำรองข้อมูล
- หน้า รั้วเสมือน / ตารางโหมด / ผู้ใช้ ยังเป็นต้นแบบ
- หน้าเว็บเป็น JavaScript ธรรมดา (ยังไม่ใช่ React + Vite ตามสเปก)
