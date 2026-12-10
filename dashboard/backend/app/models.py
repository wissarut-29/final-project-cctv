"""ตารางตามสเปก §2.1 + §13.2 (ชื่อตารางใช้ตามสเปกทั้งโค้ดและเล่ม)."""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .timeutil import now


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(256))  # NULL ได้เฉพาะ viewer
    pin_hash: Mapped[str | None] = mapped_column(String(256))
    display_name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    failed_pin_count: Mapped[int] = mapped_column(Integer, default=0)
    pin_locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuthSession(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 ของ token ใน cookie
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))  # cam:front / door_back / system
    camera_id: Mapped[int | None] = mapped_column(Integer)  # NULL = เหตุจากเซ็นเซอร์ล้วนหรือระบบ
    mode: Mapped[str] = mapped_column(String(8))
    max_level: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(8), default="open")  # open / acked / closed
    behavior: Mapped[str] = mapped_column(String(32))  # หน้าเว็บแปลงเป็นข้อความไทยเอง
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    last_event_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    acked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    acked_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolution: Mapped[str | None] = mapped_column(String(16))
    verdict: Mapped[str | None] = mapped_column(String(16))  # true_positive / false_positive / uncertain
    verdict_reason: Mapped[str | None] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_uid: Mapped[str] = mapped_column(String(64), unique=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(32))
    camera_id: Mapped[int | None] = mapped_column(Integer)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)
    mode: Mapped[str] = mapped_column(String(8))
    level: Mapped[str] = mapped_column(String(16))
    behavior: Mapped[str] = mapped_column(String(32))
    track_id: Mapped[int | None] = mapped_column(Integer)
    confidence: Mapped[float | None] = mapped_column(Float)
    bbox: Mapped[list | None] = mapped_column(JSON)
    sensor_ctx: Mapped[dict | None] = mapped_column(JSON)
    actions: Mapped[list | None] = mapped_column(JSON)
    policy_rule: Mapped[str | None] = mapped_column(Text)
    vlm_text: Mapped[str | None] = mapped_column(Text)
    vlm_label: Mapped[str | None] = mapped_column(String(64))
    vlm_latency_ms: Mapped[int | None] = mapped_column(Integer)
    t_detect: Mapped[datetime | None] = mapped_column(DateTime)
    t_decided: Mapped[datetime | None] = mapped_column(DateTime)
    t_notified: Mapped[datetime | None] = mapped_column(DateTime)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class NotificationLog(Base):
    __tablename__ = "notification_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(String(16))  # line / telegram
    status: Mapped[str] = mapped_column(String(16))  # sent / failed / dry_run
    recipients: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)  # t_notified - t_detect
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class AlarmLog(Base):
    __tablename__ = "alarm_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"))
    action: Mapped[str] = mapped_column(String(16))  # siren_on / siren_off / light_on
    source: Mapped[str] = mapped_column(String(16))  # policy / user / system
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Media(Base):
    """ภาพ/คลิปของเหตุการณ์ (สเปก §2.1 media) · ตอนนี้มีแค่ snapshot จากโมเดล (media.py)"""
    __tablename__ = "media"
    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))            # snapshot (clip ภายหลัง)
    token: Mapped[str] = mapped_column(String(64), unique=True)   # ชื่อไฟล์ + ลิงก์สาธารณะ เดาไม่ได้
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class ModeLog(Base):
    __tablename__ = "mode_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(8))
    source: Mapped[str] = mapped_column(String(16))  # user / schedule / system / demo
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | list | str | int | bool | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Camera(Base):
    """กล้อง (สเปก §2.1) · ไม่เก็บ RTSP URL/รหัสผ่านกล้องในฐานข้อมูล เก็บแค่ชื่อสตรีมใน go2rtc"""
    __tablename__ = "cameras"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(32), unique=True)  # ใช้ใน event.source = "cam:<key>"
    name: Mapped[str] = mapped_column(String(64))
    location: Mapped[str | None] = mapped_column(String(128))
    source_type: Mapped[str] = mapped_column(String(16), default="demo")  # demo / sample / url / go2rtc
    source_ref: Mapped[str | None] = mapped_column(String(512))  # URL, ชื่อไฟล์ใน web/samples หรือชื่อสตรีม go2rtc (URL ยาวได้ถึง 512 ตาม CameraIn)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Zone(Base):
    """รั้วเสมือน / พื้นที่เฝ้าระวัง / พื้นที่ยกเว้น / บังความเป็นส่วนตัว · พิกัด normalized 0..1"""
    __tablename__ = "zones"
    id: Mapped[int] = mapped_column(primary_key=True)
    camera_id: Mapped[int] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16))  # fence_line / watch / ignore / privacy_mask
    points: Mapped[list] = mapped_column(JSON)  # [[x,y],...]
    direction: Mapped[str | None] = mapped_column(String(8))  # in / out / both (เฉพาะ fence_line)
    dwell_sec: Mapped[int | None] = mapped_column(Integer)  # เฉพาะ watch (NULL = ใช้ค่ากลาง)
    active_modes: Mapped[list] = mapped_column(JSON, default=lambda: ["away", "night"])
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class ModeSchedule(Base):
    """ตารางเปลี่ยนโหมด · ทำงานเฉพาะตอนถึงเวลาเริ่ม (แบบเทอร์โมสตัท §19.2)"""
    __tablename__ = "mode_schedules"
    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(8))
    days: Mapped[list] = mapped_column(JSON)  # 0=จันทร์ … 6=อาทิตย์
    start: Mapped[str] = mapped_column(String(5))  # "HH:MM" เวลาไทย
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(48))
    target: Mapped[str | None] = mapped_column(String(64))
    meta: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)


class WatchdogLog(Base):
    """คำขอรีสตาร์ทจาก watchdog หรือจากผู้ใช้ · status: simulated / no_executor / sent / skipped_limit"""
    __tablename__ = "watchdog_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    component: Mapped[str] = mapped_column(String(48))
    kind: Mapped[str] = mapped_column(String(8))  # auto / manual
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(String(160))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    ts: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
