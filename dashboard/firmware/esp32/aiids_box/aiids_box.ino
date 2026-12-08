// AI-IDS ตู้ควบคุม (ESP32 DevKit 30 ขา) · รับคำสั่งไซเรนจาก Backend ผ่าน MQTT + ตอบ ack + heartbeat
// ไม่ตัดสินเหตุเอง (ตัดเซ็นเซอร์/Local Mode แล้ว 21 ต.ค. 69) · ไซเรนดับเองที่ 180 วินาทีเสมอ
// ถ้าไม่ได้ยิน Backend เกิน 2 นาที ส่ง LINE เอง 1 ครั้งต่อรอบ (ใช้ได้เฉพาะตอนเน็ตยังออกได้)
//
// ไลบรารี: PubSubClient (Nick O'Leary) · ArduinoJson 7 (Benoit Blanchon) · บอร์ด: esp32 by Espressif 3.x → "ESP32 Dev Module"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <ArduinoOTA.h>
#include <time.h>
#include "driver/gpio.h"

#define FW_VERSION "1.0.0"

// ---------- ขา (ไฟล์วงจรตู้ + ตัดสิน 22 ต.ค./6 พ.ย. 69) ----------
const int PIN_SIREN   = 26;  // รีเลย์ไซเรน Active LOW
const int PIN_RELAY2  = 27;  // รีเลย์ตัวที่ 2 (สปอตไลต์ ตัดแล้ว) ตั้ง HIGH = ปิดตลอด
const int LED_POWER   = 16;  // ไฟเลี้ยง: ติดเมื่อเฟิร์มแวร์ทำงาน
const int LED_WIFI    = 17;
const int LED_MQTT    = 18;
const int LED_SIREN   = 19;  // กะพริบขณะไซเรนดัง (ย้ายจาก 32 · 8 ธ.ค.)
const int PIN_BUTTON  = 25;  // ปุ่มปิดไซเรนในตู้ (แบบ B) INPUT_PULLUP กด = LOW

// ยังไม่ได้ติดปุ่ม → 0 = ไม่อ่านขา 25 เลย (กันสัญญาณรบกวนปิดไซเรน) · ติดปุ่มแล้วเปลี่ยนเป็น 1
#define USE_SILENCE_BUTTON 0

const uint32_t SIREN_MAX_S       = 180;      // ดับเองเสมอ ไม่ขึ้นกับคำสั่ง off
const uint32_t CMD_TTL_DEFAULT_S = 30;       // คำสั่ง on ที่เก่ากว่านี้ทิ้ง (กันดังย้อนหลังตอนต่อใหม่)
const uint32_t HEARTBEAT_MS      = 5000;
const uint32_t BACKEND_LOST_MS   = 120000;   // 2 นาที → ส่ง LINE
const uint32_t LINE_RETRY_MS     = 60000;
const uint32_t BUTTON_HOLD_MS    = 1000;     // กดค้าง ≥ 1 วินาทีถึงนับ

// ---------- MQTT topics (ต้องตรงกับ backend/app/esp32_link.py) ----------
const char* T_CMD_SIREN = "aiids/cmd/siren";      // Backend → ESP32 (ห้าม retain)
const char* T_ALIVE     = "aiids/backend/alive";  // Backend → ESP32 ทุก 5 วินาที
const char* T_HB        = "aiids/esp32/heartbeat";
const char* T_STATUS    = "aiids/esp32/status";   // online/offline (LWT) retained
const char* T_ACK       = "aiids/esp32/ack";
const char* T_EVENT     = "aiids/esp32/event";

WiFiClient net;
PubSubClient mqtt(net);

bool     sirenOn = false;
uint32_t sirenUntilMs = 0;
String   sirenBy = "";
uint32_t lastHbMs = 0, lastMqttTryMs = 0, lastWifiTryMs = 0;
uint32_t lastAliveMs = 0;          // 0 = ยังไม่เคยได้ยิน · นับจากบูต
bool     backendLostNotified = false;
uint32_t lastLineTryMs = 0;
uint32_t buttonDownMs = 0;
bool     otaReady = false, otaBusy = false;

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

void setSiren(bool on, uint32_t seconds, const char* by) {
  if (on) {
    if (seconds == 0 || seconds > SIREN_MAX_S) seconds = SIREN_MAX_S;
    digitalWrite(PIN_SIREN, LOW);
    sirenOn = true;
    sirenUntilMs = millis() + seconds * 1000UL;
    sirenBy = by;
    Serial.printf("[siren] ON %lus by %s\n", (unsigned long)seconds, by);
  } else {
    digitalWrite(PIN_SIREN, HIGH);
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
  d["siren"] = sirenOn;
  d["siren_left_s"] = sirenLeftS();
  d["free_heap"] = ESP.getFreeHeap();
  d["time_synced"] = timeSynced();
  d["backend_seen_s"] = lastAliveMs ? (millis() - lastAliveMs) / 1000 : -1;
  d["button"] = USE_SILENCE_BUTTON == 1;
  d["ota"] = otaReady;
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
      setSiren(true, d["max_s"] | SIREN_MAX_S, d["source"] | "backend");
    }
  } else if (strcmp(action, "off") == 0) {
    setSiren(false, 0, "backend");
  } else {
    ok = false; reason = "bad_action";
  }
  recentIds[recentPos] = id; recentOk[recentPos] = ok; recentPos = (recentPos + 1) % 8;
  Serial.printf("[cmd] %s %s → %s\n", id, action, ok ? "ok" : reason);
  ack(id, ok, reason, rx);
}

