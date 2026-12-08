# ระบบ Dashboard + ตู้ควบคุม ESP32 และวิธีรวมกับโมเดล

ผู้รับผิดชอบ: SoSick41 · กิ่ง `sosick/dashboard-esp32` · อัปเดต 8 ธ.ค. 2569

โค้ดทั้งหมดอยู่ในโฟลเดอร์ [`dashboard/`](../dashboard) (นำเข้าพร้อมประวัติ commit เดิมด้วย `git subtree`)
**ไม่ได้แก้ไฟล์ของโมเดลในกิ่งนี้** (`src/`, `scripts/`, ผลการทดลอง) ทุกอย่างของเพื่อนอยู่ที่เดิม

---

## 1. ทำอะไรไปแล้วบ้าง

| ส่วน | อยู่ที่ | สถานะ |
|---|---|---|
| Backend FastAPI + SQLAlchemy (SQLite ตอนพัฒนา / PostgreSQL ใน Docker) | `dashboard/backend/app/` | ใช้ได้ เทสต์ผ่าน 58 ข้อ |
| นโยบายตอบสนอง ระดับ × โหมด ตามเล่มบทที่ 1 | `backend/app/policy.py`, `pipeline_in.py` | ทำแล้ว |
| หน้าเว็บ React + TS + Vite + Tailwind + Recharts (ทุกหน้า + ตั้งค่า 9 แท็บ) | `dashboard/frontend/` | ทำแล้ว · FastAPI เสิร์ฟ `frontend/dist` ที่ `/` |
| หน้าเว็บรุ่นเก่า (JS ธรรมดา) | `dashboard/web/` | สำรอง เปิดที่ `/classic/` |
| แจ้งเตือน LINE (เพดาน 10/ชม., โควตา 300/เดือน, ไม่มี token = dry run) | `backend/app/notify.py` | ทำแล้ว · ยังไม่แนบภาพ/วิดีโอ |
| เฟิร์มแวร์ตู้ควบคุม ESP32 DevKit 30 ขา (MQTT, ack, ไซเรนดับเอง, heartbeat, ส่ง LINE เองเมื่อ Backend เงียบ > 2 นาที) | `dashboard/firmware/esp32/aiids_box/` | คอมไพล์ผ่าน · **ยังไม่ได้อัปโหลดลงบอร์ด** |
| Mosquitto (MQTT broker) | `dashboard/mosquitto/`, `docker-compose.yml` | ทำแล้ว |
| ตัวเชื่อม MQTT ฝั่ง Backend ↔ ESP32 | `backend/app/esp32_link.py` | ทำแล้ว |
| ตัวจำลองเหตุการณ์ (ใช้แทนโมเดลตอนทดสอบหน้าเว็บ) | `dashboard/simulator/simulate.py` | ทำแล้ว |

### ตรรกะที่ Backend ตัดสิน (ตามเล่มบทที่ 1 ที่อาจารย์ยืนยัน)

| ระดับ | ตัวอย่าง | ไม่อยู่บ้าน (away) | อยู่บ้าน (home) |
|---|---|---|---|
| ปกติ | ส่งของ, เดินผ่าน | บันทึกอย่างเดียว | บันทึกอย่างเดียว |
| น่าสงสัย | วนเวียน, หมวก/ปิดหน้า | LINE + LED กล้อง | บันทึกอย่างเดียว |
| ผู้บุกรุก | ปีน/ข้ามรั้ว | LINE + LED ทันที + **ไซเรนหลังหน่วง 30 วิ** (ยกเลิกได้) | LINE (+LED) ไม่เปิดไซเรน |

- ระหว่างหน่วง 30 วิ รอผล VLM ≤ 10 วิ: VLM ตอบว่า **ไม่ใช่การบุกรุก** → ยกเลิกไซเรน ลดเป็นน่าสงสัย · VLM ไม่ตอบ = ถือเป็นผู้บุกรุกต่อ
- ESP32 **ไม่ตัดสินเหตุเอง** แค่รับคำสั่งไซเรนจาก Backend แล้วตอบ ack

---

## 2. วิธีรัน (เครื่องพัฒนา)

```bash
cd dashboard/frontend && npm install && npx vite build     # สร้าง frontend/dist (ครั้งแรก/หลังแก้หน้าเว็บ)
cd ../backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # Linux: .venv/bin/python
.venv/Scripts/python -m uvicorn app.main:app --port 8000    # เปิด http://localhost:8000
# อีกหน้าต่าง: python dashboard/simulator/simulate.py      ยิงเหตุการณ์จำลอง
```

