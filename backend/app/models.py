"""SQLModel tables (section 5.1).

Phase 1 uses Farm, Device, Reading and Policy. The other tables are defined now
so the schema is stable; later phases fill them.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Farm(SQLModel, table=True):
    id: str = Field(primary_key=True)
    name: str
    crop: str
    stage: str
    acres: float
    region: str
    lat: float
    lon: float
    language: str = "en"
    created_at: datetime = Field(default_factory=utcnow)


class Device(SQLModel, table=True):
    id: str = Field(primary_key=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    is_neighbour: bool = False  # simulated neighbour sensors used for cross-checks
    last_seq: int = 0
    last_seen_ts: Optional[int] = None
    trust: float = 0.8
    bad_sig_count: int = 0
    last_checked_seq: int = 0          # last reading folded into the trust score
    offline_since: Optional[int] = None  # unix ts when the node was first seen offline


class Reading(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("device_id", "seq"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    device_id: str = Field(foreign_key="device.id", index=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    ts: int = Field(index=True)
    seq: int
    rain_mm_interval: float
    rain_mm_24h: float
    soil_moisture_pct: float
    water_level_cm: float
    temp_c: float
    humidity_pct: float
    battery_v: float
    received_at: datetime = Field(default_factory=utcnow)


class WeatherSnapshot(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    fetched_at: datetime = Field(default_factory=utcnow)
    source: str  # "open-meteo" or "cache"
    observed_rain_24h_mm: Optional[float] = None
    forecast: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))


class SatelliteSnapshot(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    taken_at: datetime = Field(default_factory=utcnow)
    ndvi: float
    ndvi_baseline: float
    flooded_fraction: float = 0.0
    simulated: bool = True  # always simulated in this demo


class RiskScore(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    computed_at: datetime = Field(default_factory=utcnow)
    flood: float
    drought: float
    crop_stress: float
    evidence: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))


class Policy(SQLModel, table=True):
    policy_id: str = Field(primary_key=True)
    farm_id: str = Field(foreign_key="farm.id", index=True, unique=True)
    data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))  # section 4.2 document
    updated_at: datetime = Field(default_factory=utcnow)


class Event(SQLModel, table=True):
    event_id: str = Field(primary_key=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    type: str  # flood | drought
    started_at: datetime
    ended_at: Optional[datetime] = None
    tier: Optional[str] = None
    risk_score: float = 0.0
    evidence: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    confidence: float = 0.0
    verification_status: str = "insufficient_data"  # verified | anomaly | insufficient_data
    payout_status: str = "none"  # none | pending | paid | rejected
    event_hash: Optional[str] = None
    tx_hash: Optional[str] = None
    checks: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    reasons: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    manual_review: bool = False        # set when the sensor was offline (reduced confidence)
    first_seq: int = 0                 # farm node reading window: first ...
    last_seq: Optional[int] = None     # ... and last seq (None while open)
    time_scale: float = 1.0            # demo time compression when the event opened
    hash_inputs: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))  # what the hash covered
    confidence_reduced: bool = False
    updated_at: datetime = Field(default_factory=utcnow)


class Payout(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    event_id: str = Field(foreign_key="event.event_id", unique=True)  # one payout per event
    policy_id: str = Field(foreign_key="policy.policy_id", index=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    tier: str
    amount_inr: float
    amount_token: Optional[str] = None  # demo token amount, as a decimal string
    status: str = "pending"  # paid (on-chain) | simulated
    tx_hash: Optional[str] = None
    chain_event_id: Optional[str] = None  # bytes32 event id used on-chain
    block_number: Optional[int] = None
    network: Optional[str] = None
    created_at: datetime = Field(default_factory=utcnow)


class Alert(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    farm_id: str = Field(foreign_key="farm.id", index=True)
    type: str
    message: str
    language: str = "en"
    channel: str = "log"  # log | sms | whatsapp
    delivered: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class PoolStats(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    updated_at: datetime = Field(default_factory=utcnow)
    balance_inr: float = 0.0
    farmers_covered: int = 0
    events_count: int = 0
    total_payout_inr: float = 0.0
