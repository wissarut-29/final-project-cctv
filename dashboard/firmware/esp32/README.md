# เฟิร์มแวร์ตู้ควบคุม ESP32 (AI-IDS)

บอร์ด **ESP32 DevKit 30 ขา** · Arduino IDE 2 + บอร์ด **esp32 by Espressif 3.3.12** → เลือก **ESP32 Dev Module**
ไลบรารี: **PubSubClient 2.8**, **ArduinoJson 7.4.3** (Tools → Manage Libraries)

ESP32 ไม่ตัดสินเหตุเอง แค่รับคำสั่งไซเรนจาก Backend ผ่าน MQTT, ตอบ ack, ส่ง heartbeat และส่ง LINE เองเมื่อไม่ได้ยินเครื่องแม่ข่ายเกิน 2 นาที

## ขา

| GPIO | ต่อกับ | หมายเหตุ |
|---|---|---|
| 27 | รีเลย์ไซเรน (IN1) | Active LOW · ตั้ง HIGH ก่อนเป็น output กันดังตอนบูต · **ย้ายจาก GPIO26 ตั้งแต่ fw 1.5.1 (18 ธ.ค. 69)** เพราะขา 26 ของบอร์ดในตู้ดึงแรงดันลงได้แค่ 0.4 V รีเลย์ไม่สับ |
| 26 | ไม่ใช้ | ขาไซเรนเดิม ตั้ง HIGH ตลอด |
| 33 | MOSFET หรี่เสียงไซเรน (PWM) | fw 1.5.0+ · ความถี่ตั้งจาก Backend (`SIREN_PWM_HZ`, fw 1.5.3+) |
| 21 / 22 | INA219 SDA / SCL | วัดกระแสไซเรน (0x40) |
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
   Tools → Partition Scheme → **Minimal SPIFFS (1.9MB APP with OTA/128KB SPIFFS)**
4. **บอร์ดนี้ต้องกดปุ่ม BOOT ค้าง** ตอนขึ้น `Connecting....` จนเริ่มขึ้น % แล้วปล่อย
   (ถ้าไม่กดจะได้ `Wrong boot mode detected (0x13)` · ทดสอบแล้ว 6 ธ.ค. 69)
5. Serial Monitor 115200

หรือใช้คำสั่ง (arduino-cli มากับ Arduino IDE):

```powershell
& "$env:LOCALAPPDATA\Programs\arduino-ide\resources\app\lib\backend\resources\arduino-cli.exe" compile --upload -p COM3 --fqbn esp32:esp32:esp32 firmware\esp32\aiids_box
```

**รีบูตวนพร้อม `Brownout detector was triggered`** (ราว 2–3 วิหลังบูต ตอนเปิดวิทยุ Wi-Fi) = ไฟ USB ไม่พอ · 10 ธ.ค. 69 แก้ด้วยการย้ายไปเสียบพอร์ต USB หลังเครื่อง (ต่อตรงเมนบอร์ด) · ถ้ายังไม่หาย: ถอดบอร์ดรีเลย์/LED ออก, เปลี่ยนสายสั้นที่เป็นสายข้อมูล · ห้ามปิด brownout detector ในโค้ด

## ทดสอบบนโต๊ะ (คำสั่งทาง Serial)

