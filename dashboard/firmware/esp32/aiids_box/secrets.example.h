// คัดลอกไฟล์นี้เป็น secrets.h (อยู่โฟลเดอร์เดียวกัน) แล้วใส่ค่าจริง · secrets.h ไม่เข้า git
// ถ้าไม่มี secrets.h เฟิร์มแวร์จะใช้ไฟล์นี้ (ค่าว่าง = ทำงานแบบออฟไลน์ ทดสอบผ่าน Serial ได้อย่างเดียว)
#pragma once

#define WIFI_SSID   ""          // ชื่อ Wi-Fi บ้าน (2.4 GHz เท่านั้น ESP32 ใช้ 5 GHz ไม่ได้)
#define WIFI_PASS   ""

#define MQTT_HOST   ""          // IP ของเครื่องแม่ข่ายที่รัน Mosquitto เช่น "192.168.1.10"
#define MQTT_PORT   8283        // broker aiids-mqtt (1883/8883 เป็นของกลุ่มอื่น)
#define MQTT_USER   "esp32"     // ตรงกับบัญชีใน mosquitto/passwd
#define MQTT_PASS   ""

// LINE Messaging API: ใช้ตอนไม่ได้ยินสัญญาณจากเครื่องแม่ข่ายเกิน 2 นาที · ว่าง = ไม่ส่ง
#define LINE_TOKEN  ""          // Channel access token (long-lived)
#define LINE_TO     ""          // userId/groupId ผู้รับ คั่นด้วย , ถ้ามีหลายคน (ค่าเดียวกับ LINE_TO ของ Backend)

// อัปเดตเฟิร์มแวร์ทาง Wi-Fi (OTA) · ว่าง = ปิด OTA (ต้องเสียบ USB เท่านั้น)
#define OTA_PASS    ""

// รหัส Wi-Fi "aiids-box-setup" ของหน้าตั้งค่าผ่านมือถือ (≥ 8 ตัว) · ว่าง = ใช้ OTA_PASS · ทั้งคู่ว่าง = ไม่เปิดหน้าตั้งค่า
// Wi-Fi และ MQTT ด้านบนเป็นแค่ค่าตั้งต้นตอนบูตครั้งแรก หลังจากนั้นแก้ผ่านหน้าตั้งค่าได้ ไม่ต้องแฟลชใหม่
#define PORTAL_PASS ""

#define DEVICE_NAME "aiids-box"
