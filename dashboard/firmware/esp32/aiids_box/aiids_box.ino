// AI-IDS ตู้ควบคุม (ESP32 DevKit 30 ขา) · รับคำสั่งไซเรนจาก Backend ผ่าน MQTT + ตอบ ack + heartbeat
// ไม่ตัดสินเหตุเอง (ตัดเซ็นเซอร์/Local Mode แล้ว 21 ต.ค. 69) · ไซเรนดับเองที่ 180 วินาทีเสมอ
// ถ้าไม่ได้ยิน Backend เกิน 2 นาที ส่ง LINE เอง 1 ครั้งต่อรอบ (ใช้ได้เฉพาะตอนเน็ตยังออกได้)
//
// ไลบรารี: PubSubClient (Nick O'Leary) · ArduinoJson 7 (Benoit Blanchon) · บอร์ด: esp32 by Espressif 3.x → "ESP32 Dev Module"
//
// Wi-Fi/MQTT ตั้งผ่านมือถือได้ (10 ธ.ค. 69): ต่อ Wi-Fi ไม่ได้เกิน 60 วิ → เปิด Wi-Fi "aiids-box-setup"
// ต่อด้วยมือถือแล้วหน้าตั้งค่าเด้งเอง (หรือเปิด http://192.168.4.1) · จำ Wi-Fi ได้ 5 ชุด เลือกตัวที่สัญญาณแรงสุด
// ค่าเก็บใน NVS ของบอร์ด · ค่าใน secrets.h ใช้เป็นค่าตั้งต้นตอนบูตครั้งแรก (หรือหลังคำสั่ง forget)

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
#ifndef PORTAL_PASS
#define PORTAL_PASS ""   // รหัส Wi-Fi หน้าตั้งค่า (≥ 8 ตัว) · ว่าง = ใช้ OTA_PASS
#endif

#include <WiFi.h>
#include <Preferences.h>
#include <WebServer.h>
#include <DNSServer.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <ArduinoOTA.h>
#include <Update.h>
#include "mbedtls/sha256.h"
#include "esp_ota_ops.h"
#include "lwip/dns.h"
#include "esp_task_wdt.h"
#include <time.h>
#include "driver/gpio.h"
#include <Wire.h>

#define FW_VERSION "1.5.3"
// เครื่องหมายให้ Backend ตรวจว่าไฟล์ .bin เป็นเฟิร์มแวร์ตู้นี้และอ่านรุ่น (firmware.py) · ห้ามลบ
const char FW_MARK[] = "AIIDS_FW=" FW_VERSION;

// ---------- ขา (ไฟล์วงจรตู้ + ตัดสิน 22 ต.ค./6 พ.ย. 69) ----------
const int PIN_SIREN   = 27;  // รีเลย์ไซเรน Active LOW (ย้ายจาก 26 · 18 ธ.ค. · ขา 26 ของบอร์ดในตู้ดึงลงได้แค่ 0.4 V รีเลย์ไม่สับ)
const int PIN_RELAY2  = 26;  // ขาไซเรนเดิม ไม่ใช้แล้ว ตั้ง HIGH = ปิดตลอด
const int LED_POWER   = 16;  // ไฟเลี้ยง: ติดเมื่อเฟิร์มแวร์ทำงาน
const int LED_WIFI    = 17;
const int LED_MQTT    = 18;
const int LED_SIREN   = 19;  // กะพริบขณะไซเรนดัง (ย้ายจาก 32 · 8 ธ.ค.)
const int PIN_BUTTON  = 25;  // ปุ่มปิดไซเรนในตู้ (แบบ B) INPUT_PULLUP กด = LOW
const int PIN_VOLUME  = 33;  // PWM → MOSFET AOD4184 ฝั่ง GND ของไซเรน (ปรับเสียง · fw 1.5.0 · 11 ธ.ค.)
const int PIN_SDA     = 21;  // INA219 วัดกระแสไซเรน
const int PIN_SCL     = 22;

// ปรับเสียง: รีเลย์ยังเป็นตัวตัดไฟหลัก (กันดังตอนบูต) · MOSFET แค่ลดเสียงตอนไซเรนเปิด
// ยังไม่ได้ต่อ MOSFET = สายดำไซเรนเข้า GND ตรง → ขา 33 ไม่มีผลอะไร ดังเต็มเหมือนเดิม
// ⚠️ ต่อ MOSFET แล้วต้องใช้ fw ≥ 1.5.0 เสมอ (รุ่นเก่าไม่ขับขา 33 → ไซเรนเงียบ)
const uint32_t PWM_FREQ_HZ  = 1000;    // ออปโต้บนโมดูล MOSFET ปิดช้า · 20 kHz แล้วสั่ง 50% ได้กระแส 81% (18 ธ.ค.)
const uint8_t  PWM_BITS     = 12;      // 12 บิต: ตั้งได้ 20 Hz–19 kHz
const uint8_t  INA_ADDR     = 0x40;
const float    INA_SHUNT_OHM = 0.1f;   // R100 บนโมดูลทั่วไป
const uint32_t CURRENT_DELAY_MS = 800; // รอไซเรนดังเต็มที่ก่อนวัด

// ยังไม่ได้ติดปุ่ม → 0 = ไม่อ่านขา 25 เลย (กันสัญญาณรบกวนปิดไซเรน) · ติดปุ่มแล้วเปลี่ยนเป็น 1
#define USE_SILENCE_BUTTON 0

const uint32_t SIREN_MAX_S       = 180;      // ดับเองเสมอ ไม่ขึ้นกับคำสั่ง off
const uint32_t CMD_TTL_DEFAULT_S = 30;       // คำสั่ง on ที่เก่ากว่านี้ทิ้ง (กันดังย้อนหลังตอนต่อใหม่)
const uint32_t HEARTBEAT_MS      = 5000;
const uint32_t BACKEND_LOST_MS   = 120000;   // 2 นาที → ส่ง LINE
const uint32_t LINE_RETRY_MS     = 60000;
const uint32_t BUTTON_HOLD_MS    = 1000;     // กดค้าง ≥ 1 วินาทีถึงนับ
const uint32_t WIFI_RETRY_MS     = 15000;    // สแกนหา Wi-Fi ที่จำไว้ใหม่ทุก 15 วิ
const uint32_t PORTAL_AFTER_MS   = 60000;    // ต่อ Wi-Fi ไม่ได้นานเท่านี้ → เปิดหน้าตั้งค่า
const int      MAX_NETS          = 5;
const int      MAX_SEEN          = 15;
const uint32_t OTA_STALL_MS      = 20000;    // ดาวน์โหลดเฟิร์มแวร์แล้วไม่มีข้อมูลมานานเท่านี้ = ล้มเหลว
const uint32_t FW_VERIFY_MS      = 300000;   // รุ่นใหม่ต้องต่อ Backend ได้ใน 5 นาที ไม่งั้นย้อนกลับรุ่นเดิม
// Watchdog (เล่มบทที่ 3 ข้อ 3.3.10 (5)): loop() ค้างเกินนี้ → ชิปรีเซ็ตตัวเอง · ตอนรีเซ็ตขารีเลย์เป็น input
// รีเลย์ (active LOW + pull-up) จึงตัด → ไซเรนดับ แล้วบูตใหม่ตั้ง HIGH ก่อนเสมอ (relaySafeInit)
// 30 วิ: นานกว่างานที่บล็อกนานสุดตามปกติ (ส่ง LINE ≤ ~10 วิ, ต่อ MQTT ≤ ~6 วิ) · งานยาว (OTA) ป้อนเองระหว่างทาง
const uint32_t WDT_TIMEOUT_MS    = 30000;

