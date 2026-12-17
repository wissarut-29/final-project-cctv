"""ค่าตั้งค่าทั้งหมดอ่านจาก environment (แยกไฟล์ env ต่อ service ตามสเปก §16)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _bool(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


class Settings:
    database_url = os.getenv("DATABASE_URL", f"sqlite:///{ROOT / 'backend' / 'data' / 'dev.db'}")
    internal_api_key = os.getenv("INTERNAL_API_KEY", "dev-internal-key")
    cookie_secure = _bool("COOKIE_SECURE", "0")
    session_days = int(os.getenv("SESSION_DAYS", "7"))
    incident_gap_sec = int(os.getenv("INCIDENT_GAP_SEC", "120"))
    siren_max_sec = int(os.getenv("SIREN_MAX_SEC", "180"))
    stale_vision_sec = int(os.getenv("STALE_VISION_SEC", "30"))
    stale_esp32_sec = int(os.getenv("STALE_ESP32_SEC", "15"))
    line_token = os.getenv("LINE_CHANNEL_TOKEN", "")
    line_channel_secret = os.getenv("LINE_CHANNEL_SECRET", "")  # ตรวจลายเซ็น webhook (routes_line.py)
    line_to = [x for x in os.getenv("LINE_TO", "").split(",") if x]
    line_monthly_quota = int(os.getenv("LINE_MONTHLY_QUOTA", "300"))
    line_max_per_hour = int(os.getenv("LINE_MAX_PER_HOUR", "10"))
    server_down_alert_sec = int(os.getenv("SERVER_DOWN_ALERT_SEC", "120"))  # บูตแล้วพบว่าหยุดไปนานกว่านี้ → ส่ง LINE
    public_base_url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    demo_mode = _bool("DEMO_MODE", "1")
    # ไม่มีค่าตั้งต้นใน repo (public · รีวิว #17) · ว่าง = สุ่มตอนสร้างบัญชีสาธิตครั้งแรก แล้วเขียนไว้ที่ backend/data/demo_accounts.txt
    demo_password = os.getenv("DEMO_PASSWORD", "")
    demo_pin = os.getenv("DEMO_PIN", "")
    demo_show_accounts = os.getenv("DEMO_SHOW_ACCOUNTS", "0") == "1"   # แสดงบัญชีสาธิตบนหน้าเข้าสู่ระบบ (เครื่องสาธิตในห้องสอบเท่านั้น)
    web_dir = Path(os.getenv("WEB_DIR", str(ROOT / "web")))            # หน้าเว็บ JS เดิม (เก็บไว้ที่ /classic/ และเป็นที่อยู่ของ web/samples)
    # หน้าเว็บ React (frontend/dist) · ถ้ายังไม่ได้ build หรือตั้ง UI=classic จะใช้หน้าเว็บเดิมที่ /
    ui_dist = Path(os.getenv("UI_DIST", str(ROOT / "frontend" / "dist")))
    ui = os.getenv("UI", "react")
    # ตู้ควบคุม ESP32 ผ่าน MQTT (esp32_link.py) · ว่าง = ปิด
    mqtt_url = os.getenv("MQTT_URL", "")
    esp32_ack_timeout_sec = float(os.getenv("ESP32_ACK_TIMEOUT_SEC", "2"))
    esp32_max_retry = int(os.getenv("ESP32_MAX_RETRY", "3"))
    # อัปเดตเฟิร์มแวร์ตู้แบบดึง (firmware.py): ไฟล์ .bin เก็บที่ FW_DIR · ตู้ดาวน์โหลดจาก <OTA_BASE_URL>/fw/<token>.bin
    # กล้อง Tapo ผ่าน pytapo (camera.py): ไฟ LED + ไซเรนสำรอง · ไม่ตั้ง TAPO_HOST = จำลอง · รหัส = รหัสบัญชี TP-Link (cloud)
    tapo_host = os.getenv("TAPO_HOST", "")
    tapo_user = os.getenv("TAPO_USER", "admin")
    tapo_password = os.getenv("TAPO_PASSWORD", "")
    # go2rtc (go2rtc.py): ตัวเดียวที่ต่อกล้อง · ว่าง = ไม่มีภาพสดจริง/ค้นหากล้องไม่ได้
    go2rtc_url = os.getenv("GO2RTC_URL", "").rstrip("/")
    go2rtc_user = os.getenv("GO2RTC_USER", "")
    go2rtc_password = os.getenv("GO2RTC_PASSWORD", "")
    go2rtc_rtsp = os.getenv("GO2RTC_RTSP", "").rstrip("/")             # rtsp://user:pass@127.0.0.1:8285 (ส่งต่อให้ตัวอัดคลิป/โมเดล)
    camera_scan_subnet = os.getenv("CAMERA_SCAN_SUBNET", "")          # ว่าง = /24 ของการ์ดที่ออกเน็ต
    # ว่าง = อ่านสตรีม front จาก go2rtc (ถ้าตั้ง GO2RTC_RTSP) ไม่งั้นไม่อัดคลิป (clip.py)
    camera_rtsp_url = os.getenv("CAMERA_RTSP_URL", "") or (f"{go2rtc_rtsp}/front" if go2rtc_rtsp else "")
    clip_pre_s = float(os.getenv("CLIP_PRE_S", "10"))
    clip_post_s = float(os.getenv("CLIP_POST_S", "10"))
    # ฟังเสียงไซเรนตู้ผ่านไมค์กล้อง (siren_check.py) · ปิดไว้ก่อนจนกว่าจะวัดเกณฑ์กับกล้องจริง (รีวิว #25)
    siren_audio_check = os.getenv("SIREN_AUDIO_CHECK", "0") == "1"
    siren_audio_min_db = float(os.getenv("SIREN_AUDIO_MIN_DB", "-25"))  # ยังไม่ได้วัดกับกล้องจริง ต้องปรับ
    siren_check_sec = float(os.getenv("SIREN_CHECK_SEC", "2.5"))
    # ปรับเสียงไซเรน (MOSFET · fw 1.5.0) และวัดกระแส (INA219) · ค่ายังไม่ได้วัดกับวงจรจริง
    siren_vol_min_duty = int(os.getenv("SIREN_VOL_MIN_DUTY", "10"))   # ระดับ 1 = PWM กี่ % (ต่ำกว่านี้ไซเรนอาจเงียบ)
    siren_pwm_hz = int(os.getenv("SIREN_PWM_HZ", "100"))              # ความถี่หรี่เสียง (fw ≥ 1.5.3 · 20–19000)
    siren_min_ma = float(os.getenv("SIREN_MIN_MA", "40"))             # ไซเรนเปิดแต่กระแสต่ำกว่านี้ = สาย/ฟิวส์/ไซเรนเสีย
    siren_max_ma = float(os.getenv("SIREN_MAX_MA", "1500"))           # สูงกว่านี้ = สายช็อต
    media_dir = Path(os.getenv("MEDIA_DIR", str(ROOT / "backend" / "data" / "media")))   # ภาพเหตุการณ์ (media.py)
    fw_dir = Path(os.getenv("FW_DIR", str(ROOT / "backend" / "data" / "firmware")))
    fw_ota = os.getenv("FW_OTA", "0") == "1"   # อัปเดตเฟิร์มแวร์จากแดชบอร์ด/internal · เฉพาะช่วงทดสอบ ติดตั้งจริง = 0
    ota_base_url = (os.getenv("OTA_BASE_URL", "") or os.getenv("PUBLIC_BASE_URL", "")).rstrip("/")
    # ตัวแปลงข้อความจากโมเดล src/live.py (model_bridge.py) ใช้ MQTT_URL เดียวกัน · 0 = ปิด
    model_bridge = _bool("MODEL_BRIDGE", "1")
    model_mqtt_prefix = os.getenv("MODEL_MQTT_PREFIX", "cctv").strip().rstrip("/") or "cctv"
    model_cam_map = os.getenv("MODEL_CAM_MAP", "")    # ชื่อกล้องของโมเดล:key ใน Backend เช่น tapo1:front


settings = Settings()