| คำสั่ง | ผล |
|---|---|
| `status` | สถานะทั้งหมด (Wi-Fi, MQTT, ไซเรน, เวลา, Backend ล่าสุด, หน้าตั้งค่า) |
| `wifi` | Wi-Fi ที่จำไว้ + MQTT host:port ที่ใช้อยู่ |
| `portal` | เปิดหน้าตั้งค่าทันที (แม้ต่อ Wi-Fi ได้อยู่) |
| `forget` | ล้างค่าที่ตั้งผ่านหน้าเว็บ แล้วรีบูตกลับไปใช้ `secrets.h` |
| `led` | ไฟ 4 ดวงติดทีละดวง 16 → 17 → 18 → 19 |
| `siren 3` | ไซเรน (รีเลย์) เปิด 3 วินาที แล้วดับเอง |
| `off` | ปิดไซเรน |
| `reboot` | รีสตาร์ท |
| `hang` | ทดสอบ Watchdog: ค้างจงใจ บอร์ดต้องรีเซ็ตเองใน ~30 วิ แล้วขึ้น `บูตครั้งนี้เพราะ task_wdt` (fw 1.4.0+) |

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
| `aiids/cmd/siren` | Backend → ESP32 (QoS 1, ห้าม retain) | `{cmd_id, action:on/off, issued_at, ttl_s, max_s, source, volume, duty, pwm_hz}` (duty = fw 1.5.0+, pwm_hz = fw 1.5.3+) |
| `aiids/backend/alive` | Backend → ESP32 ทุก 5 วิ | `{ts}` |
| `aiids/esp32/ack` | ESP32 → | `{cmd_id, ok, reason, siren, siren_left_s, handle_ms}` |
| `aiids/esp32/heartbeat` | ESP32 → ทุก 5 วิ | `{fw, uptime_s, rssi, ip, ssid, siren, siren_left_s, free_heap, time_synced, backend_seen_s, button, ota, reset, wifi_drops, wifi_reason, mqtt_drops, mqtt_state}` (reset = สาเหตุบูตล่าสุด เช่น power_on / software / task_wdt / brownout · fw 1.4.1+: นับการหลุดตั้งแต่บูต, wifi_reason = `wifi_err_reason_t` ล่าสุด เช่น 200 beacon timeout, mqtt_state = `PubSubClient::state()` ตอนหลุด เช่น -3 connection lost) |
| `aiids/esp32/status` | ESP32 → retained | `online` / `offline` (LWT) |
| `aiids/esp32/event` | ESP32 → | `{type: auto_off / local_silence / serial_siren / serial_off / backend_lost_line / fw_confirmed / boot / siren_current}` (boot ส่งครั้งเดียวต่อการบูต detail = สาเหตุบูต) |
| `aiids/cmd/ota` | Backend → ESP32 (QoS 1, ห้าม retain) | `{cmd_id, url, sha256, size, version, issued_at}` (fw 1.3.0+) |
| `aiids/esp32/ota` | ESP32 → | `{cmd_id, state: rejected / downloading / fail / ok, pct, reason, fw}` |

กติกา: ไซเรนดับเองที่ 180 วินาทีเสมอ · คำสั่ง `on` เก่ากว่า 30 วินาทีถูกทิ้ง (`reason: stale`) · cmd_id ซ้ำตอบผลเดิมไม่ทำซ้ำ
Backend ไม่ได้ ack ใน 2 วินาที → ส่งซ้ำ id เดิม (รวม 3 ครั้ง) → ยังเงียบ = บันทึก `siren_noack`

## เปลี่ยน Wi-Fi / MQTT ด้วยมือถือ (fw 1.1.0 ขึ้นไป · ไม่ต้องแฟลชใหม่ · host ต่อ Wi-Fi ตั้งแต่ 1.2.0)

ค่า Wi-Fi และ MQTT ใน `secrets.h` เป็นแค่ค่าตั้งต้นตอนบูตครั้งแรก บอร์ดเก็บค่าจริงไว้ใน NVS (ปิดไฟไม่หาย แฟลชเฟิร์มแวร์ใหม่ก็ไม่หาย)