- ไม่ได้ตั้ง `DATABASE_URL` = ใช้ SQLite ในเครื่อง · บัญชีสาธิตดูใน `env/api.env.example` (`DEMO_MODE=1`)
- ใช้ Docker ทั้งชุด: คัดลอก `env/*.env.example` เป็น `env/*.env` แล้ว `docker compose up -d` (ไฟล์ `.env` ห้าม commit · `.gitignore` ของ repo กันไว้แล้ว)
- แก้หน้าเว็บแล้วต้อง `npx vite build` ใหม่ทุกครั้ง
- รายละเอียดเพิ่ม: `dashboard/README.md`, ESP32: `dashboard/firmware/esp32/README.md`

---

## 3. รวมกับโมเดล (`src/live.py`) ยังไงดี

### ภาพรวมที่เสนอ

```
กล้อง Tapo ──RTSP──▶ src/live.py (YOLO + ByteTrack + Qwen3-VL)
                         │ MQTT cctv/<cam>/event, snapshot, status
                         ▼
                 Mosquitto (dashboard/docker-compose)
                         │
                         ▼
        ตัวแปลง (ยังไม่ได้เขียน) ──HTTP──▶ Backend /internal/*  ──▶ ตัดสินตามตารางข้อ 1
                                                │
                       ┌────────────────────────┼─────────────────────┐
                       ▼                        ▼                     ▼
             aiids/cmd/siren → ESP32      LINE แจ้งเตือน         Dashboard (WebSocket)
             cctv/mode (retained) → live.py
```

**หลักการ: โมเดลบอกว่า "เห็นอะไร" · Backend ตัดสินว่า "ทำอะไร"** (ไซเรน/LINE/LED) ที่เดียว
เหตุผล: ตารางระดับ×โหมด, หน่วง 30 วิ, ปุ่มยกเลิก และ PIN อยู่ที่ Backend ถ้าโมเดลสั่งไซเรนเองจะมีสองที่ตัดสินแล้วขัดกัน

### ⚠️ จุดที่ตอนนี้ยังไม่ตรงกัน (ต้องตกลงกันก่อนรวม)

| เรื่อง | โมเดล (`src/live.py` / `docs/live_setup.md`) | Dashboard / เล่มบทที่ 1 | เสนอ |
|---|---|---|---|
| ใครสั่งไซเรน | ESP32 ทำตามฟิลด์ `alarm` ใน `cctv/<cam>/event` | ESP32 ฟังแค่ `aiids/cmd/siren` จาก Backend | ESP32 **ไม่ฟัง** `cctv/...` · ฟิลด์ `alarm` เก็บไว้ดูเฉยๆ |
| ผู้บุกรุก | `alarm_for()` เปิดไซเรน **ทันที** ทุกโหมด | หน่วง 30 วิ (ยกเลิกได้) · โหมด home ไม่เปิดไซเรน | ใช้ของ Backend |
| น่าสงสัย + away | เปิดไซเรนเมื่อ VLM ยืนยัน | LINE + LED เท่านั้น **ไม่เปิดไซเรน** | ใช้ของ Backend (ตามเล่ม) |
| ชื่อพฤติกรรม | `passing`, `face_covered`, `fence_climbing`, `unclear` | `person_passing`, `face_covered_in_zone`, `climbing`/`fence_cross` (ไม่มี `unclear`) | แปลงในตัวแปลง (ตารางด้านล่าง) + เพิ่ม `unclear` ใน `backend/app/enums.py` |
| ระดับ | ตัวเล็ก `normal/suspicious/intruder` | ตัวใหญ่ `NORMAL/SUSPICIOUS/INTRUDER/FAIL_SAFE` | แปลงในตัวแปลง |
| ผล VLM | อยู่ในข้อความ `update` (`decided_by: "VLM"`) | ส่งแยก `POST /internal/events/{uid}/vlm` | `update` ที่ `decided_by=VLM` → เรียก `/vlm` |
| โหมด | รับ `cctv/mode` | Backend ถือโหมด ยังไม่ได้ publish `cctv/mode` | Backend publish `cctv/mode` แบบ retained ทุกครั้งที่เปลี่ยนโหมด |
| สถานะกล้อง/VLM | `cctv/<cam>/status` = `online/offline/camera_lost/vlm_error` | `POST /internal/heartbeat` (`cam:<id>`, `vlm`, `pipeline`) | แปลงเป็น heartbeat · `camera_lost` → LINE ตามเล่ม |
| กล้องถูกบัง | ยังไม่มี | เล่มกำหนดให้แจ้ง LINE | โมเดลต้องเพิ่มการตรวจ (เช่น ภาพมืด/ความแปรปรวนต่ำ) ส่ง status `camera_blocked` |

