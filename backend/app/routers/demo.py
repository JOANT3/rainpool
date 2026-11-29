"""Demo scenario switch (spec section 11). Only available in DEMO_MODE.

The simulator polls GET /demo/scenario and follows it, so the Demo page can
switch scenarios with no hardware. POST /demo/reset clears the demo data.
"""
from __future__ import annotations

import copy

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlmodel import Session, delete, select

from ..models import (Alert, Device, Event, Payout, Policy, PoolStats, Reading, RiskScore,
                      SatelliteSnapshot, WeatherSnapshot)
from ..scenarios import load_scenarios
from ..seed import DEFAULT_POLICY
from ..services.verification import TRUST_START

router = APIRouter(prefix="/demo", tags=["demo"])


class ScenarioIn(BaseModel):
    name: str
    speed: float = Field(1.0, gt=0, le=3600)


def _require_demo(request: Request) -> None:
    if not request.app.state.settings.demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "demo endpoints need DEMO_MODE=true")


@router.get("/scenario")
def get_scenario(request: Request) -> dict:
    _require_demo(request)
    scenarios = load_scenarios()
    return {
        **request.app.state.demo,
        "available": {k: v.get("description", "") for k, v in scenarios.items()},
    }


@router.post("/scenario")
def set_scenario(body: ScenarioIn, request: Request) -> dict:
    _require_demo(request)
    if body.name not in load_scenarios():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"unknown scenario {body.name!r}")
    request.app.state.demo = {"name": body.name, "speed": body.speed}
    return request.app.state.demo


@router.post("/reset")
def reset(request: Request) -> dict:
    """Clear demo data (readings, events, payouts, alerts, snapshots) and restore
    the policy, sensor trust and the `normal` scenario. Device sequence numbers
    are kept so old signed readings can never be replayed. Payouts already made
    on a chain stay there; new events get new on-chain ids."""
    _require_demo(request)
    with Session(request.app.state.engine) as s:
        for model in (Payout, Event, Alert, RiskScore, SatelliteSnapshot, WeatherSnapshot, Reading, PoolStats):
            s.exec(delete(model))
        for d in s.exec(select(Device)).all():
            d.trust = TRUST_START
            d.bad_sig_count = 0
            d.offline_since = None
            d.last_checked_seq = d.last_seq
            s.add(d)
        p = s.get(Policy, DEFAULT_POLICY["policy_id"])
        if p is not None:
            p.data = copy.deepcopy(DEFAULT_POLICY)
            s.add(p)
        s.commit()
    request.app.state.demo = {"name": "normal", "speed": request.app.state.demo.get("speed", 60.0)}
    return {"status": "reset", **request.app.state.demo}
