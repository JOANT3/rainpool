from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ReadingIn(BaseModel):
    """Signed sensor reading from a node (section 4.1)."""

    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(min_length=1, max_length=64)
    ts: int
    seq: int = Field(ge=0)
    rain_mm_interval: float = Field(ge=0)
    rain_mm_24h: float = Field(ge=0)
    soil_moisture_pct: float = Field(ge=0, le=100)
    water_level_cm: float = Field(ge=0)
    temp_c: float = Field(ge=-40, le=85)
    humidity_pct: float = Field(ge=0, le=100)
    battery_v: float = Field(ge=0, le=10)
    # Format is not checked here: any wrong signature, malformed or not, is a 401.
    sig: str = Field(max_length=128)


class IngestAccepted(BaseModel):
    status: str = "accepted"
    reading_id: int
    device_id: str
    seq: int


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    device_id: str
    ts: int
    seq: int
    rain_mm_interval: float
    rain_mm_24h: float
    soil_moisture_pct: float
    water_level_cm: float
    temp_c: float
    humidity_pct: float
    battery_v: float


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    is_neighbour: bool
    last_seq: int
    last_seen_ts: Optional[int]
    trust: float


class FarmOut(BaseModel):
    id: str
    name: str
    crop: str
    stage: str
    acres: float
    region: str
    lat: float
    lon: float
    language: str
    policy_id: Optional[str]
    coverage_inr: Optional[float]
    devices: list[DeviceOut]
    latest_reading: Optional[ReadingOut]


class ReadingsOut(BaseModel):
    farm_id: str
    hours: int
    count: int
    readings: list[ReadingOut]


class ErrorDetail(BaseModel):
    detail: Any
