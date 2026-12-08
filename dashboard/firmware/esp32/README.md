# เฟิร์มแวร์ตู้ควบคุม ESP32 (AI-IDS)

บอร์ด **ESP32 DevKit 30 ขา** · Arduino IDE 2 + บอร์ด **esp32 by Espressif 3.3.12** → เลือก **ESP32 Dev Module**
ไลบรารี: **PubSubClient 2.8**, **ArduinoJson 7.4.3** (Tools → Manage Libraries)

ESP32 ไม่ตัดสินเหตุเอง แค่รับคำสั่งไซเรนจาก Backend ผ่าน MQTT, ตอบ ack, ส่ง heartbeat และส่ง LINE เองเมื่อไม่ได้ยินเครื่องแม่ข่ายเกิน 2 นาที

## ขา

| GPIO | ต่อกับ | หมายเหตุ |
|---|---|---|
| 26 | รีเลย์ไซเรน (IN1) | Active LOW · ตั้ง HIGH ก่อนเป็น output กันดังตอนบูต |
| 27 | รีเลย์ตัวที่ 2 (IN2) | ไม่ใช้ (สปอตไลต์ตัดแล้ว) ตั้ง HIGH ตลอด |
| 16 | LED ไฟเลี้ยง | ติดเมื่อเฟิร์มแวร์ทำงาน |
| 17 | LED Wi-Fi | ติด = ต่อ Wi-Fi ได้ |
| 18 | LED MQTT | ติด = ต่อ broker ได้ |
| 19 | LED ไซเรน | กะพริบขณะไซเรนดัง |
| 25 | ปุ่มปิดไซเรนในตู้ (แบบ B) | ปิดไว้ (`USE_SILENCE_BUTTON 0`) · ติดปุ่มแล้วเปลี่ยนเป็น 1 · ต้องกดค้าง 1 วินาที |

ยังไม่ได้ติดปุ่ม **อย่าต่อสายค้างไว้ที่ GPIO25**

## อัปโหลดครั้งแรก (สาย USB)

1. **ถอดไฟ 12V ของไซเรนก่อน** และถอดไฟ 5V จาก LM2596 ออกตอนเสียบ USB
2. คัดลอก `aiids_box/secrets.example.h` เป็น `aiids_box/secrets.h` แล้วใส่ Wi-Fi (2.4 GHz), IP ของเครื่องแม่ข่าย, รหัส MQTT, LINE token, รหัส OTA
   ไม่มี `secrets.h` ก็อัปโหลดได้ (ทำงานออฟไลน์ ทดสอบผ่าน Serial)
3. เปิด `aiids_box/aiids_box.ino` ใน Arduino IDE → บอร์ด **ESP32 Dev Module** · พอร์ต **COM3** → Upload
4. **บอร์ดนี้ต้องกดปุ่ม BOOT ค้าง** ตอนขึ้น `Connecting....` จนเริ่มขึ้น % แล้วปล่อย
   (ถ้าไม่กดจะได้ `Wrong boot mode detected (0x13)` · ทดสอบแล้ว 6 ธ.ค. 69)
5. Serial Monitor 115200

หรือใช้คำสั่ง (arduino-cli มากับ Arduino IDE):

```powershell
& "$env:LOCALAPPDATA\Programs\arduino-ide\resources\app\lib\backend\resources\arduino-cli.exe" compile --upload -p COM3 --fqbn esp32:esp32:esp32 firmware\esp32\aiids_box
```

## ทดสอบบนโต๊ะ (คำสั่งทาง Serial)

| คำสั่ง | ผล |
|---|---|
| `status` | สถานะทั้งหมด (Wi-Fi, MQTT, ไซเรน, เวลา, Backend ล่าสุด) |
| `led` | ไฟ 4 ดวงติดทีละดวง 16 → 17 → 18 → 19 |
| `siren 3` | ไซเรน (รีเลย์) เปิด 3 วินาที แล้วดับเอง |
| `off` | ปิดไซเรน |
| `reboot` | รีสตาร์ท |

ลำดับที่แนะนำ:
1. ต่อแค่บอร์ด → `led` ดูไฟครบ 4 ดวง
2. ต่อบอร์ดรีเลย์ (ยังไม่ต่อไซเรน) → กดปุ่ม EN รีเซ็ต 10 รอบ **รีเลย์ต้องไม่คลิกตอนบูต** → `siren 3` ต้องคลิก 1 ครั้งและดับใน 3 วินาที
3. ผ่านแล้วค่อยต่อไซเรน 12V

## เครื่องแม่ข่าย: Mosquitto + Backend

สร้างไฟล์รหัส MQTT ก่อน `docker compose up` (ต้องเป็นไฟล์ ถ้าไม่มี Docker จะสร้างเป็นโฟลเดอร์แทน):