1. ถ้าบอร์ดต่อ Wi-Fi ที่จำไว้ไม่ได้เกิน 60 วินาที (หรือพิมพ์ `portal` ใน Serial) จะเปิด Wi-Fi ชื่อ **`aiids-box-setup`** · ไฟ Wi-Fi (GPIO17) กะพริบ
2. ใช้มือถือต่อ Wi-Fi นั้น (รหัส = `PORTAL_PASS` ใน `secrets.h`, ถ้าว่างใช้ `OTA_PASS`) → หน้าตั้งค่าเด้งเอง ถ้าไม่เด้งเปิด `http://192.168.4.1`
3. เพิ่ม Wi-Fi (เลือกจากรายการที่สแกนเจอ) / ลบ Wi-Fi เก่า / แก้ MQTT host, port, ผู้ใช้, รหัส → กด **บันทึกแล้วรีบูต**

- จำ Wi-Fi ได้ 5 ชุด บอร์ดสแกนทุก 15 วินาทีแล้วต่อตัวที่สัญญาณแรงสุด (Wi-Fi ซ่อนชื่อใช้ไม่ได้)
- ต่อ Wi-Fi ได้แล้วหน้าตั้งค่าปิดเอง (ถ้าไม่มีมือถือต่ออยู่)
- ไม่มีรหัส `PORTAL_PASS`/`OTA_PASS` (≥ 8 ตัว) = ไม่เปิดหน้าตั้งค่าเลย กันคนแถวบ้านเปลี่ยน MQTT ให้ตู้ไปฟังเครื่องอื่น
- **MQTT host ตั้งแยกต่อ Wi-Fi ได้ (fw 1.2.0)** · บอร์ดต่อ Wi-Fi ไหนก็ใช้ host ของ Wi-Fi นั้น เว้นว่าง = ใช้ "MQTT ค่ากลาง" · ผู้ใช้/รหัส MQTT ใช้ชุดเดียวทุก Wi-Fi
  - บ้านที่มีเครื่องแม่ข่าย (Wi-Fi วงเดียวกับเครื่องแม่ข่าย): เว้นว่าง → ค่ากลาง `<ip เครื่องแม่ข่ายในบ้าน>:8283`
  - ทดสอบที่ห้องผ่าน hotspot ของคอม: host `<ip คอมบน hotspot>` port `8283` (คอมต้องส่งต่อพอร์ตไปเครื่องแม่ข่ายผ่าน Tailscale)
- กดบันทึกขณะไซเรนดังอยู่ = ไซเรนดับ (บอร์ดรีบูต)
- LINE token / OTA_PASS / PORTAL_PASS ยังต้องแก้ใน `secrets.h` แล้วแฟลชใหม่

## อัปเดตทาง Wi-Fi (OTA)

ตั้ง `OTA_PASS` ใน `secrets.h` แล้วอัปโหลดผ่าน USB ครั้งแรก หลังจากนั้นใน Arduino IDE → Tools → Port จะมีพอร์ตเครือข่าย `aiids-box` ให้เลือก อัปโหลดได้โดยไม่ต้องเปิดตู้ (ถามรหัส OTA)
ไม่ตั้งรหัส = OTA ปิด · ระหว่าง OTA ไซเรนถูกปิด · เครื่องที่สั่ง OTA ต้องอยู่วงเดียวกับบอร์ด
ใช้ได้จริง 10 ธ.ค. 69 (fw 1.2.0 → 1.2.1 ผ่าน hotspot คอม) ด้วยคำสั่ง:
`python <Arduino15>/packages/esp32/hardware/esp32/3.3.12/tools/espota.py -i <ip บอร์ด> -I <ip คอมในวงเดียวกัน> -p 3232 -P 8285 -a <OTA_PASS> -f aiids_box.ino.bin -r`
**Partition Scheme ต้องเป็น "Minimal SPIFFS (1.9MB APP with OTA/128KB SPIFFS)"** (ตั้งแต่ fw 1.1.0 · 10 ธ.ค.) · fw 1.1.0 = 1.22 MB (62% ของ 1.9 MB) เหลือที่ให้ TLS/HTTP OTA ภายหลัง · ระบบไม่ใช้ SPIFFS
เปลี่ยน partition ผ่าน OTA ไม่ได้ ต้องแฟลช USB · arduino-cli: `--fqbn esp32:esp32:esp32:PartitionScheme=min_spiffs`