// ---------- MQTT topics (ต้องตรงกับ backend/app/esp32_link.py) ----------
const char* T_CMD_SIREN = "aiids/cmd/siren";      // Backend → ESP32 (ห้าม retain)
const char* T_ALIVE     = "aiids/backend/alive";  // Backend → ESP32 ทุก 5 วินาที
const char* T_HB        = "aiids/esp32/heartbeat";
const char* T_STATUS    = "aiids/esp32/status";   // online/offline (LWT) retained
const char* T_ACK       = "aiids/esp32/ack";
const char* T_EVENT     = "aiids/esp32/event";
const char* T_CMD_OTA   = "aiids/cmd/ota";        // Backend → ESP32: ดาวน์โหลดเฟิร์มแวร์ใหม่ (ห้าม retain)
const char* T_OTA       = "aiids/esp32/ota";      // ESP32 → Backend: ความคืบหน้าการอัปเดต

WiFiClient net;
PubSubClient mqtt(net);

bool     sirenOn = false;
uint8_t  sirenDuty = 100;          // % ที่ป้อนไซเรน (100 = เต็ม ไม่ PWM)
uint32_t sirenStartMs = 0;
bool     currentSent = true;       // วัดกระแสรอบนี้แล้วหรือยัง
bool     inaOk = false;            // เจอ INA219 บน I2C ตอนบูต
float    lastMa = -1, lastBusV = -1;
uint32_t sirenUntilMs = 0;
String   sirenBy = "";
uint32_t lastHbMs = 0, lastMqttTryMs = 0, lastWifiTryMs = 0;
uint32_t lastAliveMs = 0;          // 0 = ยังไม่เคยได้ยิน · นับจากบูต
bool     backendLostNotified = false;
uint32_t lastLineTryMs = 0;
uint32_t buttonDownMs = 0;
bool     otaReady = false, otaBusy = false;
// อัปเดตแบบดึง (HTTP OTA): รับคำสั่งใน callback แล้วไปทำใน loop() (ห้ามดาวน์โหลดใน callback ของ MQTT)
bool     pullPending = false, pullBusy = false;
String   pullId, pullUrl, pullSha;
uint32_t pullSize = 0;
bool     fwUnverified = false;     // รุ่นนี้เพิ่งลงผ่าน OTA ยังไม่ยืนยันว่าใช้งานได้
// นับการหลุด (fw 1.4.1 · 11 ธ.ค. ตู้หลุด MQTT 74 ครั้งใน 11 ชม. ไม่รู้ว่าหลุด Wi-Fi หรือแค่ TCP) · ส่งใน heartbeat
volatile uint32_t wifiDrops = 0;   // นับจากบูต
volatile uint8_t  wifiReason = 0;  // wifi_err_reason_t ล่าสุด (เช่น 200 BEACON_TIMEOUT, 8 ASSOC_LEAVE)
uint32_t mqttDrops = 0;            // หลุดทั้งที่ Wi-Fi ยังต่ออยู่หรือไม่ก็ได้
int      mqttLastState = 0;        // PubSubClient state() ตอนหลุด (-4 timeout, -3 lost, -2 connect fail)
bool     mqttWasUp = false;

// ค่าที่ตั้งผ่านหน้าเว็บได้ (โหลดจาก NVS)
Preferences prefs;
String   netSsid[MAX_NETS], netPass[MAX_NETS];
String   netHost[MAX_NETS];        // MQTT host ของ Wi-Fi นี้ · ว่าง = ใช้ค่ากลาง
uint16_t netPort[MAX_NETS];        // 0 = ใช้ค่ากลาง
int      netCount = 0;
char     mqttHost[64] = "";        // ค่ากลาง
uint16_t mqttPort = 1883;
char     activeHost[64] = "";      // ที่ใช้จริงตอนนี้ (ตาม Wi-Fi ที่ต่ออยู่)
uint16_t activePort = 0;
char     mqttUser[32] = "";
char     mqttPass[64] = "";

WebServer web(80);
DNSServer dns;
bool     portalOn = false, portalForced = false, portalRefused = false;
uint32_t wifiDownSinceMs = 0;
String   seenSsid[MAX_SEEN];       // Wi-Fi ที่สแกนเจอล่าสุด (แสดงในหน้าตั้งค่า)
int      seenCount = 0;

String recentIds[8];
bool   recentOk[8];
int    recentPos = 0;

// ---------- รีเลย์: ตั้ง HIGH ก่อนเป็น output กันไซเรนดังตอนบูต ----------
void relaySafeInit() {
  const gpio_num_t pins[] = {GPIO_NUM_26, GPIO_NUM_27};
  for (gpio_num_t p : pins) {
    gpio_set_level(p, 1);
    gpio_set_direction(p, GPIO_MODE_OUTPUT);
  }
  pinMode(PIN_SIREN, OUTPUT);  digitalWrite(PIN_SIREN, HIGH);
  pinMode(PIN_RELAY2, OUTPUT); digitalWrite(PIN_RELAY2, HIGH);
  gpio_set_drive_capability((gpio_num_t)PIN_SIREN, GPIO_DRIVE_CAP_3);   // แรงขับสูงสุด: ออปโต้รีเลย์ใช้ไฟ 3.3 V มีแรงดันเหลือน้อย
}

bool timeSynced() { return time(nullptr) > 1700000000; }

void publishJson(const char* topic, JsonDocument& doc, bool retain = false) {
  if (!mqtt.connected()) return;
  char buf[384];
  size_t n = serializeJson(doc, buf, sizeof(buf));
  mqtt.publish(topic, (const uint8_t*)buf, n, retain);
}

void sendEvent(const char* type, const char* detail = nullptr) {
  JsonDocument d;
  d["type"] = type;
  d["siren"] = sirenOn;
  d["uptime_s"] = millis() / 1000;
  if (detail) d["detail"] = detail;
  publishJson(T_EVENT, d);
  Serial.printf("[event] %s %s\n", type, detail ? detail : "");
}

// ---------- ปรับเสียง (MOSFET) + วัดกระแส (INA219) ----------
uint32_t pwmHz = PWM_FREQ_HZ;

// เปลี่ยนความถี่ตามคำสั่ง (pwm_hz · fw 1.5.3) ไว้หาค่าที่หรี่ไซเรนตัวนี้ได้จริง · ตั้งไม่สำเร็จ = กลับค่าเดิม
void setPwmHz(uint32_t hz) {
  hz = constrain(hz, (uint32_t)20, (uint32_t)19000);
  if (hz == pwmHz) return;
  if (ledcChangeFrequency(PIN_VOLUME, hz, PWM_BITS)) pwmHz = hz;
  else {
    Serial.printf("[pwm] ตั้ง %lu Hz ไม่ได้ ใช้ %lu Hz ต่อ\n", (unsigned long)hz, (unsigned long)pwmHz);
    ledcChangeFrequency(PIN_VOLUME, pwmHz, PWM_BITS);
  }
}

void volumeWrite(uint8_t pct) {
  if (pct > 100) pct = 100;
  ledcWrite(PIN_VOLUME, pct >= 100 ? (1 << PWM_BITS) : (uint32_t)pct * ((1 << PWM_BITS) - 1) / 100);
}

bool inaWrite(uint8_t reg, uint16_t v) {
  Wire.beginTransmission(INA_ADDR);
  Wire.write(reg); Wire.write(v >> 8); Wire.write(v & 0xFF);
  return Wire.endTransmission() == 0;
}

bool inaRead(uint8_t reg, int16_t& out) {
  Wire.beginTransmission(INA_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(INA_ADDR, (uint8_t)2) != 2) return false;
  out = (int16_t)((Wire.read() << 8) | Wire.read());
  return true;
}

