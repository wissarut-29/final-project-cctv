from datetime import datetime
from typing import Literal

from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

from .enums import ACTIONS, BEHAVIORS, OBJECT_CLASSES

Level = Literal["NORMAL", "SUSPICIOUS", "INTRUDER", "FAIL_SAFE"]
Mode = Literal["home", "away"]


class EventIn(BaseModel):
    """สัญญาข้อมูล POST /internal/events (สเปก §3.3)."""
    event_uid: str = Field(min_length=8, max_length=64)
    source: str = Field(pattern=r"^(cam:[a-z0-9_]+|system)$")
    camera_id: int | None = None
    ts: datetime
    level: Level
    behavior: str
    track_id: int | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    bbox: list[float] | None = None
    sensor_ctx: dict | None = None  # ไม่มีเซ็นเซอร์แล้ว · คงฟิลด์ไว้ให้ข้อมูลเก่าอ่านได้
    policy_rule: str | None = Field(default=None, max_length=500)
    actions: list[str] = []
    t_detect: datetime | None = None
    t_decided: datetime | None = None
    is_test: bool = False
    vlm_text: str | None = None
    vlm_label: str | None = None
    vlm_latency_ms: int | None = None

    @field_validator("behavior")
    @classmethod
    def _behavior(cls, v):
        if v not in BEHAVIORS:
            raise ValueError(f"behavior ไม่รู้จัก: {v}")
        return v

    @field_validator("actions")
    @classmethod
    def _actions(cls, v):
        bad = set(v) - ACTIONS
        if bad:
            raise ValueError(f"action ไม่รู้จัก: {sorted(bad)}")
        return v

    @field_validator("bbox")
    @classmethod
    def _bbox(cls, v):
        if v is None:
            return v
        if len(v) != 4 or not all(0 <= x <= 1 for x in v) or v[0] >= v[2] or v[1] >= v[3]:
            raise ValueError("bbox ต้องเป็น [x1,y1,x2,y2] แบบ normalized 0..1")
        return v


class VlmIn(BaseModel):
    vlm_text: str = Field(max_length=2000)
    vlm_label: str | None = None
    vlm_latency_ms: int | None = None


class HeartbeatIn(BaseModel):
    component: str = Field(pattern=r"^(cam:[a-z0-9_]+|pipeline|vlm|esp32|disk|db)$")
    status: Literal["ok", "degraded", "down"] = "ok"
    metrics: dict = {}


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=10, max_length=128)


class PinChangeIn(BaseModel):
    current: str | None = Field(default=None, max_length=16)    # PIN เดิม
    password: str | None = Field(default=None, max_length=128)  # หรือรหัสผ่านเข้าระบบ (กรณีลืม PIN)
    new: str = Field(max_length=16)


class PinIn(BaseModel):
    pin: str | None = None


class ModeIn(BaseModel):
    mode: Mode
    pin: str | None = None


class FeedbackIn(BaseModel):
    verdict: Literal["true_positive", "false_positive", "uncertain"]
    reason: Literal["pet", "delivery", "household", "vehicle", "shadow_light", "weather", "other"] | None = None


Point = list[float]


