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
| ผู้บุกรุก | ปีน/ข้ามรั้ว | LINE + LED ทันที + **ไซเรนหลังหน่วง 30 วิ** (ยกเลิกได้) | LINE อย่างเดียว ไม่เปิด LED/ไซเรน (บทที่ 1 ข้อ 1.3.2 (5)(3)) |

- ระหว่างหน่วง 30 วิ รอผล VLM ≤ 10 วิ: VLM ตอบว่า **ไม่ใช่การบุกรุก** → ยกเลิกไซเรน ลดเป็นน่าสงสัย · VLM ไม่ตอบ = ถือเป็นผู้บุกรุกต่อ
- ESP32 **ไม่ตัดสินเหตุเอง** แค่รับคำสั่งไซเรนจาก Backend แล้วตอบ ack
- **ไซเรนกล้องสำรอง** (บทที่ 1 ข้อ 1.3.1 (4)(3) "เมื่อช่องทางแจ้งเตือนหลักใช้งานไม่ได้") เปิดเมื่อ
  1. ตู้ไม่ ack หลังส่งคำสั่งซ้ำครบ (ตู้ดับ / Wi-Fi หรือ MQTT หลุด / บอร์ดค้าง)
  2. ตู้ ack แล้ว แต่**ไมค์ของกล้องไม่ได้ยินเสียงไซเรน** (ไซเรนเสีย / สายขาด / ฟิวส์ขาด / รีเลย์ไหม้) → แจ้ง LINE ให้ตรวจตู้ด้วย (`backend/app/siren_check.py`)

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

### ภาพรวม

```
กล้อง Tapo ──RTSP──▶ src/live.py (YOLO + ByteTrack + Qwen3-VL)
                         │ MQTT cctv/<cam>/event, snapshot, status
                         ▼
                 Mosquitto (dashboard/docker-compose)
                         │
                         ▼
   backend/app/model_bridge.py ──▶ handle_event / handle_vlm (เหมือน /internal/*) ──▶ ตัดสินตามตารางข้อ 1
                                                │
                       ┌────────────────────────┼─────────────────────┐
                       ▼                        ▼                     ▼
             aiids/cmd/siren → ESP32      LINE แจ้งเตือน         Dashboard (WebSocket)
             cctv/mode (retained) → live.py
```

**หลักการ: โมเดลบอกว่า "เห็นอะไร" · Backend ตัดสินว่า "ทำอะไร"** (ไซเรน/LINE/LED) ที่เดียว
เหตุผล: ตารางระดับ×โหมด, หน่วง 30 วิ, ปุ่มยกเลิก และ PIN อยู่ที่ Backend ถ้าโมเดลสั่งไซเรนเองจะมีสองที่ตัดสินแล้วขัดกัน

### สถานะการรวม (อัปเดต 8 ธ.ค. 2569)

ตกลงกันแล้ว: **Backend เป็นผู้ตัดสินไซเรน/LINE/LED คนเดียว** · `src/live.py` เอาฟิลด์ `alarm` ออกแล้ว และส่ง status `camera_blocked` แล้ว (PR #9)
ตัวแปลง `dashboard/backend/app/model_bridge.py` เขียนแล้ว เริ่มเองพร้อม Backend เมื่อตั้ง `MQTT_URL` (ปิดด้วย `MODEL_BRIDGE=0`)

| ข้อความจากโมเดล | ตัวแปลงทำอะไร |
|---|---|
| `cctv/<cam>/event` state `start`/`update` | `handle_event` ระดับตัวใหญ่ + พฤติกรรมตามตารางด้านล่าง · `event_uid` = `event_id` + hash ของข้อความ (ทุกข้อความไม่ซ้ำ แต่ข้อความที่ broker ส่งซ้ำถูกทิ้ง) |
| … ที่ `decided_by: "VLM"` | ส่งผล VLM ต่อ (`handle_vlm`) ป้าย `climbing` = ยืนยันบุกรุก ป้ายอื่น = ไม่ใช่การบุกรุก (ยกเลิกไซเรน) |
| `cctv/<cam>/event` state `clear` | NORMAL `person_left` (ล้างกรอบบนหน้าเว็บ · incident ปิดเองเมื่อเงียบครบ `INCIDENT_GAP_SEC`) |
| status `camera_lost` / `camera_blocked` / `offline` | FAIL_SAFE `camera_offline` / `camera_blocked` / `pipeline_down` → LINE |
| status `online` หลังขัดข้อง | NORMAL `camera_online` ปิดเรื่องระบบขัดข้องของกล้องนั้น |
| ทุก status | heartbeat `cam:<key>`, `pipeline`, `vlm` และส่งซ้ำทุก 10 วินาทีจนกว่าจะได้ `offline` (live.py ส่ง status เฉพาะตอนเปลี่ยน) |
| — | Backend publish `cctv/mode` (retained) ตอนต่อ broker และทุกครั้งที่โหมดเปลี่ยน (ผู้ใช้/ตารางเวลา/สาธิต) |

ตารางแปลงพฤติกรรม (โมเดล → Backend):

| โมเดล | Backend `behavior` |
|---|---|
| `delivery` | `delivery` |
| `passing` | `person_passing` |
| `loitering` | `loitering` |
| `face_covered` | `face_covered_in_zone` |
| `fence_climbing` | `climbing` |
| `unclear` / `unknown` | `unclear` (เพิ่มใน `enums.py` และหน้าเว็บแล้ว) |

ตั้งค่า (`env/api.env`): `MQTT_URL=mqtt://backend:<รหัส>@127.0.0.1:8283` (broker `aiids-mqtt` บนเซิร์ฟเวอร์ · `mqtt:1883` ใน docker-compose ใช้ตอนรันบนเครื่องตัวเองเท่านั้น) · `MODEL_CAM_MAP=tapo1:front` (CAM_ID ของ live.py : key ของกล้องใน Backend ต้องเป็น `front` เพราะสถานะระบบดู heartbeat ของ `cam:front`)
บัญชี MQTT ของโมเดล: `cctv_live` (ACL ใน `dashboard/mosquitto/acl` · สร้างรหัสตาม `firmware/esp32/README.md`)

รับภาพ `cctv/<cam>/snapshot` แล้ว (10 ธ.ค.): ผูกกับเหตุล่าสุดของกล้องภายใน 30 วิ แนบใน LINE และแสดงในหน้าเหตุการณ์ · ยังไม่ได้ทดสอบกับ broker และกล้องจริงตาม checklist ใน `docs/live_setup.md` ข้อ 7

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

- ตัวแปลงรับภาพ snapshot จากโมเดล (ข้อ 3)
- LINE แนบภาพ/วิดีโอ · ไซเรนกล้องสำรอง (pytapo)
- อัปโหลดเฟิร์มแวร์ลง ESP32 (กด BOOT ค้างตอนอัปโหลด)
- ทดสอบ YOLO + Qwen3-VL-4B บน GPU 8 GB พร้อมกัน