void inaSetup() {
  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setTimeOut(20);
  // 32V · ±320mV · bus 12 บิต · shunt เฉลี่ย 128 ครั้ง (~68 ms ครอบ PWM 20 kHz หลายพันรอบ) · วัดต่อเนื่อง
  inaOk = inaWrite(0x00, 0x39FF);
  Serial.printf("[ina219] %s\n", inaOk ? "พร้อม" : "ไม่พบ (ยังไม่ได้ต่อ = ข้ามการวัดกระแส)");
}

bool readCurrent() {
  int16_t sh, bus;
  if (!inaOk || !inaRead(0x01, sh) || !inaRead(0x02, bus)) { lastMa = lastBusV = -1; return false; }
  lastMa = sh * 0.01f / INA_SHUNT_OHM;          // LSB 10 µV → mA
  lastBusV = ((uint16_t)bus >> 3) * 0.004f;     // LSB 4 mV
  return true;
}

void sendCurrent() {
  JsonDocument d;
  d["type"] = "siren_current";
  d["ina"] = readCurrent();
  d["ma"] = roundf(lastMa * 10) / 10;
  d["bus_v"] = roundf(lastBusV * 100) / 100;
  d["duty"] = sirenDuty;
  d["pwm_hz"] = pwmHz;
  d["siren"] = sirenOn;
  publishJson(T_EVENT, d);
  Serial.printf("[ina219] ไซเรน %.1f mA %.2f V (duty %u%%)\n", lastMa, lastBusV, sirenDuty);
}

void setSiren(bool on, uint32_t seconds, const char* by, uint8_t duty) {
  if (on) {
    if (seconds == 0 || seconds > SIREN_MAX_S) seconds = SIREN_MAX_S;
    if (duty < 1 || duty > 100) duty = 100;
    sirenDuty = duty;
    volumeWrite(duty);                 // ตั้งระดับก่อนรีเลย์ต่อ ไม่ให้ดังเต็มแวบหนึ่ง
    digitalWrite(PIN_SIREN, LOW);
    sirenStartMs = millis();
    currentSent = false;
    sirenOn = true;
    sirenUntilMs = millis() + seconds * 1000UL;
    sirenBy = by;
    Serial.printf("[siren] ON %lus by %s\n", (unsigned long)seconds, by);
  } else {
    digitalWrite(PIN_SIREN, HIGH);
    volumeWrite(0);
    currentSent = true;
    digitalWrite(LED_SIREN, LOW);
    if (sirenOn) Serial.printf("[siren] OFF by %s\n", by);
    sirenOn = false;
    sirenBy = "";
  }
}

uint32_t sirenLeftS() {
  if (!sirenOn) return 0;
  int32_t left = (int32_t)(sirenUntilMs - millis());
  return left > 0 ? (left + 999) / 1000 : 0;
}

void sendHeartbeat() {
  JsonDocument d;
  d["fw"] = FW_VERSION;
  d["uptime_s"] = millis() / 1000;
  d["rssi"] = WiFi.RSSI();
  d["ip"] = WiFi.localIP().toString();
  d["ssid"] = WiFi.SSID();
  d["siren"] = sirenOn;
  d["siren_left_s"] = sirenLeftS();
  d["free_heap"] = ESP.getFreeHeap();
  d["time_synced"] = timeSynced();
  d["backend_seen_s"] = lastAliveMs ? (millis() - lastAliveMs) / 1000 : -1;
  d["button"] = USE_SILENCE_BUTTON == 1;
  d["ota"] = otaReady;
  d["reset"] = resetReason();   // สาเหตุบูตครั้งล่าสุด (task_wdt = Watchdog รีเซ็ต)
  d["wifi_drops"] = wifiDrops;
  d["wifi_reason"] = wifiReason;
  d["mqtt_drops"] = mqttDrops;
  d["mqtt_state"] = mqttLastState;
  d["ina"] = inaOk;
  d["duty"] = sirenDuty;
  if (sirenOn && readCurrent()) { d["siren_ma"] = roundf(lastMa * 10) / 10; d["bus_v"] = roundf(lastBusV * 100) / 100; }
  publishJson(T_HB, d);
}

// ---------- คำสั่งไซเรน ----------
int findRecent(const String& id) {
  for (int i = 0; i < 8; i++) if (recentIds[i] == id) return i;
  return -1;
}

void ack(const char* cmdId, bool ok, const char* reason, uint32_t rxMs) {
  JsonDocument d;
  d["cmd_id"] = cmdId;
  d["ok"] = ok;
  if (reason) d["reason"] = reason;
  d["siren"] = sirenOn;
  d["siren_left_s"] = sirenLeftS();
  d["duty"] = sirenDuty;
  d["handle_ms"] = millis() - rxMs;
  publishJson(T_ACK, d);
}

void handleSirenCmd(const uint8_t* payload, unsigned int len) {
  uint32_t rx = millis();
  JsonDocument d;
  if (deserializeJson(d, payload, len)) { Serial.println("[cmd] JSON ผิดรูปแบบ"); return; }
  const char* id = d["cmd_id"] | "";
  const char* action = d["action"] | "";
  if (!*id) { Serial.println("[cmd] ไม่มี cmd_id"); return; }

  int r = findRecent(id);   // ส่งซ้ำ (QoS1/backend ส่งใหม่) → ตอบผลเดิม ไม่ทำซ้ำ
  if (r >= 0) { ack(id, recentOk[r], "duplicate", rx); return; }

  bool ok = true;
  const char* reason = nullptr;
  if (strcmp(action, "on") == 0) {
    double issued = d["issued_at"] | 0.0;
    uint32_t ttl = d["ttl_s"] | CMD_TTL_DEFAULT_S;
    if (timeSynced() && issued > 0 && (double)time(nullptr) - issued > ttl) {
      ok = false; reason = "stale";
    } else {
      if (!sirenOn) setPwmHz(d["pwm_hz"] | PWM_FREQ_HZ);
      setSiren(true, d["max_s"] | SIREN_MAX_S, d["source"] | "backend", d["duty"] | 100);
    }
  } else if (strcmp(action, "off") == 0) {
    setSiren(false, 0, "backend", 0);
  } else {
    ok = false; reason = "bad_action";
  }
  recentIds[recentPos] = id; recentOk[recentPos] = ok; recentPos = (recentPos + 1) % 8;
  Serial.printf("[cmd] %s %s → %s\n", id, action, ok ? "ok" : reason);
  ack(id, ok, reason, rx);
}

// ---------- อัปเดตเฟิร์มแวร์แบบดึง (Backend firmware.py) ----------
void otaReport(const char* id, const char* st, int pct = 0, const char* reason = nullptr) {
  JsonDocument d;
  d["cmd_id"] = id;
  d["state"] = st;
  d["pct"] = pct;
  if (reason) d["reason"] = reason;
  d["fw"] = FW_VERSION;
  publishJson(T_OTA, d);
  if (strcmp(st, "downloading") != 0 || pct == 0) Serial.printf("[ota-pull] %s %d%% %s\n", st, pct, reason ? reason : "");
}

void handleOtaCmd(const uint8_t* payload, unsigned int len) {
  JsonDocument d;
  if (deserializeJson(d, payload, len)) return;
  const char* id = d["cmd_id"] | "";
  const char* url = d["url"] | "";
  const char* sha = d["sha256"] | "";
  uint32_t size = d["size"] | 0;
  double issued = d["issued_at"] | 0.0;
  const char* why = nullptr;
  if (!*id) return;
  if (pullPending || pullBusy || otaBusy) why = "busy";
  else if (sirenOn) why = "siren_on";                                   // ไซเรนสำคัญกว่า
  else if (strncmp(url, "https://", 8) != 0) why = "bad_url";
  else if (strlen(sha) != 64) why = "bad_sha";
  else if (size == 0 || !esp_ota_get_next_update_partition(NULL) || size > esp_ota_get_next_update_partition(NULL)->size) why = "bad_size";  // ใหญ่กว่าช่อง OTA
  else if (timeSynced() && issued > 0 && (double)time(nullptr) - issued > 120) why = "stale";
  if (why) { otaReport(id, "rejected", 0, why); return; }
  pullId = id; pullUrl = url; pullSha = sha; pullSize = size;
  pullPending = true;
}

