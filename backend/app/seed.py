"""Seed the demo farm RP001 and its policy (section 4.2). Idempotent."""
from __future__ import annotations

import copy

from sqlalchemy.engine import Engine
from sqlmodel import Session

from .config import Settings
from .models import Device, Farm, Policy

FARM_ID = "RP001"
DEVICE_ID = "RP001-NODE1"
# Simulated nodes on neighbouring fields, used only to cross-check rain (spec 7.1).
NEIGHBOUR_IDS = ("RP001-NB1", "RP001-NB2")

# Thresholds are simulated placeholders, not actuarially validated.
DEFAULT_POLICY = {
    "policy_id": "POL-RP001-2026",
    "farm_id": FARM_ID,
    "coverage_inr": 50000,
    "flood": {"rain_24h_mm": 100, "water_level_cm": 30, "duration_hours": 3},
    "drought": {"dry_days": 14, "soil_moisture_pct_below": 20},
    "tiers": {"moderate": 0.20, "severe": 0.50, "extreme": 0.80},
    "tier_rules": {
        "flood": {
            "moderate": {"rain_24h_mm": 100},
            "severe": {"rain_24h_mm": 150},
            "extreme": {"rain_24h_mm": 220},
        }
    },
    "min_confidence": 0.75,
    "active_from": "2026-06-01",
    "active_to": "2026-11-30",
}


def seed(engine: Engine, settings: Settings) -> None:
    with Session(engine) as s:
        if s.get(Farm, FARM_ID) is None:
            s.add(
                Farm(
                    id=FARM_ID,
                    name="Demo farm RP001",
                    crop="rice",
                    stage="flowering",
                    acres=2.0,
                    region="Tamil Nadu",
                    lat=settings.lat,
                    lon=settings.lon,
                )
            )
            s.flush()
        if s.get(Device, DEVICE_ID) is None:
            s.add(Device(id=DEVICE_ID, farm_id=FARM_ID))
        for nb in NEIGHBOUR_IDS:
            if s.get(Device, nb) is None:
                s.add(Device(id=nb, farm_id=FARM_ID, is_neighbour=True))
        if s.get(Policy, DEFAULT_POLICY["policy_id"]) is None:
            s.add(
                Policy(
                    policy_id=DEFAULT_POLICY["policy_id"],
                    farm_id=FARM_ID,
                    data=copy.deepcopy(DEFAULT_POLICY),
                )
            )
        s.commit()
