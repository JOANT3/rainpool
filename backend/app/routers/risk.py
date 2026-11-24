"""GET /farms/{id}/risk and /farms/{id}/forecast-risk (spec section 6).

Risk scores predict and explain. They never decide payouts.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel import Session, col, select

from ..db import get_session
from ..models import Device, Farm, Reading, RiskScore
from ..services import risk_engine, satellite_sim

router = APIRouter(prefix="/farms", tags=["risk"])

NOTICE = (
    "Thresholds, weights and crop factors are simulated placeholders, not actuarially validated. "
    "Satellite data is simulated. Risk scores never decide a payout; fixed policy rules do."
)


def _farm(session: Session, farm_id: str) -> Farm:
    farm = session.get(Farm, farm_id)
    if farm is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown farm {farm_id}")
    return farm


def latest_reading(session: Session, farm_id: str) -> Reading | None:
    own = select(Device.id).where(Device.farm_id == farm_id, Device.is_neighbour == False)  # noqa: E712
    return session.exec(
        select(Reading)
        .where(col(Reading.device_id).in_(own))
        .order_by(col(Reading.ts).desc(), col(Reading.seq).desc())
        .limit(1)
    ).first()


def _context(request: Request, session: Session, farm: Farm):
    reading = latest_reading(session, farm.id)
    if reading is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "no sensor readings yet for this farm; start the simulator or the sensor node",
        )
    settings = request.app.state.settings
    weather = request.app.state.weather.get(
        session, farm, demo_mode=settings.demo_mode, scenario=request.app.state.demo["name"]
    )
    return reading, weather


def compute_risk(request: Request, session: Session, farm: Farm) -> dict[str, Any]:
    reading, weather = _context(request, session, farm)
    daily = weather["daily"]
    sat = satellite_sim.snapshot(farm.id, farm.crop, reading)
    inp = risk_engine.RiskInputs(
        rain_24h_mm=reading.rain_mm_24h,
        water_level_cm=reading.water_level_cm,
        soil_moisture_pct=reading.soil_moisture_pct,
        temp_c=reading.temp_c,
        forecast_rain_72h_mm=sum(d["rain_mm"] for d in daily[:3]),
        forecast_rain_7d_mm=sum(d["rain_mm"] for d in daily[:7]),
        # A wet sensor reading overrides the weather history.
        days_since_rain=0 if reading.rain_mm_24h > risk_engine.RAIN_DAY_MM else weather["days_since_rain_gt2mm"],
        crop=farm.crop,
        stage=farm.stage,
        observed_weather_rain_24h_mm=weather["observed_rain_24h_mm"],
        ndvi=sat.ndvi,
        ndvi_baseline=sat.ndvi_baseline,
        flooded_fraction=sat.flooded_fraction,
    )
    result = risk_engine.assess(inp)

    # Store one score (and satellite view) per new reading, not per request.
    last = session.exec(
        select(RiskScore).where(RiskScore.farm_id == farm.id).order_by(col(RiskScore.computed_at).desc()).limit(1)
    ).first()
    if last is None or last.evidence.get("reading_seq") != reading.seq or last.evidence.get("weather_source") != weather["source"]:
        session.add(sat)
        session.add(RiskScore(
            farm_id=farm.id,
            flood=result.flood,
            drought=result.drought,
            crop_stress=result.crop_stress,
            evidence={**result.evidence, "reading_seq": reading.seq, "weather_source": weather["source"]},
        ))
        session.commit()

    return {
        "farm_id": farm.id,
        "crop": farm.crop,
        "stage": farm.stage,
        **result.to_dict(),
        "inputs": {k: v for k, v in vars(inp).items() if k not in ("crop", "stage")},
        "reading": {"device_id": reading.device_id, "seq": reading.seq, "ts": reading.ts},
        "weather": {k: weather[k] for k in ("source", "simulated", "fetched_at", "cached_from", "note")},
        "satellite": satellite_sim.to_dict(sat),
        "notice": NOTICE,
    }


@router.get("/{farm_id}/risk")
def get_risk(farm_id: str, request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    return compute_risk(request, session, _farm(session, farm_id))


@router.get("/{farm_id}/forecast-risk")
def get_forecast_risk(farm_id: str, request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    farm = _farm(session, farm_id)
    reading, weather = _context(request, session, farm)
    daily = weather["daily"]
    days = risk_engine.forecast_risk(
        soil_moisture_pct=reading.soil_moisture_pct,
        water_level_cm=reading.water_level_cm,
        days_since_rain=0 if reading.rain_mm_24h > risk_engine.RAIN_DAY_MM else weather["days_since_rain_gt2mm"],
        daily_rain_mm=[d["rain_mm"] for d in daily],
        daily_temp_max_c=[d["temp_max_c"] for d in daily],
        crop=farm.crop,
        stage=farm.stage,
    )
    for d, w in zip(days, daily):
        d["date"] = w["date"]
    peak = max(days, key=lambda d: d["overall"]) if days else None
    return {
        "farm_id": farm.id,
        "days": days,
        "peak": peak,
        "weather": {k: weather[k] for k in ("source", "simulated", "fetched_at", "cached_from", "note")},
        "notice": NOTICE,
    }
