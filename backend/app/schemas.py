from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .enums import ACTIONS, BEHAVIORS

Level = Literal["NORMAL", "SUSPICIOUS", "INTRUDER", "FAIL_SAFE"]
Mode = Literal["home", "away", "night"]


class EventIn(BaseModel):
    """สัญญาข้อมูล POST /internal/events (สเปก §3.3)."""
    event_uid: str = Field(min_length=8, max_length=64)
    source: str = Field(pattern=r"^(cam:[a-z0-9_]+|door_front|door_back|system)$")
    camera_id: int | None = None
    ts: datetime
    level: Level
    behavior: str
    track_id: int | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    bbox: list[float] | None = None
    sensor_ctx: dict | None = None
    policy_rule: str | None = Field(default=None, max_length=500)
    actions: list[str] = []
    t_detect: datetime | None = None
    t_decided: datetime | None = None
    is_test: bool = False
    entry_deadline: datetime | None = None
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


class SensorIn(BaseModel):
    name: Literal["pir_front", "door_front", "door_back", "pir_back"]
    value: Literal["open", "closed", "motion", "clear", "wire_cut"]


class LoginIn(BaseModel):
    username: str
    password: str


class PinIn(BaseModel):
    pin: str | None = None


class ModeIn(BaseModel):
    mode: Mode
    pin: str | None = None


class FeedbackIn(BaseModel):
    verdict: Literal["true_positive", "false_positive", "uncertain"]
    reason: Literal["pet", "delivery", "household", "vehicle", "shadow_light", "weather", "other"] | None = None


class NotifySettingsIn(BaseModel):
    line_enabled: bool | None = None
    test_use_line: bool | None = None
    pin: str | None = None