// hotspot ของคอมที่เปิด Tailscale ตอบชื่อ *.ts.net เป็น 100.64–127.x ซึ่งตู้ไปไม่ถึง (ใช้ได้เฉพาะเครื่องที่มี Tailscale)
// → ระหว่างดาวน์โหลดถาม DNS สาธารณะแทน แล้วคืนค่าเดิม
bool dnsSwapped = false;
IPAddress dnsOld0, dnsOld1;
void avoidTailscaleDns(const String& url) {
  int s = url.indexOf("://") + 3, e = s;
  while (e < (int)url.length() && url[e] != ':' && url[e] != '/') e++;
  String host = url.substring(s, e);
  IPAddress ip;
  if (!WiFi.hostByName(host.c_str(), ip) || !(ip[0] == 100 && (ip[1] & 0xC0) == 64)) return;
  dnsOld0 = WiFi.dnsIP(0); dnsOld1 = WiFi.dnsIP(1);
  WiFi.setDNS(IPAddress(1, 1, 1, 1), IPAddress(8, 8, 8, 8));
  dns_clear_cache();
  dnsSwapped = true;
  Serial.printf("[ota-pull] %s ได้ที่อยู่ Tailscale %s → ใช้ DNS สาธารณะ\n", host.c_str(), ip.toString().c_str());
}
void restoreDns() {
  if (!dnsSwapped) return;
  WiFi.setDNS(dnsOld0, dnsOld1);
  dns_clear_cache();
  dnsSwapped = false;
}

void pullFail(const char* reason) {
  restoreDns();
  if (Update.isRunning()) Update.abort();
  otaReport(pullId.c_str(), "fail", 0, reason);
  pullBusy = false;
}

void runPullOta() {
  pullPending = false;
  pullBusy = true;
  otaReport(pullId.c_str(), "downloading", 0);
  WiFiClientSecure tls;
  tls.useBuiltinCACertBundle();          // ตรวจใบรับรอง HTTPS · ความถูกต้องของไฟล์ตรวจด้วย SHA-256 อีกชั้น
  HTTPClient http;
  http.setTimeout(15000);
  avoidTailscaleDns(pullUrl);
  if (!http.begin(tls, pullUrl)) { pullFail("http_begin"); return; }
  int code = http.GET();
  if (code != 200) { http.end(); pullFail((String("http_") + code).c_str()); return; }
  int len = http.getSize();
  if (len != (int)pullSize) { http.end(); pullFail("size_mismatch"); return; }
  if (!Update.begin(pullSize, U_FLASH)) { http.end(); pullFail("no_space"); return; }

  mbedtls_sha256_context ctx;
  mbedtls_sha256_init(&ctx);
  mbedtls_sha256_starts(&ctx, 0);
  NetworkClient* stream = http.getStreamPtr();
  static uint8_t buf[2048];
  uint32_t got = 0, lastData = millis();
  int lastPct = 0;
  const char* why = nullptr;
  while (got < pullSize) {
    if (sirenOn) { why = "siren_on"; break; }                         // มีคำสั่งไซเรนเข้ามาระหว่างดาวน์โหลด → เลิก
    if (!http.connected() && !stream->available()) { why = "disconnected"; break; }
    size_t n = stream->available();
    if (n) {
      n = stream->readBytes(buf, min(n, sizeof(buf)));
      if (Update.write(buf, n) != n) { why = "flash_write"; break; }
      mbedtls_sha256_update(&ctx, buf, n);
      got += n;
      lastData = millis();
      int pct = (int)((uint64_t)got * 100 / pullSize);
      if (pct >= lastPct + 10) { lastPct = pct - pct % 10; otaReport(pullId.c_str(), "downloading", lastPct); }
    } else if (millis() - lastData > OTA_STALL_MS) { why = "timeout"; break; }
    else delay(2);
    esp_task_wdt_reset();                                             // ดาวน์โหลดนานเกิน 30 วิได้ ป้อน Watchdog เอง
    mqtt.loop();                                                      // รับคำสั่งไซเรน/ส่ง keepalive ระหว่างดาวน์โหลด
    if (millis() - lastHbMs >= HEARTBEAT_MS) { lastHbMs = millis(); sendHeartbeat(); }
    digitalWrite(LED_MQTT, (millis() / 100) % 2);
  }
  http.end();
  restoreDns();
  uint8_t sum[32];
  mbedtls_sha256_finish(&ctx, sum);
  mbedtls_sha256_free(&ctx);
  if (why) { pullFail(why); return; }
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", sum[i]);
  if (!pullSha.equalsIgnoreCase(hex)) { pullFail("sha256"); return; }
  if (!Update.end(true)) { pullFail(Update.errorString()); return; }
  otaReport(pullId.c_str(), "ok", 100);
  for (int i = 0; i < 10; i++) { mqtt.loop(); delay(50); }
  Serial.println("[ota-pull] ติดตั้งแล้ว รีบูตเป็นรุ่นใหม่");
  setSiren(false, 0, "ota", 0);
  mqtt.disconnect();
  delay(200);
  ESP.restart();
}

// รุ่นที่เพิ่งลงผ่าน OTA: core จะไม่ยืนยันให้เอง (ดู initArduino) · ยืนยันเมื่อได้ยิน Backend ไม่งั้นย้อนกลับรุ่นเดิม
extern "C" bool verifyRollbackLater() { return true; }

void checkNewFirmware() {
  if (!fwUnverified) return;
  if (mqtt.connected() && lastAliveMs) {
    esp_ota_mark_app_valid_cancel_rollback();
    fwUnverified = false;
    Serial.println("[fw] รุ่นใหม่ต่อ Backend ได้ ยืนยันใช้รุ่นนี้");
    sendEvent("fw_confirmed", FW_VERSION);
  } else if (millis() > FW_VERIFY_MS) {
    Serial.println("[fw] รุ่นใหม่ต่อ Backend ไม่ได้ใน 5 นาที → ย้อนกลับรุ่นเดิม");
    esp_ota_mark_app_invalid_rollback_and_reboot();
    fwUnverified = false;   // ถ้าย้อนไม่ได้ (ไม่มีรุ่นเดิม) ใช้รุ่นนี้ต่อ
  }
}

void onMqtt(char* topic, byte* payload, unsigned int len) {
  if (strcmp(topic, T_CMD_SIREN) == 0) handleSirenCmd(payload, len);
  else if (strcmp(topic, T_CMD_OTA) == 0) handleOtaCmd(payload, len);
  else if (strcmp(topic, T_ALIVE) == 0) {
    if (backendLostNotified) Serial.println("[backend] กลับมาแล้ว");
    lastAliveMs = millis();
    if (lastAliveMs == 0) lastAliveMs = 1;
    backendLostNotified = false;
  }
}