### อัปเดตจากแดชบอร์ด (แบบดึง · fw 1.3.0 ขึ้นไป · ไม่ต้องอยู่วงเดียวกับตู้)

> ⚠️ **ใช้เฉพาะช่วงทดสอบเท่านั้น (ผู้ใช้สั่ง 10 ธ.ค. 69) · ติดตั้งจริงต้องเอาออก** ทั้งเฟิร์มแวร์ (`handleOtaCmd` / `runPullOta` / subscribe `aiids/cmd/ota`), Backend (`backend/app/firmware.py` + `include_router` ใน `main.py` + ส่วน firmware ใน `esp32_link.py` + env `OTA_BASE_URL`), หน้าเว็บ (`FirmwareCard` ใน `Esp32Tab.tsx`) และ topic OTA ใน `mosquitto/acl` · **espota (หัวข้อด้านบน) เก็บไว้ใช้ตอนติดตั้งจริงได้**

ตู้อยู่หลังเราเตอร์/hotspot เครื่องอื่นส่งเข้าไปหาตู้ไม่ได้ แต่ตู้ต่อออกไปหา broker ได้ → ให้ตู้ดาวน์โหลดเอง
1. Arduino IDE → Sketch → **Export Compiled Binary** (partition Minimal SPIFFS) ได้ไฟล์ `aiids_box.ino.bin`
2. แดชบอร์ด → ตั้งค่า → ตู้ควบคุม → การ์ด **อัปเดตเฟิร์มแวร์ตู้** → เลือกไฟล์ → อัปโหลด (PIN)
   Backend ตรวจว่าเป็นเฟิร์มแวร์ตู้จากเครื่องหมาย `AIIDS_FW=<รุ่น>` ในไฟล์ (ค่าคงที่ `FW_MARK` ห้ามลบ)
3. กด **ส่งอัปเดตไปที่ตู้** (PIN) → Backend ส่ง `aiids/cmd/ota` พร้อมลิงก์ใช้ครั้งเดียว อายุ 10 นาที (`<OTA_BASE_URL>/fw/<token>.bin`) และ SHA-256
4. ตู้ดาวน์โหลดผ่าน HTTPS (ตรวจใบรับรองด้วย CA bundle ในตัว) → ตรวจ SHA-256 → ติดตั้ง → รีบูต (ประมาณ 1 นาที)
5. รุ่นใหม่ต้องต่อ Backend ได้ใน **5 นาที** ไม่งั้นตู้ **ย้อนกลับรุ่นเดิมเอง** (rollback · ใช้กับ espota ด้วย) · ได้ยิน Backend แล้วขึ้น `[fw] รุ่นใหม่ต่อ Backend ได้ ยืนยันใช้รุ่นนี้`

กติกา: ไซเรนดังอยู่ = ไม่รับคำสั่ง · มีคำสั่งไซเรนเข้ามาระหว่างดาวน์โหลด = เลิกอัปเดต (ไซเรนสำคัญกว่า) · คำสั่งเก่ากว่า 120 วิ ทิ้ง
เครื่องแม่ข่ายต้องตั้ง env `OTA_BASE_URL` = ลิงก์ https ที่ตู้เข้าถึงได้ (เช่น `<ลิงก์ Funnel>`)
hotspot ของคอมที่เปิด Tailscale ตอบชื่อ `*.ts.net` เป็น 100.x ที่ตู้ไปไม่ถึง → ตู้เปลี่ยนไปถาม DNS สาธารณะ (1.1.1.1 / 8.8.8.8) ระหว่างดาวน์โหลดเอง
ทดสอบจริง 10 ธ.ค. 69: 1.3.0 → 1.3.1 ผ่าน hotspot คอม + Funnel ใช้เวลา ~56 วิ ยืนยันรุ่นใหม่แล้ว · **ยังไม่ได้ทดสอบกรณีย้อนกลับ (rollback) จริง**