class ZoneIn(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["fence_line", "watch", "ignore", "privacy_mask"]
    points: list[Point]
    direction: Literal["in", "out", "both"] | None = None
    dwell_sec: int | None = Field(default=None, ge=5, le=600)
    active_modes: list[Mode] = ["away"]

    @field_validator("active_modes", mode="before")
    @classmethod
    def _drop_night(cls, v):  # โหมดกลางคืนถูกตัดตามเล่ม → รวมเข้า "ไม่อยู่บ้าน"
        return sorted({"away" if m == "night" else m for m in (v or [])})
    enabled: bool = True

    @field_validator("points")
    @classmethod
    def _points(cls, v):
        for p in v:
            if len(p) != 2 or not all(0 <= c <= 1 for c in p):
                raise ValueError("จุดต้องเป็น [x,y] ในช่วง 0..1")
        return [[round(p[0], 4), round(p[1], 4)] for p in v]

    def check_shape(self):
        need = 2 if self.kind == "fence_line" else 3
        if len(self.points) < need:
            raise ValueError(f"{self.name}: ต้องมีอย่างน้อย {need} จุด")
        if len(self.points) > 40:
            raise ValueError(f"{self.name}: จุดเกิน 40 จุด")


class ZonesSaveIn(BaseModel):
    zones: list[ZoneIn]
    pin: str | None = None


SourceType = Literal["demo", "sample", "url", "go2rtc"]
LEGACY_SOURCE = {"image_url": "url", "video_url": "url"}  # ชนิดเดิมแยกภาพ/วิดีโอ รวมเป็น url แล้ว ระบบดูชนิดเอง


class CameraOpts(BaseModel):
    """ค่าที่ pipeline ใช้ต่อกล้อง (เก็บใน settings ไม่ต้องเพิ่มคอลัมน์)"""
    infer_fps: int = Field(default=5, ge=1, le=30)            # เฟรมต่อวินาทีที่ส่งเข้าโมเดล
    infer_size: Literal[640, 960, 1280] = 640                 # ด้านยาวของภาพเข้าโมเดล
    stale_sec: int = Field(default=30, ge=10, le=300)         # ไม่มีเฟรมใหม่เกินนี้ = ทางภาพใช้ไม่ได้ (สเปก: 30 วินาที)
    refresh_sec: int = Field(default=2, ge=1, le=60)          # URL ที่เป็นภาพนิ่ง ดึงใหม่ทุกกี่วินาที


class CameraIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    location: str | None = Field(default=None, max_length=128)
    source_type: SourceType = "demo"
    source_ref: str | None = Field(default=None, max_length=512)
    enabled: bool = True
    opts: CameraOpts | None = None
    pin: str | None = None

    @field_validator("source_type", mode="before")
    @classmethod
    def _legacy_type(cls, v):
        return LEGACY_SOURCE.get(v, v)

    @model_validator(mode="after")
    def _check_ref(self):
        ref = (self.source_ref or "").strip() or None
        self.source_ref = ref
        if self.source_type == "url":
            if not ref:
                raise ValueError("ใส่ URL ของภาพหรือวิดีโอ")
            u = urlsplit(ref)
            if u.scheme not in ("http", "https") or not u.hostname or any(ch.isspace() for ch in ref):
                raise ValueError("URL ต้องขึ้นต้นด้วย http:// หรือ https:// (RTSP ให้ต่อผ่าน go2rtc)")
            if u.username or u.password:
                raise ValueError("ห้ามใส่ชื่อผู้ใช้/รหัสผ่านใน URL เพราะหน้าเว็บทุกเครื่องจะเห็น")
        elif self.source_type == "sample" and ref:
            # ชื่อไฟล์ภาษาไทยได้ แต่ห้ามออกนอกโฟลเดอร์ web/samples
            if len(ref) > 128 or any(ch in ref for ch in '/\:*?"<>|') or ref.startswith(".") or not ref.isprintable():
                raise ValueError("ชื่อไฟล์ไม่ถูกต้อง เลือกไฟล์ที่อยู่ในโฟลเดอร์ web/samples")
        elif ref and (len(ref) > 128 or not all(ch.isalnum() and ch.isascii() or ch in "_.-" for ch in ref)):
            raise ValueError("ชื่อสตรีมใช้ได้เฉพาะ a-z, 0-9, _ . -")
        return self


class CameraSaveItem(CameraIn):
    id: int | None = None  # None = กล้องใหม่


class CamerasSaveIn(BaseModel):
    cameras: list[CameraSaveItem] = Field(max_length=16)
    pin: str | None = None


class DetectionIn(BaseModel):
    dwell_sec_default: int = Field(ge=10, le=600)
    siren_delay_sec: int = Field(default=30, ge=10, le=180)   # หน่วงก่อนเปิดไซเรน ยกเลิกได้ (เล่ม 1.3.2 ข้อ 6)
    vlm_timeout_sec: int = Field(default=10, ge=3, le=25)     # รอ VLM นานสุด ต้องน้อยกว่าเวลาหน่วงไซเรน
    min_confidence: float = Field(ge=0.2, le=0.95)
    confirm_frames: int = Field(ge=1, le=30)
    siren_max_sec: int = Field(ge=30, le=600)
    # ส่งให้ตัวตรวจจับ (pipeline) ผ่าน /internal/config
    model: Literal["yolo11n", "yolo11s", "yolo11m"] = "yolo11m"
    iou: float = Field(default=0.45, ge=0.2, le=0.9)
    track_cooldown_sec: int = Field(default=30, ge=0, le=600)   # คนเดิม (track เดิม) ไม่สร้างเหตุซ้ำภายใน
    classes: list[str] = Field(default_factory=lambda: list(OBJECT_CLASSES))  # วัตถุ 5 ประเภทตามเล่ม
    pin: str | None = None

    @field_validator("classes")
    @classmethod
    def _classes(cls, v):
        bad = set(v) - set(OBJECT_CLASSES)
        if bad:
            raise ValueError(f"ประเภทวัตถุไม่รู้จัก: {sorted(bad)}")
        if "person" not in v:
            raise ValueError("ต้องตรวจจับบุคคลเสมอ")
        return [c for c in OBJECT_CLASSES if c in v]

    @model_validator(mode="after")
    def _vlm_in_delay(self):
        if self.vlm_timeout_sec >= self.siren_delay_sec:
            raise ValueError("เวลารอ VLM ต้องน้อยกว่าเวลาหน่วงไซเรน")
        return self


class ScheduleRuleIn(BaseModel):
    mode: Mode
    days: list[int]
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    enabled: bool = True

    @field_validator("days")
    @classmethod
    def _days(cls, v):
        if not v or any(d not in range(7) for d in v):
            raise ValueError("วันต้องเป็น 0 (จันทร์) ถึง 6 (อาทิตย์)")
        return sorted(set(v))


class SchedulesSaveIn(BaseModel):
    rules: list[ScheduleRuleIn]
    pin: str | None = None


class UserCreateIn(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-z0-9_.]+$")
    display_name: str = Field(min_length=1, max_length=64)
    role: Literal["member", "viewer"]
    password: str = Field(min_length=10, max_length=128)
    new_pin: str | None = None
    pin: str | None = None


class UserUpdateIn(BaseModel):
    active: bool
    pin: str | None = None


class NotifySettingsIn(BaseModel):
    line_enabled: bool | None = None
    test_use_line: bool | None = None
    pin: str | None = None


class WatchdogTargets(BaseModel):
    camera: bool = True
    pipeline: bool = True
    vlm: bool = True
    esp32: bool = True


class WatchdogIn(BaseModel):
    enabled: bool
    after_sec: int = Field(ge=60, le=3600)
    max_per_hour: int = Field(ge=1, le=10)
    targets: WatchdogTargets = WatchdogTargets()
    pin: str | None = None


class RestartIn(BaseModel):
    component: str = Field(max_length=48)
    pin: str | None = None