// ---------- LINE (ทางสำรองเมื่อเครื่องแม่ข่ายเงียบ) ----------
bool sendLine(const String& text) {
  if (strlen(LINE_TOKEN) == 0 || strlen(LINE_TO) == 0) { Serial.println("[line] ไม่มี token/ผู้รับ ข้าม"); return true; }
  if (WiFi.status() != WL_CONNECTED) return false;
  WiFiClientSecure tls;
  tls.useBuiltinCACertBundle();
  HTTPClient http;
  http.setTimeout(8000);
  if (!http.begin(tls, "https://api.line.me/v2/bot/message/multicast")) return false;
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Authorization", String("Bearer ") + LINE_TOKEN);
  JsonDocument d;
  JsonArray to = d["to"].to<JsonArray>();
  String all = LINE_TO;
  int start = 0;
  while (start <= (int)all.length()) {
    int comma = all.indexOf(',', start);
    if (comma < 0) comma = all.length();
    String one = all.substring(start, comma); one.trim();
    if (one.length()) to.add(one);
    start = comma + 1;
  }
  JsonObject m = d["messages"].to<JsonArray>().add<JsonObject>();
  m["type"] = "text";
  m["text"] = text;
  String body; serializeJson(d, body);
  int code = http.POST(body);
  http.end();
  Serial.printf("[line] HTTP %d\n", code);
  return code == 200;
}

void checkBackendLost() {
  uint32_t ref = lastAliveMs ? lastAliveMs : 1;   // ยังไม่เคยได้ยิน = นับจากบูต
  if (millis() - ref < BACKEND_LOST_MS || backendLostNotified) return;
  if (lastLineTryMs && millis() - lastLineTryMs < LINE_RETRY_MS) return;
  lastLineTryMs = millis();
  Serial.println("[backend] เงียบเกิน 2 นาที → ส่ง LINE");
  if (sendLine("[ระบบขัดข้อง] ตู้ควบคุมไม่ได้รับสัญญาณจากเครื่องแม่ข่ายเกิน 2 นาที "
               "ระหว่างนี้ระบบอาจไม่ได้ตรวจจับผู้บุกรุก กรุณาตรวจสอบเครื่องแม่ข่าย")) {
    backendLostNotified = true;
    sendEvent("backend_lost_line");
  }
}

// ---------- ค่าตั้ง (NVS) ----------
String key(const char* p, int i) { return String(p) + i; }

void loadConfig() {
  prefs.begin("aiids", false);
  if (!prefs.getBool("init", false)) {   // บูตครั้งแรก (หรือหลัง forget) → ใช้ค่าใน secrets.h
    int n = 0;
    if (strlen(WIFI_SSID)) { prefs.putString("s0", WIFI_SSID); prefs.putString("p0", WIFI_PASS); n = 1; }
    prefs.putInt("n", n);
    prefs.putString("mh", MQTT_HOST);
    prefs.putUShort("mp", MQTT_PORT);
    prefs.putString("mu", MQTT_USER);
    prefs.putString("mw", MQTT_PASS);
    prefs.putBool("init", true);
    Serial.println("[config] บูตครั้งแรก ใช้ค่าจาก secrets.h");
  }
  netCount = constrain(prefs.getInt("n", 0), 0, MAX_NETS);
  for (int i = 0; i < netCount; i++) {
    netSsid[i] = prefs.getString(key("s", i).c_str(), "");
    netPass[i] = prefs.getString(key("p", i).c_str(), "");
    netHost[i] = prefs.isKey(key("h", i).c_str()) ? prefs.getString(key("h", i).c_str(), "") : String("");
    netPort[i] = prefs.isKey(key("q", i).c_str()) ? prefs.getUShort(key("q", i).c_str(), 0) : 0;
  }
  prefs.getString("mh", mqttHost, sizeof(mqttHost));
  mqttPort = prefs.getUShort("mp", 1883);
  prefs.getString("mu", mqttUser, sizeof(mqttUser));
  prefs.getString("mw", mqttPass, sizeof(mqttPass));
}

void saveNets() {
  prefs.putInt("n", netCount);
  for (int i = 0; i < MAX_NETS; i++) {
    if (i < netCount) {
      prefs.putString(key("s", i).c_str(), netSsid[i]);
      prefs.putString(key("p", i).c_str(), netPass[i]);
      prefs.putString(key("h", i).c_str(), netHost[i]);
      prefs.putUShort(key("q", i).c_str(), netPort[i]);
    } else {
      prefs.remove(key("s", i).c_str());
      prefs.remove(key("p", i).c_str());
      prefs.remove(key("h", i).c_str());
      prefs.remove(key("q", i).c_str());
    }
  }
}

// ---------- หน้าตั้งค่า (captive portal) ----------
String esc(const String& s) {
  String o;
  for (char c : s) {
    if (c == '<') o += "&lt;"; else if (c == '>') o += "&gt;";
    else if (c == '&') o += "&amp;"; else if (c == '"') o += "&quot;";
    else o += c;
  }
  return o;
}

void rememberScan(int n) {
  seenCount = 0;
  for (int i = 0; i < n && seenCount < MAX_SEEN; i++) {
    String s = WiFi.SSID(i);
    if (!s.length()) continue;
    bool dup = false;
    for (int j = 0; j < seenCount; j++) if (seenSsid[j] == s) dup = true;
    if (!dup) seenSsid[seenCount++] = s;
  }
}

const char* PAGE_HEAD =
  "<!doctype html><html lang=th><meta charset=utf-8>"
  "<meta name=viewport content='width=device-width,initial-scale=1'><title>ตั้งค่าตู้ AI-IDS</title>"
  "<style>body{font-family:sans-serif;max-width:480px;margin:auto;padding:14px;background:#f4f4f5;color:#111}"
  "fieldset{background:#fff;border:0;border-radius:16px;margin:0 0 14px;padding:12px 14px}"
  "legend{font-weight:bold;padding:0}input[type=text],input[type=password],input[type=number]"
  "{width:100%;padding:9px;margin:4px 0 10px;box-sizing:border-box;border:1px solid #ccc;border-radius:10px}"
  "button{padding:11px 20px;background:#111;color:#fff;border:0;border-radius:22px;font-size:15px}"
  "small{color:#666}.ok{color:#15803d}</style>";

void handleRoot() {
  String h = PAGE_HEAD;
  h += "<h2>ตั้งค่าตู้ควบคุม AI-IDS</h2><p><small>fw " FW_VERSION " · Wi-Fi ตอนนี้: ";
  h += WiFi.status() == WL_CONNECTED ? "<b class=ok>" + esc(WiFi.SSID()) + "</b>" : String("ยังไม่ได้ต่อ");
  h += " · MQTT: ";
  h += mqtt.connected() ? "<b class=ok>ต่อแล้ว</b>" : String("ยังไม่ได้ต่อ");
  h += "</small></p><form method=post action=/save>";

  h += "<fieldset><legend>Wi-Fi ที่จำไว้ (สูงสุด 5)</legend>";
  if (!netCount) h += "<small>ยังไม่มี</small>";
  for (int i = 0; i < netCount; i++) {
    String n = String(i);
    h += "<p><b>" + esc(netSsid[i]) + "</b> <label><input type=checkbox name=del" + n + "> ลบ</label><br>"
         "MQTT host ของ Wi-Fi นี้<input type=text name=h" + n + " value=\"" + esc(netHost[i]) +
         "\" placeholder='ว่าง = ใช้ค่ากลาง'>port<input type=number name=q" + n + " value=\"" +
         (netPort[i] ? String(netPort[i]) : String("")) + "\" placeholder='ว่าง = ใช้ค่ากลาง'></p>";
  }
  h += "<small>บอร์ดเลือก Wi-Fi ที่สัญญาณแรงที่สุดเอง แล้วใช้ MQTT host ของ Wi-Fi นั้น</small></fieldset>";

  h += "<fieldset><legend>เพิ่ม/แก้ Wi-Fi (2.4 GHz เท่านั้น)</legend>"
       "<input type=text name=ssid list=nets placeholder='ชื่อ Wi-Fi' autocomplete=off><datalist id=nets>";
  for (int i = 0; i < seenCount; i++) h += "<option value=\"" + esc(seenSsid[i]) + "\">";
  h += "</datalist><input type=password name=pass placeholder='รหัส Wi-Fi'>"
       "MQTT host<input type=text name=nh placeholder='ว่าง = ใช้ค่ากลาง'>"
       "port<input type=number name=nq placeholder='ว่าง = ใช้ค่ากลาง'>"
       "<small>ชื่อซ้ำกับที่จำไว้ = เปลี่ยนรหัสของอันเดิม · ครบ 5 แล้วอันเก่าสุดถูกลบ</small></fieldset>";

  h += "<fieldset><legend>MQTT ค่ากลาง (ใช้กับ Wi-Fi ที่ไม่ได้ตั้ง host เอง)</legend>host<input type=text name=mh value=\"" + esc(mqttHost) +
       "\">port<input type=number name=mp value=" + String(mqttPort) +
       ">ผู้ใช้<input type=text name=mu value=\"" + esc(mqttUser) +
       "\">รหัส<input type=password name=mw placeholder='เว้นว่าง = ใช้รหัสเดิม'></fieldset>";
  h += "<button>บันทึกแล้วรีบูต</button></form>";
  web.send(200, "text/html; charset=utf-8", h);
}