ตารางแปลงพฤติกรรม (โมเดล → Backend):

| โมเดล | Backend `behavior` | `level` |
|---|---|---|
| `delivery` | `delivery` | NORMAL |
| `passing` | `person_passing` | NORMAL |
| `loitering` | `loitering` | SUSPICIOUS |
| `face_covered` | `face_covered_in_zone` | SUSPICIOUS |
| `fence_climbing` | `climbing` | INTRUDER |
| `unclear` | `unclear` (ต้องเพิ่ม) | SUSPICIOUS |

### งานที่ต้องทำเพื่อรวม (เรียงตามลำดับ)

1. **ตกลงข้อ ⚠️ ด้านบนกับ wissarut-29** โดยเฉพาะ "Backend เป็นผู้สั่งไซเรนคนเดียว"
2. ฝั่ง dashboard: เขียนตัวแปลง `dashboard/backend/app/model_bridge.py` subscribe `cctv/+/event`, `cctv/+/status`, `cctv/+/snapshot` → เรียกฟังก์ชันเดียวกับ `/internal/*` (`handle_event`, `handle_vlm`, `handle_heartbeat`) · `event_uid` ใช้ `event_id` ของโมเดล · เก็บ snapshot เป็นภาพของเหตุการณ์
3. ฝั่ง dashboard: publish `cctv/mode` (retained) ตอนบูตและทุกครั้งที่เปลี่ยนโหมด
4. ฝั่งโมเดล (แก้ใน `src/live.py`): ลบหรือปล่อย `alarm` ไว้แต่ไม่ใช้, เพิ่มการตรวจกล้องถูกบัง, ส่ง `event_id` เดิมตลอดเหตุการณ์ (ทำอยู่แล้ว)
5. ใช้ broker ตัวเดียว: Mosquitto ใน `dashboard/docker-compose.yml` · ตั้ง user/password แยกให้ `live.py` (ใน `.env` ของเซิร์ฟเวอร์ ไม่ commit)
6. ทดสอบตาม checklist ใน `docs/live_setup.md` ข้อ 7 โดยดูผลบน Dashboard + ไซเรนจริง

ระหว่างที่ยังไม่ได้รวม: ทดสอบหน้าเว็บด้วย `simulator/simulate.py` · ทดสอบโมเดลโดยเว้น `MQTT_HOST` ว่าง (พิมพ์ออกจอ)

---

## 4. ถ้าจะแก้โค้ดของเพื่อน (`src/`, `scripts/`) ทำยังไง

ตามกฎใน `README.md` ของ repo:

```bash
git switch develop && git pull
git switch -c sosick/<เรื่องที่แก้>      # เช่น sosick/live-backend-decides
# แก้ src/live.py ...
git add src/live.py && git commit -m "live: ให้ Backend เป็นผู้สั่งไซเรน"
git push -u origin sosick/<เรื่องที่แก้>
# เปิด Pull Request เข้า develop แล้วให้ wissarut-29 รีวิว
```

- แยกกิ่ง "แก้โมเดล" กับ "แก้ dashboard" คนละกิ่ง PR จะรีวิวง่าย
- ห้าม push ตรงเข้า `main`/`develop` (มี branch protection)
- ⚠️ commit ล่าสุดของเพื่อน `c0129c1 live: ตรวจค่า config และแก้ไซเรนที่ผิดนโยบายเมื่อ VLM ล้ม` อยู่ในกิ่ง `feat/wissarut` **ยังไม่เข้า develop** ถ้าจะแก้ `live.py` ให้แตกจาก `feat/wissarut` หรือรอเพื่อน merge ก่อน ไม่งั้นชนกัน

---

## 5. ค้างอยู่

- ตัวแปลง MQTT ↔ Backend (ข้อ 3) ยังไม่ได้เขียน
- LINE แนบภาพ/วิดีโอ · ไซเรนกล้องสำรอง (pytapo) · ตรวจกล้องถูกบัง
- อัปโหลดเฟิร์มแวร์ลง ESP32 (กด BOOT ค้างตอนอัปโหลด)
- ทดสอบ YOLO + Qwen3-VL-4B บน GPU 8 GB พร้อมกัน
