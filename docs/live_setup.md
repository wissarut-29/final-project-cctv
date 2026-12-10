# ต่อกล้องจริงเข้ากับระบบ (โหมดรันสด)

ลำดับงาน: กล้อง Tapo ส่งภาพผ่าน RTSP → `src/live.py` บนเซิร์ฟเวอร์ (YOLO + ByteTrack + Qwen3-VL) → MQTT → backend / ESP32

**รันบนเซิร์ฟเวอร์เท่านั้น** เครื่อง PC ใช้แก้โค้ด GPU 4 GB ไม่พอสำหรับ Qwen3-VL

สถานะ: โค้ดพร้อมแล้วและทดสอบกับวิดีโอบนเซิร์ฟเวอร์แล้ว **ยังไม่ได้ต่อกล้องจริง**

---

## 1. ตั้งค่ากล้อง Tapo (ในแอป Tapo)

1. เพิ่มกล้องเข้าแอปและต่อ WiFi 2.4 GHz ให้เรียบร้อย
2. เปิด **Camera Account**: กล้อง → ตั้งค่า → ตั้งค่าขั้นสูง → บัญชีกล้อง ตั้ง username/password
   (เป็นคนละชุดกับบัญชี TP-Link ID ระบบใช้ชุดนี้ต่อ RTSP)
3. จด IP ของกล้อง (ดูในแอป: ข้อมูลอุปกรณ์) แล้ว **ล็อก IP ใน router** (DHCP reservation) ไม่งั้น IP เปลี่ยนแล้วระบบต่อไม่ได้
4. ตั้งเวลาในกล้องให้ถูก (ใช้เทียบกับเวลาในเหตุการณ์)

URL ที่ได้:

```
rtsp://<username>:<password>@<IP กล้อง>:554/stream1   ความละเอียดเต็ม
rtsp://<username>:<password>@<IP กล้อง>:554/stream2   ความละเอียดต่ำ (ลื่นกว่า ถ้า stream1 กระตุกใช้อันนี้)
```

## 2. ให้เซิร์ฟเวอร์ต่อถึงกล้อง

เซิร์ฟเวอร์อยู่วง LAN `192.168.1.x` (ถามที่อยู่เซิร์ฟเวอร์จากทีม) เลือกทางใดทางหนึ่ง:

| ทาง | ทำอย่างไร | หมายเหตุ |
|---|---|---|
| **ก. กล้องอยู่ WiFi วงเดียวกับเซิร์ฟเวอร์** (ง่ายสุด) | ต่อกล้องเข้า WiFi/router เดียวกับเซิร์ฟเวอร์ | ใช้ IP กล้องตรง ๆ ได้เลย |
| ข. กล้องอยู่ที่บ้าน คนละวง | ที่บ้านมีเครื่อง (PC/Raspberry Pi) ต่อ Tailscale ตลอด เปิดเป็น subnet router (`tailscale up --advertise-routes=<วง LAN บ้าน>/24`) แล้ว approve route ใน Tailscale admin | วง LAN บ้านต้องไม่ใช่ `192.168.1.x` ซ้ำกับฝั่งเซิร์ฟเวอร์ ไม่งั้นชนกัน |

ทดสอบจากเซิร์ฟเวอร์: `ping <IP กล้อง>` ต้องตอบ

## 3. ตั้งค่า `.env` บนเซิร์ฟเวอร์

```bash
ssh <user>@<ip ของเซิร์ฟเวอร์>
cd ~/cctv/ai-home-intruder-detection
cp .env.example .env      # ครั้งแรกครั้งเดียว
nano .env                 # ใส่ RTSP_URL, YOLO_WEIGHTS, (FENCE ทีหลัง), MQTT_*
```

`.env` ห้าม commit (repo เป็น public มีรหัสกล้องอยู่ข้างใน) — อยู่ใน `.gitignore` แล้ว

## 4. ตรวจกล้อง + วัดแนวรั้ว

```bash
.venv/bin/python scripts/check_camera.py
```

ได้ภาพที่ `results/camera_check/tapo1/` ดึงลงมาดูที่ PC:

```powershell
scp "<user>@<ip ของเซิร์ฟเวอร์>:cctv/ai-home-intruder-detection/results/camera_check/tapo1/*.jpg" .
```

1. เปิด `grid.jpg` อ่านพิกัดจุดบนแนวรั้ว/กำแพง เรียงซ้ายไปขวา (กี่จุดก็ได้ ถ้ารั้วหักมุม)
2. ใส่ใน `.env` เช่น `FENCE=0,420;640,400;1280,380`
3. รันสคริปต์อีกครั้ง เปิด `fence.jpg` ดูว่าเส้นแดงทับแนวรั้วจริง
4. **ถ้าเปลี่ยน stream1 ↔ stream2 หรือขยับกล้อง ต้องวัดใหม่** (พิกัดเป็นพิกเซลของภาพ)

## 5. MQTT broker

เซิร์ฟเวอร์มี broker ของระบบ dashboard รันอยู่แล้ว: container `aiids-mqtt` พอร์ต **8283** (ย้ายมา 10 ธ.ค. 69)
**ห้ามใช้ 1883/8883** เป็นของกลุ่มอื่น · **ไม่ต้องติดตั้งใหม่และห้ามแก้ค่าของมัน**

ใส่ใน `.env` ของ live.py (ค่าเริ่มต้นใน `src/live.py` ยังเป็น 1883 ต้องตั้ง `MQTT_PORT` เอง):
```
MQTT_HOST=127.0.0.1        # live.py รันบนเครื่องเดียวกับ broker
MQTT_PORT=8283
MQTT_USER=cctv_live
MQTT_PASS=<ขอจาก SoSick41 ทางแชตส่วนตัว>
```
ห้ามใส่รหัสใน GitHub/Discord (repo นี้เป็น public)
(ถ้าใช้ Mosquitto ใน `dashboard/docker-compose.yml` บัญชีของโมเดลคือ `cctv_live` ตาม `dashboard/mosquitto/acl`)
Backend ของ dashboard รับข้อความผ่านตัวแปลง `dashboard/backend/app/model_bridge.py` ตั้ง `MODEL_CAM_MAP=<CAM_ID>:front` ใน `env/api.env`
ถ้าเว้น `MQTT_HOST` ว่าง ระบบจะพิมพ์เหตุการณ์ออกหน้าจอแทน ใช้ทดสอบก่อนต่อ broker ได้

### topic และข้อความ (ส่งต่อให้ SoSick41 ทำฝั่ง backend)

| topic | ทิศทาง | เนื้อหา |
|---|---|---|
| `cctv/<cam>/event` | ระบบ → backend | JSON ของเหตุการณ์ (QoS 1) |
| `cctv/<cam>/snapshot` | ระบบ → backend | ภาพ JPEG ของเหตุการณ์ (ด้านยาวไม่เกิน 960 px) |
| `cctv/<cam>/status` | ระบบ → backend | `online` / `offline` / `camera_lost` / `camera_blocked` / `vlm_error` (retained) |
| `cctv/mode` | backend → ระบบ | `home` หรือ `away` (ควรส่งแบบ retained) |

ตัวอย่าง `event`:

```json
{"cam": "tapo1", "event_id": "tapo1-20261207-225340", "state": "update",
 "level": "intruder", "level_th": "ผู้บุกรุก",
 "behavior": "fence_climbing", "behavior_th": "บุคคลปีนรั้วหรือข้ามแนวรั้วเข้ามาในบ้าน",
 "decided_by": "VLM", "confidence": 0.98, "reason": "...",
 "track_id": 31, "persons": 1, "objects": ["masked_face"], "mode": "away",
 "ts": "2026-12-07T22:54:00+07:00",
 "snapshot": "results/live/tapo1/20261207-225400_update_intruder.jpg"}
```