void onMqtt(char* topic, byte* payload, unsigned int len) {
  if (strcmp(topic, T_CMD_SIREN) == 0) handleSirenCmd(payload, len);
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

// ---------- เครือข่าย ----------
void wifiLoop() {
  bool up = WiFi.status() == WL_CONNECTED;
  digitalWrite(LED_WIFI, up ? HIGH : LOW);
  if (up || strlen(WIFI_SSID) == 0) return;
  if (lastWifiTryMs && millis() - lastWifiTryMs < 10000) return;
  lastWifiTryMs = millis();
  Serial.printf("[wifi] เชื่อมต่อ %s ...\n", WIFI_SSID);
  WiFi.disconnect();
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

void mqttLoop() {
  if (mqtt.connected()) { mqtt.loop(); digitalWrite(LED_MQTT, HIGH); return; }
  digitalWrite(LED_MQTT, LOW);
  if (WiFi.status() != WL_CONNECTED || strlen(MQTT_HOST) == 0) return;
  if (lastMqttTryMs && millis() - lastMqttTryMs < 3000) return;
  lastMqttTryMs = millis();
  String cid = String(DEVICE_NAME) + "-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  Serial.printf("[mqtt] เชื่อมต่อ %s:%d ...\n", MQTT_HOST, MQTT_PORT);
  if (mqtt.connect(cid.c_str(), MQTT_USER, MQTT_PASS, T_STATUS, 1, true, "offline")) {
    mqtt.publish(T_STATUS, "online", true);
    mqtt.subscribe(T_CMD_SIREN, 1);
    mqtt.subscribe(T_ALIVE, 0);
    Serial.println("[mqtt] เชื่อมต่อแล้ว");
    sendHeartbeat();
  } else {
    Serial.printf("[mqtt] ไม่สำเร็จ state=%d\n", mqtt.state());
  }
}

void otaSetup() {
  if (strlen(OTA_PASS) == 0) return;   // ไม่มีรหัส = ไม่เปิด OTA (ใครอยู่ใน Wi-Fi ก็แฟลชทับได้)
  ArduinoOTA.setHostname(DEVICE_NAME);
  ArduinoOTA.setPassword(OTA_PASS);
  ArduinoOTA.onStart([]() { otaBusy = true; setSiren(false, 0, "ota"); Serial.println("[ota] เริ่ม"); });
  ArduinoOTA.onEnd([]() { Serial.println("[ota] เสร็จ รีบูต"); });
  ArduinoOTA.onError([](ota_error_t e) { otaBusy = false; Serial.printf("[ota] ผิดพลาด %u\n", e); });
}

// ---------- คำสั่งทาง Serial (ทดสอบบนโต๊ะ ไม่ต้องมี Wi-Fi) ----------
void printStatus() {
  Serial.printf("fw=%s uptime=%lus wifi=%s ip=%s rssi=%d mqtt=%s siren=%s left=%lus time=%s backend_seen=%lds ota=%s button=%d heap=%u\n",
    FW_VERSION, (unsigned long)(millis() / 1000),
    WiFi.status() == WL_CONNECTED ? "up" : "down", WiFi.localIP().toString().c_str(), WiFi.RSSI(),
    mqtt.connected() ? "up" : "down", sirenOn ? "ON" : "off", (unsigned long)sirenLeftS(),
    timeSynced() ? "synced" : "no", lastAliveMs ? (long)((millis() - lastAliveMs) / 1000) : -1L,
    otaReady ? "on" : "off", USE_SILENCE_BUTTON, ESP.getFreeHeap());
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
      setSiren(true, s > 0 ? s : 3, "serial");
      sendEvent("serial_siren");
    }
    else if (line == "off") { setSiren(false, 0, "serial"); sendEvent("serial_off"); }
    else if (line == "led") ledTest();
    else if (line == "reboot") ESP.restart();
    else if (line.length()) Serial.println("คำสั่ง: status | siren [วินาที] | off | led | reboot");
    line = "";
  }
}

// ---------- หลัก ----------
void setup() {
  relaySafeInit();   // ต้องเป็นบรรทัดแรก
  const int leds[] = {LED_POWER, LED_WIFI, LED_MQTT, LED_SIREN};
  for (int l : leds) { pinMode(l, OUTPUT); digitalWrite(l, LOW); }
  digitalWrite(LED_POWER, HIGH);
#if USE_SILENCE_BUTTON
  pinMode(PIN_BUTTON, INPUT_PULLUP);
#endif

  Serial.begin(115200);
  delay(200);
  Serial.printf("\nAI-IDS ตู้ควบคุม fw %s · พิมพ์ status เพื่อดูสถานะ\n", FW_VERSION);

  WiFi.mode(WIFI_STA);
  WiFi.setHostname(DEVICE_NAME);
  WiFi.setAutoReconnect(true);
  if (strlen(WIFI_SSID) == 0) Serial.println("[wifi] ยังไม่ได้ตั้ง WIFI_SSID ใน secrets.h → ทำงานแบบออฟไลน์");
  configTime(0, 0, "pool.ntp.org", "time.google.com");

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqtt);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(15);
  mqtt.setSocketTimeout(3);
  otaSetup();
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

  if (sirenOn) {
    if ((int32_t)(millis() - sirenUntilMs) >= 0) { setSiren(false, 0, "timeout"); sendEvent("auto_off"); }
    else digitalWrite(LED_SIREN, (millis() / 250) % 2);
  }

#if USE_SILENCE_BUTTON
  if (digitalRead(PIN_BUTTON) == LOW) {
    if (!buttonDownMs) buttonDownMs = millis();
    if (sirenOn && millis() - buttonDownMs >= BUTTON_HOLD_MS) {
      setSiren(false, 0, "button");
      sendEvent("local_silence");
    }
  } else buttonDownMs = 0;
#endif

  if (millis() - lastHbMs >= HEARTBEAT_MS) { lastHbMs = millis(); sendHeartbeat(); }
  checkBackendLost();
  delay(5);
}