void sendMsg(int code, const String& msg) {
  web.send(code, "text/html; charset=utf-8",
           String(PAGE_HEAD) + "<p>" + msg + "</p><p><a href=/>กลับ</a></p>");
}

void handleSave() {
  String s = web.arg("ssid"); s.trim();
  String p = web.arg("pass");
  String mh = web.arg("mh"); mh.trim();
  String mu = web.arg("mu"); mu.trim();
  String mw = web.arg("mw");
  long mp = web.arg("mp").toInt();
  if (s.length() > 32) return sendMsg(400, "ชื่อ Wi-Fi ยาวเกิน 32 ตัว");
  if (p.length() > 63 || (p.length() > 0 && p.length() < 8)) return sendMsg(400, "รหัส Wi-Fi ต้อง 8–63 ตัว (หรือเว้นว่างถ้าไม่มีรหัส)");
  if (mh.length() >= sizeof(mqttHost) || mu.length() >= sizeof(mqttUser) || mw.length() >= sizeof(mqttPass))
    return sendMsg(400, "ค่า MQTT ยาวเกิน");
  if (mp < 1 || mp > 65535) return sendMsg(400, "port ต้องอยู่ระหว่าง 1–65535");

  // host/port ต่อ Wi-Fi: ตรวจทั้งหมดก่อน ค่อยเขียน (ผิดอันเดียว = ไม่บันทึกอะไรเลย)
  String eh[MAX_NETS]; long eq[MAX_NETS];
  for (int i = 0; i < netCount; i++) {
    eh[i] = web.arg("h" + String(i)); eh[i].trim();
    eq[i] = web.arg("q" + String(i)).toInt();
    if (eh[i].length() >= sizeof(activeHost)) return sendMsg(400, "MQTT host ของ " + esc(netSsid[i]) + " ยาวเกิน");
    if (eq[i] < 0 || eq[i] > 65535) return sendMsg(400, "port ของ " + esc(netSsid[i]) + " ต้องอยู่ระหว่าง 1–65535");
  }
  String nh = web.arg("nh"); nh.trim();
  long nq = web.arg("nq").toInt();
  if (nh.length() >= sizeof(activeHost)) return sendMsg(400, "MQTT host ยาวเกิน");
  if (nq < 0 || nq > 65535) return sendMsg(400, "port ต้องอยู่ระหว่าง 1–65535");

  int keep = 0;
  for (int i = 0; i < netCount; i++) {
    if (web.hasArg("del" + String(i))) continue;
    netSsid[keep] = netSsid[i]; netPass[keep] = netPass[i];
    netHost[keep] = eh[i]; netPort[keep] = (uint16_t)eq[i];
    keep++;
  }
  netCount = keep;
  if (s.length()) {
    int idx = -1;
    for (int i = 0; i < netCount; i++) if (netSsid[i] == s) idx = i;
    if (idx < 0) {
      if (netCount >= MAX_NETS) {   // เต็ม → ทิ้งอันแรก (เก่าสุด)
        for (int i = 1; i < netCount; i++) {
          netSsid[i - 1] = netSsid[i]; netPass[i - 1] = netPass[i];
          netHost[i - 1] = netHost[i]; netPort[i - 1] = netPort[i];
        }
        netCount--;
      }
      idx = netCount++;
      netHost[idx] = ""; netPort[idx] = 0;
    }
    netSsid[idx] = s; netPass[idx] = p;
    if (nh.length()) netHost[idx] = nh;   // แก้รหัสอันเดิมโดยเว้น host ว่าง = คง host เดิม
    if (nq) netPort[idx] = (uint16_t)nq;
  }
  saveNets();
  if (mh.length()) prefs.putString("mh", mh);
  prefs.putUShort("mp", (uint16_t)mp);
  if (mu.length()) prefs.putString("mu", mu);
  if (mw.length()) prefs.putString("mw", mw);

  Serial.println("[portal] บันทึกค่าแล้ว รีบูต");
  sendMsg(200, "บันทึกแล้ว กำลังรีบูต… ไฟ Wi-Fi ที่ตู้ติดค้าง = ต่อได้แล้ว");
  delay(800);
  setSiren(false, 0, "portal", 0);
  ESP.restart();
}

const char* portalPass() { return strlen(PORTAL_PASS) ? PORTAL_PASS : OTA_PASS; }

void startPortal(bool forced) {
  if (portalOn) { portalForced |= forced; return; }
  if (strlen(portalPass()) < 8) {   // ห้ามเปิดแบบไม่มีรหัส: คนแถวบ้านจะเปลี่ยน MQTT ให้ตู้ไปฟังเครื่องอื่นได้
    if (!portalRefused) Serial.println("[portal] ไม่เปิด: ตั้ง PORTAL_PASS หรือ OTA_PASS (≥ 8 ตัว) ใน secrets.h ก่อน");
    portalRefused = true;
    return;
  }
  WiFi.disconnect();
  WiFi.mode(WIFI_AP_STA);
  rememberScan(WiFi.scanNetworks());   // สแกนก่อนเปิด AP (สแกนตอนมีมือถือต่ออยู่ หน้าเว็บจะหลุด)
  WiFi.scanDelete();
  String ap = String(DEVICE_NAME) + "-setup";
  WiFi.softAP(ap.c_str(), portalPass());
  dns.start(53, "*", WiFi.softAPIP());
  web.begin();
  portalOn = true; portalForced = forced;
  Serial.printf("[portal] เปิด Wi-Fi \"%s\" แล้ว → ต่อด้วยมือถือ แล้วเปิด http://%s\n",
                ap.c_str(), WiFi.softAPIP().toString().c_str());
}

void stopPortal() {
  web.stop();
  dns.stop();
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  portalOn = false; portalForced = false;
  Serial.println("[portal] ปิดหน้าตั้งค่า (ต่อ Wi-Fi ได้แล้ว)");
}