- `state`: `start` เริ่มเหตุการณ์ / `update` เปลี่ยนระดับ, VLM เพิ่งยืนยัน, สลับโหมด หรือส่งซ้ำทุก 60 วินาที / `clear` จบเหตุการณ์
- ข้อความ **ไม่มีคำสั่งไซเรน** ระบบหลังบ้านตัดสินไซเรน / LINE / LED จาก `level`, `behavior`, `decided_by`, `mode` ตามบทที่ 1 ข้อ 1.3.2 (หน่วง 30 วินาที, ยกเลิกได้)
- ESP32 ไม่ subscribe `cctv/...` รับคำสั่งจากระบบหลังบ้านทาง `aiids/cmd/siren` เท่านั้น

## 6. รันจริง

```bash
.venv/bin/python src/live.py                                   # ใช้ค่าจาก .env
.venv/bin/python src/live.py --duration 120 --record results/live/test.mp4   # ลองสั้น ๆ พร้อมอัดวิดีโอผลไว้ดู
```

ดูภาพสด: ตั้ง `VIEW_ADDR=<IP Tailscale ของเซิร์ฟเวอร์>:8090` (ตัวอย่างในเอกสารนี้ใช้ 100.64.0.1) ใน .env (หรือ `--serve 100.64.0.1:8090`) แล้วเปิด http://100.64.0.1:8090/ จากเครื่องที่ต่อ Tailscale อยู่ ภาพมีกรอบคน/วัตถุและระดับเหตุการณ์ ย่อเหลือกว้าง 1280 px ไม่เกิน 10 FPS และเข้ารหัสเฉพาะตอนมีคนเปิดดู (หน้านี้ไม่มีรหัสผ่าน อย่าใช้ 0.0.0.0)

ก่อนรัน Ollama (0.40.19) ต้องทำงานอยู่: `~/cctv/tools/ollama/start.sh`
ตัวเลือกที่ปรับได้: `--confirm-frames` (ค่าเริ่ม 3), `--clear-after` (10 วินาที), `--repeat` (60 วินาที), `--vlm-every` (3 วินาที), `--conf` (0.3), `--snapshot-days` (180 วัน), `--block-after` (5 วินาที, 0 = ปิดการตรวจกล้องถูกบัง)

ภาพเหตุการณ์บันทึกที่ `results/live/<cam>/` เป็นภาพเดียวกับที่ส่ง MQTT (ด้านยาว 960 px, JPEG q80) และลบภาพที่เก่ากว่า `SNAPSHOT_DAYS` เองทุกชั่วโมง

## 7. ทดสอบหน้างาน (เก็บผลไว้ใส่เล่ม)

- [ ] คนเดินผ่านหน้าบ้านเฉย ๆ → ระดับปกติ
- [ ] ยืนนาน/เดินวนหน้าบ้าน (โหมด away) → น่าสงสัย (LINE + LED ไม่มีไซเรน)
- [ ] ปิดหน้า/ใส่หมวกกันน็อก → น่าสงสัย
- [ ] ไรเดอร์ส่งของมีกล่อง/ถุง → ปกติ
- [ ] ปีน/ข้ามแนวรั้ว → ผู้บุกรุก (โหมด away ไซเรนหลังหน่วง 30 วินาที)
- [ ] กลางคืน (ภาพ IR ขาวดำ) ซ้ำทุกข้อด้านบน
- [ ] ถอดปลั๊กกล้อง → status `camera_lost` แล้วต่อใหม่เองเมื่อเสียบกลับ
- [ ] เอามือ/ผ้าบังกล้องเกิน 5 วินาที → status `camera_blocked` เอาออกแล้วกลับเป็น `online` (ลองทั้งกลางวันและกลางคืน)
- [ ] ปิด Ollama ระหว่างรัน → status `vlm_error` ระบบยังทำงานด้วยกฎ
- [ ] สลับ `cctv/mode` เป็น home ระหว่างเหตุการณ์น่าสงสัย → ได้ `update` ที่ `mode: home`

## 8. ให้รันตลอด (ทีหลัง เมื่อทดสอบผ่านแล้ว)

ใช้ user systemd service แบบเดียวกับตัวบันทึกกล้อง `cctv` ที่มีอยู่ (ไม่ต้องใช้ sudo) — ยังไม่ได้ทำ จะเพิ่มเมื่อพร้อมใช้งานจริง
