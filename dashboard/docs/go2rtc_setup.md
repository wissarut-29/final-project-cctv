# ติดตั้ง go2rtc สำหรับ AI-IDS

go2rtc เป็นตัวเดียวที่ต่อกล้อง Tapo (กล้องรับคนต่อพร้อมกันได้น้อย) · Backend, ตัวอัดคลิป, ตัวฟังเสียงไซเรน และภาพสดในแดชบอร์ด อ่านต่อจาก go2rtc ทั้งหมด

**เครื่องแม่ข่ายใช้ร่วมกับกลุ่มอื่น:** API และ RTSP ของ go2rtc ต้องฟังเฉพาะ `127.0.0.1` และมีรหัสทั้งคู่ · หน้าเว็บดูภาพผ่าน `/api/v1/go2rtc/...` ของ Backend (ต้องล็อกอิน) ไม่ต้องเปิดพอร์ตเพิ่ม

## 1. สร้างไฟล์ตั้งค่า

```bash
mkdir -p ~/aiids-go2rtc
nano ~/aiids-go2rtc/go2rtc.yaml
chmod 600 ~/aiids-go2rtc/go2rtc.yaml
```

```yaml
# พอร์ตใน container: api 1984 → host 127.0.0.1:8284 · rtsp 8554 → host 127.0.0.1:8285
api:
  listen: ":1984"
  username: "<ผู้ใช้ API>"
  password: "<รหัส API>"
rtsp:
  listen: ":8554"
  username: "<ผู้ใช้ RTSP>"
  password: "<รหัส RTSP>"
webrtc:
  listen: ""          # ปิด (ไม่ publish พอร์ต 8555)
srtp:
  listen: ""
log:
  level: info
streams:
  # เพิ่ม/ลบกล้องจากแดชบอร์ดได้ (ตั้งค่า → กล้อง) · หรือใส่เองตรงนี้
  # บัญชีกล้อง = Camera Account ที่ตั้งในแอป Tapo (ไม่ใช่บัญชี TP-Link)
  front:
    - rtsp://<ผู้ใช้กล้อง>:<รหัสกล้อง>@<ip กล้อง>:554/stream1
```

รหัสกล้องอยู่ในไฟล์นี้เท่านั้น ไม่เก็บในฐานข้อมูล ไม่ส่งกลับหน้าเว็บ และห้าม commit ไฟล์นี้

## 2. รัน go2rtc (Docker)

```bash
docker run -d --name aiids-go2rtc --restart unless-stopped \
  -p 127.0.0.1:8284:1984 -p 127.0.0.1:8285:8554 \
  -v ~/aiids-go2rtc:/config \
  alexxit/go2rtc:1.10.0 go2rtc -config /config/go2rtc.yaml
```

ใช้พอร์ต 8284/8285 ในช่วง 8200–8299 ของทีม · ห้าม `-p 8284:1984` แบบไม่มี `127.0.0.1` (จะเปิดออกทุกการ์ดเครือข่าย)

## 3. ตั้งค่า Backend (`env/api.env`)

```ini
GO2RTC_URL=http://127.0.0.1:8284
GO2RTC_USER=<ผู้ใช้ API>
GO2RTC_PASSWORD=<รหัส API>
GO2RTC_RTSP=rtsp://<ผู้ใช้ RTSP>:<รหัส RTSP>@127.0.0.1:8285
# ว่าง = ค้นหากล้องในวง /24 ของการ์ดที่ออกเน็ต · ใส่เองได้ เช่น 192.168.1.0/24
CAMERA_SCAN_SUBNET=
# ว่าง = อ่านสตรีม front จาก go2rtc (อัดคลิป + ฟังเสียงไซเรน)
CAMERA_RTSP_URL=
```

## 4. ตรวจ

```bash
curl -s -u '<ผู้ใช้ API>:<รหัส API>' http://127.0.0.1:8284/api/streams   # ต้องเห็น front
ss -ltnp | grep -E '8284|8285'                                         # ต้องเป็น 127.0.0.1 เท่านั้น
```

แล้วเปิดแดชบอร์ด → กล้อง ต้องเห็นภาพสด