// ---------- เครือข่าย ----------
// สแกนแบบไม่บล็อก แล้วต่อ Wi-Fi ที่จำไว้ตัวที่แรงที่สุด · loop ไม่หยุด (ตัวจับเวลาไซเรนยังทำงาน)
void wifiLoop() {
  bool up = WiFi.status() == WL_CONNECTED;
  if (portalOn) { dns.processNextRequest(); web.handleClient(); }
  digitalWrite(LED_WIFI, up ? HIGH : (portalOn ? (millis() / 500) % 2 : LOW));   // กะพริบ = เปิดหน้าตั้งค่าอยู่

  if (up) {
    wifiDownSinceMs = 0;
    if (portalOn && !portalForced && WiFi.softAPgetStationNum() == 0) stopPortal();
    return;
  }
  // ห้ามใช้ millis() | 1: ถ้า millis เป็นเลขคู่ ค่าจะเกินเวลาปัจจุบัน 1 ms → ลบแล้วติดลบวนเป็นค่ามหาศาล → หน้าตั้งค่าเปิดทันที
  if (!wifiDownSinceMs) { wifiDownSinceMs = millis(); if (!wifiDownSinceMs) wifiDownSinceMs = 1; }
  if (!portalOn && (netCount == 0 || millis() - wifiDownSinceMs >= PORTAL_AFTER_MS)) startPortal(false);
  if (netCount == 0) return;
  if (portalOn && WiFi.softAPgetStationNum() > 0) return;   // มีคนกำลังตั้งค่า อย่าสแกน

  int sc = WiFi.scanComplete();
  if (sc == WIFI_SCAN_RUNNING) return;
  if (sc >= 0) {
    rememberScan(sc);
    int best = -1, bestRssi = -1000;
    for (int i = 0; i < sc; i++)
      for (int j = 0; j < netCount; j++)
        if (WiFi.SSID(i) == netSsid[j] && WiFi.RSSI(i) > bestRssi) { best = j; bestRssi = WiFi.RSSI(i); }
    WiFi.scanDelete();
    if (best >= 0) {
      Serial.printf("[wifi] เชื่อมต่อ %s (%d dBm) ...\n", netSsid[best].c_str(), bestRssi);
      WiFi.begin(netSsid[best].c_str(), netPass[best].c_str());
    } else {
      Serial.println("[wifi] ไม่พบ Wi-Fi ที่จำไว้ในบริเวณนี้");
    }
    lastWifiTryMs = millis();
    return;
  }
  if (lastWifiTryMs && millis() - lastWifiTryMs < WIFI_RETRY_MS) return;
  lastWifiTryMs = millis();
  WiFi.disconnect();          // ยกเลิกการต่อที่ค้างอยู่ก่อนสแกน
  WiFi.scanNetworks(true);    // async
}

// เลือก MQTT host ตาม Wi-Fi ที่ต่ออยู่ (ตั้งไว้ต่อ Wi-Fi ก่อน ไม่มีค่อยใช้ค่ากลาง)
void pickMqttServer() {
  String host = mqttHost;
  uint16_t port = mqttPort;
  String ssid = WiFi.SSID();
  for (int i = 0; i < netCount; i++) {
    if (netSsid[i] != ssid) continue;
    if (netHost[i].length()) host = netHost[i];
    if (netPort[i]) port = netPort[i];
    break;
  }
  if (host != activeHost || port != activePort) {
    strlcpy(activeHost, host.c_str(), sizeof(activeHost));
    activePort = port;
    mqtt.setServer(activeHost, activePort);   // PubSubClient เก็บแค่ pointer → ต้องเป็น buffer ที่อยู่ตลอด
  }
}

void mqttLoop() {
  if (mqtt.connected()) { mqtt.loop(); mqttWasUp = true; digitalWrite(LED_MQTT, HIGH); return; }
  digitalWrite(LED_MQTT, LOW);
  if (mqttWasUp) {
    mqttWasUp = false;
    mqttDrops++;
    mqttLastState = mqtt.state();
    Serial.printf("[mqtt] หลุด state=%d wifi=%s rssi=%d\n", mqttLastState,
                  WiFi.status() == WL_CONNECTED ? "up" : "down", WiFi.RSSI());
  }
  if (WiFi.status() != WL_CONNECTED) return;
  if (lastMqttTryMs && millis() - lastMqttTryMs < 3000) return;
  lastMqttTryMs = millis();
  pickMqttServer();
  if (strlen(activeHost) == 0) return;
  String cid = String(DEVICE_NAME) + "-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  Serial.printf("[mqtt] เชื่อมต่อ %s:%u ...\n", activeHost, activePort);
  if (mqtt.connect(cid.c_str(), mqttUser, mqttPass, T_STATUS, 1, true, "offline")) {
    mqtt.publish(T_STATUS, "online", true);
    mqtt.subscribe(T_CMD_SIREN, 1);
    mqtt.subscribe(T_ALIVE, 0);
    mqtt.subscribe(T_CMD_OTA, 1);
    Serial.println("[mqtt] เชื่อมต่อแล้ว");
    sendHeartbeat();
    static bool bootReported = false;   // บอก Backend ครั้งเดียวต่อการบูตว่าบูตเพราะอะไร (ใช้ใน log/บทที่ 4)
    if (!bootReported) { bootReported = true; sendEvent("boot", resetReason()); }
  } else {
    Serial.printf("[mqtt] ไม่สำเร็จ state=%d\n", mqtt.state());
  }
}

void otaSetup() {
  if (strlen(OTA_PASS) == 0) return;   // ไม่มีรหัส = ไม่เปิด OTA (ใครอยู่ใน Wi-Fi ก็แฟลชทับได้)
  ArduinoOTA.setHostname(DEVICE_NAME);
  ArduinoOTA.setPassword(OTA_PASS);
  ArduinoOTA.onStart([]() { otaBusy = true; setSiren(false, 0, "ota", 0); Serial.println("[ota] เริ่ม"); });
  ArduinoOTA.onEnd([]() { Serial.println("[ota] เสร็จ รีบูต"); });
  ArduinoOTA.onError([](ota_error_t e) { otaBusy = false; Serial.printf("[ota] ผิดพลาด %u\n", e); });
  ArduinoOTA.onProgress([](unsigned int, unsigned int) { esp_task_wdt_reset(); });   // อัปโหลดนานเกิน 30 วิได้
}

// ---------- Watchdog ----------
const char* resetReason() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON:  return "power_on";
    case ESP_RST_SW:       return "software";
    case ESP_RST_PANIC:    return "panic";
    case ESP_RST_INT_WDT:  return "int_wdt";
    case ESP_RST_TASK_WDT: return "task_wdt";
    case ESP_RST_WDT:      return "wdt";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_DEEPSLEEP: return "deepsleep";
    case ESP_RST_EXT:      return "ext_pin";
    default:               return "other";
  }
}

void wdtSetup() {
  // core เปิด Task Watchdog ไว้แล้ว (5 วิ ดูแค่ idle task ของ CPU0) → ขยายเป็น 30 วิ แล้วให้ดู loop() ด้วย
  esp_task_wdt_config_t c = {};
  c.timeout_ms = WDT_TIMEOUT_MS;
  c.idle_core_mask = 1 << 0;
  c.trigger_panic = true;          // ค้าง = รีเซ็ตชิป (ไม่ใช่แค่พิมพ์เตือน)
  if (esp_task_wdt_reconfigure(&c) != ESP_OK) esp_task_wdt_init(&c);
  enableLoopWDT();                 // main.cpp ป้อนให้เองทุกรอบหลัง loop() จบ
  Serial.printf("[wdt] เปิด Watchdog %lu วิ · บูตครั้งนี้เพราะ %s\n", (unsigned long)(WDT_TIMEOUT_MS / 1000), resetReason());
}

