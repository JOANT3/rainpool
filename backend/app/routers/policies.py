"""GET/PUT /policies/{farm_id} (spec 5.2).

PUT replaces the policy terms after validation. Policy and farm ids cannot be
changed. Thresholds are simulated placeholders, not actuarially validated.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlmodel import Session, select

from ..db import get_session
from ..models import Policy, utcnow

router = APIRouter(tags=["policies"])


class FloodTerms(BaseModel):
    rain_24h_mm: float = Field(gt=0, le=1000)
    water_level_cm: float = Field(gt=0, le=500)
    duration_hours: float = Field(gt=0, le=72)


class DroughtTerms(BaseModel):
    dry_days: int = Field(gt=0, le=120)
    soil_moisture_pct_below: float = Field(gt=0, lt=100)


class Tiers(BaseModel):
    moderate: float = Field(gt=0, le=1)
    severe: float = Field(gt=0, le=1)
    extreme: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def ordered(self):
        if not (self.moderate <= self.severe <= self.extreme):
            raise ValueError("tiers must rise: moderate <= severe <= extreme")
        return self


class PolicyIn(BaseModel):
    coverage_inr: float = Field(gt=0, le=10_000_000)
    flood: FloodTerms
    drought: DroughtTerms
    tiers: Tiers
    tier_rules: dict[str, dict[str, dict[str, float]]] = Field(default_factory=dict)
    min_confidence: float = Field(ge=0.5, le=1)
    active_from: date
    active_to: date
    max_payouts_per_season: Optional[int] = Field(default=None, ge=1, le=12)

    @model_validator(mode="after")
    def period(self):
        if self.active_to < self.active_from:
            raise ValueError("active_to must be on or after active_from")
        for etype, rules in self.tier_rules.items():
            if etype not in ("flood", "drought"):
                raise ValueError(f"unknown event type in tier_rules: {etype}")
            if not set(rules) <= {"moderate", "severe", "extreme"}:
                raise ValueError("tier_rules tiers must be moderate, severe or extreme")
        return self


def _policy(session: Session, farm_id: str) -> Policy:
    p = session.exec(select(Policy).where(Policy.farm_id == farm_id)).first()
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no policy for farm {farm_id}")
    return p


@router.get("/policies/{farm_id}")
def get_policy(farm_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    return _policy(session, farm_id).data


@router.put("/policies/{farm_id}")
def put_policy(farm_id: str, body: PolicyIn, session: Session = Depends(get_session)) -> dict[str, Any]:
    p = _policy(session, farm_id)
    data = body.model_dump(mode="json", exclude_none=True)
    p.data = {"policy_id": p.policy_id, "farm_id": farm_id, **data}
    p.updated_at = utcnow()
    session.add(p)
    session.commit()
    return p.data