## Watchdog (fw 1.4.0 · เล่มบทที่ 3 ข้อ 3.3.10 (5))

Task Watchdog ของ ESP32 ดู `loop()`: ค้างเกิน **30 วิ** → ชิปรีเซ็ตตัวเอง · ระหว่างรีเซ็ตขารีเลย์เป็น input รีเลย์ (active LOW + pull-up) จึงตัด ไซเรนดับ แล้วบูตใหม่ตั้ง HIGH ก่อนเสมอ
หลังบูตตู้ส่งสาเหตุใน heartbeat (`reset`) และ event `boot` · งานที่ยาวเกิน 30 วิ (OTA ทั้งสองแบบ) ป้อน Watchdog เองระหว่างทาง
ทดสอบจริง 10 ธ.ค. 69: คำสั่ง `hang` → รีเซ็ตเองใน 30 วิ → บูตกลับ ต่อ MQTT ได้ → รายงาน `task_wdt` ถึง Backend

## วัดผลบทที่ 4

**ผลจริง 10 ธ.ค. 69 (บอร์ดเปล่า ยังไม่ต่อรีเลย์ · ตู้ต่อ hotspot คอม → SSH tunnel → broker บนเซิร์ฟเวอร์):** ทดสอบไซเรนจากแดชบอร์ด 5 ครั้ง ได้ ack ครบ เวลาตัดสิน→ack 141 / 200 / 145 / 149 / 280 ms (เฉลี่ย 183 ms ผ่านเกณฑ์ ≤ 2 วิ) · คำสั่ง off ได้ ack ครบ · ไซเรนดับเองตามเวลาที่สั่ง

**ผลจริง 18 ธ.ค. 69 (ตู้จริง fw 1.5.1 · ต่อรีเลย์ ไซเรน MOSFET INA219 แล้ว):** ไซเรนดัง · ack 184 ms · กระแสที่เสียงเต็ม 279 mA
**หรี่เสียงยังไม่ได้ผล:** ที่ PWM 1 kHz สั่ง 10% ยังกิน 239 mA เสียงแทบไม่ลด · fw 1.5.3 ลดเหลือ 100 Hz แล้ว แต่ยังไม่ได้วัดกับไซเรน → ใช้งานจริงให้ตั้งระดับ 10

- **เวลาสั่งไซเรน (เกณฑ์ ≤ 2 วิ):** Backend บันทึกเวลาตั้งแต่ตัดสินเปิดไซเรนถึงได้ ack ใน log บรรทัด `esp32 ack … ตัดสิน→ack N ms` และใน heartbeat metrics `siren_cmd_ms` (หน้าสุขภาพระบบ)
- **ESP32 ส่ง LINE เมื่อเครื่องแม่ข่ายเงียบ:** `docker compose stop api` แล้วจับเวลาถึง LINE เข้า (ควรประมาณ 2 นาที)
- **ไซเรนไม่ดังตอนบูต:** รีเซ็ต/ถอดเสียบไฟ 20 รอบ นับครั้งที่รีเลย์คลิก (ต้องเป็น 0)

## ยังไม่ได้ทำ

- ไซเรนกล้องสำรองกับ C320WS ใช้เสียงเตือนในตัวกล้อง (`setAlertConfig`) ดังเป็นช่วง ๆ เฉพาะเมื่อมีอะไรขยับ · ยังไม่ได้ทดสอบครบเส้นทาง ตู้ไม่ตอบ → ไซเรนกล้องดัง
- ack ของ ESP32 ส่งเป็น QoS 0 (PubSubClient ส่ง QoS 1 ไม่ได้) · Backend ส่งคำสั่งซ้ำแทน
- วัดกระแสและฟังเสียงที่ PWM 100 Hz ระดับ 1 / 5 / 10
- นับว่ารีเลย์คลิกตอนบูตไหม (20 รอบ)