// ---------- คำสั่งทาง Serial (ทดสอบบนโต๊ะ ไม่ต้องมี Wi-Fi) ----------
void printStatus() {
  Serial.printf("fw=%s uptime=%lus wifi=%s ssid=%s ip=%s rssi=%d mqtt=%s(%s:%u) siren=%s left=%lus time=%s backend_seen=%lds ota=%s portal=%s button=%d heap=%u\n",
    FW_VERSION, (unsigned long)(millis() / 1000),
    WiFi.status() == WL_CONNECTED ? "up" : "down", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str(), WiFi.RSSI(),
    mqtt.connected() ? "up" : "down", activeHost, activePort, sirenOn ? "ON" : "off", (unsigned long)sirenLeftS(),
    timeSynced() ? "synced" : "no", lastAliveMs ? (long)((millis() - lastAliveMs) / 1000) : -1L,
    otaReady ? "on" : "off", portalOn ? "on" : "off", USE_SILENCE_BUTTON, ESP.getFreeHeap());
  if (inaOk && readCurrent()) Serial.printf("ina219: %.1f mA %.2f V · duty=%u%%\n", lastMa, lastBusV, sirenDuty);
  else Serial.println("ina219: ไม่พบ");
}

void printWifiList() {
  Serial.printf("[config] Wi-Fi ที่จำไว้ %d ชุด:\n", netCount);
  for (int i = 0; i < netCount; i++)
    Serial.printf("  %d. %s → MQTT %s:%u\n", i + 1, netSsid[i].c_str(),
                  netHost[i].length() ? netHost[i].c_str() : mqttHost, netPort[i] ? netPort[i] : mqttPort);
  Serial.printf("[config] MQTT ค่ากลาง %s:%u ผู้ใช้ %s\n", mqttHost, mqttPort, mqttUser);
}

void ledTest() {
  const int leds[] = {LED_POWER, LED_WIFI, LED_MQTT, LED_SIREN};
  for (int l : leds) { digitalWrite(l, HIGH); delay(400); digitalWrite(l, LOW); }
  digitalWrite(LED_POWER, HIGH);
  Serial.println("[led] ทดสอบครบ 4 ดวง (16 → 17 → 18 → 19)");
}

void serialLoop() {
  static String line;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c != '\n') { if (line.length() < 64) line += c; continue; }
    line.trim();
    if (line == "status") printStatus();
    else if (line.startsWith("siren")) {
      int s = line.substring(5).toInt();
      setSiren(true, s > 0 ? s : 3, "serial", 100);
      sendEvent("serial_siren");
    }
    else if (line == "off") { setSiren(false, 0, "serial", 0); sendEvent("serial_off"); }
    else if (line == "led") ledTest();
    else if (line == "reboot") ESP.restart();
    else if (line == "hang") {     // ทดสอบ Watchdog (บทที่ 4): ค้างจงใจ ต้องรีเซ็ตเองใน ~30 วิ แล้ว status ขึ้น reset=task_wdt
      Serial.println("[wdt] ทดสอบ: ค้างจงใจ รอ Watchdog รีเซ็ต ...");
      while (true) {}
    }
    else if (line == "wifi") printWifiList();
    else if (line == "portal") startPortal(true);
    else if (line == "forget") {   // ล้างค่าที่ตั้งผ่านหน้าเว็บ กลับไปใช้ secrets.h
      prefs.clear();
      Serial.println("[config] ล้างแล้ว รีบูต → ใช้ค่าจาก secrets.h");
      delay(200); ESP.restart();
    }
    else if (line.length()) Serial.println("คำสั่ง: status | wifi | portal | forget | siren [วินาที] | off | led | reboot | hang");
    line = "";
  }
}

// ---------- หลัก ----------
void setup() {
  relaySafeInit();   // ต้องเป็นบรรทัดแรก
  ledcAttach(PIN_VOLUME, PWM_FREQ_HZ, PWM_BITS);
  volumeWrite(0);
  const int leds[] = {LED_POWER, LED_WIFI, LED_MQTT, LED_SIREN};
  for (int l : leds) { pinMode(l, OUTPUT); digitalWrite(l, LOW); }
  digitalWrite(LED_POWER, HIGH);
#if USE_SILENCE_BUTTON
  pinMode(PIN_BUTTON, INPUT_PULLUP);
#endif

  Serial.begin(115200);
  delay(200);
  Serial.printf("\nAI-IDS ตู้ควบคุม fw %s · พิมพ์ status เพื่อดูสถานะ\n", FW_MARK + 9);
  esp_ota_img_states_t st;
  if (esp_ota_get_state_partition(esp_ota_get_running_partition(), &st) == ESP_OK && st == ESP_OTA_IMG_PENDING_VERIFY) {
    fwUnverified = true;
    Serial.println("[fw] รุ่นนี้เพิ่งลงผ่าน OTA · ต้องต่อ Backend ได้ใน 5 นาที ไม่งั้นย้อนกลับรุ่นเดิม");
  }

  inaSetup();
  loadConfig();
  printWifiList();

  WiFi.persistent(false);         // ไม่ให้ core เขียนรหัส Wi-Fi ซ้ำลง flash เอง (เราเก็บเองใน NVS)
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(DEVICE_NAME);
  WiFi.setAutoReconnect(false);   // wifiLoop เลือก Wi-Fi เอง
  // ปิดโหมดประหยัดไฟ Wi-Fi (ค่าเริ่มต้นเปิด): ตู้ใช้ไฟบ้าน ไม่ต้องประหยัด · modem sleep ทำให้รับคำสั่งช้า/หลุดกับเราเตอร์บางรุ่น
  WiFi.setSleep(false);
  WiFi.onEvent([](WiFiEvent_t, WiFiEventInfo_t info) {
    wifiDrops++;
    wifiReason = info.wifi_sta_disconnected.reason;
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  configTime(0, 0, "pool.ntp.org", "time.google.com");

  web.on("/", HTTP_GET, handleRoot);
  web.on("/save", HTTP_POST, handleSave);
  web.onNotFound([]() {           // captive portal: ทุก URL ไปหน้าตั้งค่า (มือถือจะเด้งหน้าเอง)
    web.sendHeader("Location", String("http://") + WiFi.softAPIP().toString() + "/", true);
    web.send(302, "text/plain", "");
  });

  pickMqttServer();
  mqtt.setCallback(onMqtt);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(15);
  mqtt.setSocketTimeout(3);
  otaSetup();
  wdtSetup();   // ท้ายสุดของ setup (ก่อนหน้านี้ไม่มีงานที่ค้างนาน)
}

void loop() {
  serialLoop();
  wifiLoop();

  if (strlen(OTA_PASS) && WiFi.status() == WL_CONNECTED) {
    if (!otaReady) { ArduinoOTA.begin(); otaReady = true; Serial.println("[ota] พร้อม"); }
    ArduinoOTA.handle();
  }
  if (otaBusy) return;

  mqttLoop();
  checkNewFirmware();
  if (pullPending && !sirenOn) runPullOta();

  if (sirenOn) {
    if ((int32_t)(millis() - sirenUntilMs) >= 0) { setSiren(false, 0, "timeout", 0); sendEvent("auto_off"); }
    else digitalWrite(LED_SIREN, (millis() / 250) % 2);
    if (sirenOn && !currentSent && inaOk && millis() - sirenStartMs >= CURRENT_DELAY_MS) { currentSent = true; sendCurrent(); }
  }

#if USE_SILENCE_BUTTON
  if (digitalRead(PIN_BUTTON) == LOW) {
    if (!buttonDownMs) buttonDownMs = millis();
    if (sirenOn && millis() - buttonDownMs >= BUTTON_HOLD_MS) {
      setSiren(false, 0, "button", 0);
      sendEvent("local_silence");
    }
  } else buttonDownMs = 0;
#endif

  if (millis() - lastHbMs >= HEARTBEAT_MS) { lastHbMs = millis(); sendHeartbeat(); }
  checkBackendLost();
  delay(5);
}