```powershell
docker run --rm -v "${PWD}\mosquitto:/m" eclipse-mosquitto:2 mosquitto_passwd -c -b /m/passwd esp32 <รหัสของ-esp32>
```

```powershell
docker run --rm -v "${PWD}\mosquitto:/m" eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd backend <รหัสของ-backend>
```

บัญชีของโมเดล `src/live.py` (ใส่เป็น `MQTT_USER=cctv_live` / `MQTT_PASS` ใน `.env` ของเครื่องที่รันโมเดล):

```powershell
docker run --rm -v "${PWD}\mosquitto:/m" eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd cctv_live <รหัสของ-cctv_live>
```

ใน `env/api.env`:

```
MQTT_URL=mqtt://backend:<รหัสของ-backend>@mqtt:1883
```

(รัน Backend นอก Docker ใช้ `mqtt://backend:<รหัส>@localhost:1883`) · ไม่ตั้ง `MQTT_URL` = ปิดตัวเชื่อม ใช้ ESP32 จำลองของโหมดสาธิต
ESP32 ต่อเข้าพอร์ต 1883 ของเครื่องแม่ข่าย → เปิด Windows Firewall ขาเข้า TCP 1883 เฉพาะเครือข่าย Private

## MQTT

| หัวข้อ | ทิศ | ข้อมูล |
|---|---|---|
| `aiids/cmd/siren` | Backend → ESP32 (QoS 1, ห้าม retain) | `{cmd_id, action:on/off, issued_at, ttl_s, max_s, source}` |
| `aiids/backend/alive` | Backend → ESP32 ทุก 5 วิ | `{ts}` |
| `aiids/esp32/ack` | ESP32 → | `{cmd_id, ok, reason, siren, siren_left_s, handle_ms}` |
| `aiids/esp32/heartbeat` | ESP32 → ทุก 5 วิ | `{fw, uptime_s, rssi, ip, siren, siren_left_s, free_heap, time_synced, backend_seen_s, button, ota}` |
| `aiids/esp32/status` | ESP32 → retained | `online` / `offline` (LWT) |
| `aiids/esp32/event` | ESP32 → | `{type: auto_off / local_silence / serial_siren / serial_off / backend_lost_line}` |

กติกา: ไซเรนดับเองที่ 180 วินาทีเสมอ · คำสั่ง `on` เก่ากว่า 30 วินาทีถูกทิ้ง (`reason: stale`) · cmd_id ซ้ำตอบผลเดิมไม่ทำซ้ำ
Backend ไม่ได้ ack ใน 2 วินาที → ส่งซ้ำ id เดิม (รวม 3 ครั้ง) → ยังเงียบ = บันทึก `siren_noack`

## อัปเดตทาง Wi-Fi (OTA)

ตั้ง `OTA_PASS` ใน `secrets.h` แล้วอัปโหลดผ่าน USB ครั้งแรก หลังจากนั้นใน Arduino IDE → Tools → Port จะมีพอร์ตเครือข่าย `aiids-box` ให้เลือก อัปโหลดได้โดยไม่ต้องเปิดตู้ (ถามรหัส OTA)
ไม่ตั้งรหัส = OTA ปิด · ระหว่าง OTA ไซเรนถูกปิด

## วัดผลบทที่ 4

- **เวลาสั่งไซเรน (เกณฑ์ ≤ 2 วิ):** Backend บันทึกเวลาตั้งแต่ตัดสินเปิดไซเรนถึงได้ ack ใน log บรรทัด `esp32 ack … ตัดสิน→ack N ms` และใน heartbeat metrics `siren_cmd_ms` (หน้าสุขภาพระบบ)
- **ESP32 ส่ง LINE เมื่อเครื่องแม่ข่ายเงียบ:** `docker compose stop api` แล้วจับเวลาถึง LINE เข้า (ควรประมาณ 2 นาที)
- **ไซเรนไม่ดังตอนบูต:** รีเซ็ต/ถอดเสียบไฟ 20 รอบ นับครั้งที่รีเลย์คลิก (ต้องเป็น 0)

## ยังไม่ได้ทำ

- ไซเรนกล้องสำรอง (pytapo) เมื่อ ESP32 ไม่ ack · ตอนนี้แค่บันทึก `siren_noack`
- ack ของ ESP32 ส่งเป็น QoS 0 (PubSubClient ส่ง QoS 1 ไม่ได้) · Backend ส่งคำสั่งซ้ำแทน
- ยังไม่ได้ทดสอบกับบอร์ดจริงบน Wi-Fi + Mosquitto จริง (ทดสอบตัวเชื่อม Backend กับ broker Python + ESP32 จำลองแล้ว)
