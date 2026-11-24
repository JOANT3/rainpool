"""Risk engine (spec section 6). Pure functions: no I/O, no network, no ML.

Risk scores predict and explain. They never decide a payout on their own;
the policy engine does that from objective rules.

All sub-scores are 0..1; public scores are multiplied by 100.
Weights, ranges and crop factors are simulated placeholders.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import yaml

CROP_FACTORS_FILE = Path(__file__).resolve().parents[1] / "crop_factors.yaml"

# Forecast projection constants (section 6: "projected simply").
SOIL_GAIN_PER_MM = 0.3       # soil moisture % points per mm of rain
SOIL_DECAY_PER_DAY = 1.5     # % points lost per day ...
SOIL_HEAT_DECAY = 0.25       # ... plus this per degree of max temp above 30 C
LEVEL_GAIN_PER_MM = 0.15     # cm of standing water per mm of rain
LEVEL_KEEP_PER_DAY = 0.8     # share of standing water left the next day
RAIN_DAY_MM = 2.0            # a day with more than this counts as a rain day

GREEN_BELOW = 40
RED_FROM = 70


def norm(x: float, lo: float, hi: float) -> float:
    """clip((x - lo) / (hi - lo), 0, 1)"""
    return clip((x - lo) / (hi - lo), 0.0, 1.0)


def clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


@lru_cache(maxsize=4)
def load_crop_factors(path: Path = CROP_FACTORS_FILE) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def crop_factor(factors: dict[str, Any], crop: str, stage: str, kind: str) -> tuple[float, bool]:
    """Return (factor, found). kind is "flooding" or "drought". Unknown crop or stage -> 1.0."""
    value = factors.get(crop, {}).get(f"{kind}_sensitivity", {}).get(stage)
    return (float(value), True) if value is not None else (1.0, False)


@dataclass(frozen=True)
class RiskInputs:
    rain_24h_mm: float
    water_level_cm: float
    soil_moisture_pct: float
    temp_c: float
    forecast_rain_72h_mm: float
    forecast_rain_7d_mm: float
    days_since_rain: float          # days since the last day with rain > 2 mm
    crop: str
    stage: str
    observed_weather_rain_24h_mm: Optional[float] = None
    ndvi: Optional[float] = None          # simulated satellite
    ndvi_baseline: Optional[float] = None
    flooded_fraction: Optional[float] = None


@dataclass
class RiskResult:
    flood: float        # 0..100
    drought: float      # 0..100
    crop_stress: float  # 0..100
    level: str          # green | amber | red
    primary: str        # flood | drought
    components: dict[str, dict[str, float]] = field(default_factory=dict)
    evidence: dict[str, dict[str, Optional[float]]] = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def flood_score(inp: RiskInputs, factors: dict[str, Any]) -> tuple[float, dict[str, float]]:
    rain = norm(inp.rain_24h_mm, 20, 200)
    level = norm(inp.water_level_cm, 5, 40)
    soil_sat = norm(inp.soil_moisture_pct, 50, 100)
    fcst_rain = norm(inp.forecast_rain_72h_mm, 20, 250)
    raw = 0.35 * rain + 0.30 * level + 0.20 * soil_sat + 0.15 * fcst_rain
    factor, _ = crop_factor(factors, inp.crop, inp.stage, "flooding")
    score = clip(raw * factor, 0, 1)
    return score, {"rain": rain, "level": level, "soil_sat": soil_sat, "fcst_rain": fcst_rain,
                   "raw": raw, "crop_factor": factor, "score": score}


def drought_score(inp: RiskInputs, factors: dict[str, Any]) -> tuple[float, dict[str, float]]:
    dry = norm(inp.days_since_rain, 3, 21)
    soil = 1 - norm(inp.soil_moisture_pct, 10, 45)
    heat = norm(inp.temp_c, 30, 42)
    fcst = 1 - norm(inp.forecast_rain_7d_mm, 0, 60)
    raw = 0.35 * dry + 0.30 * soil + 0.15 * heat + 0.20 * fcst
    factor, _ = crop_factor(factors, inp.crop, inp.stage, "drought")
    score = clip(raw * factor, 0, 1)
    return score, {"dry": dry, "soil": soil, "heat": heat, "fcst": fcst,
                   "raw": raw, "crop_factor": factor, "score": score}


def ndvi_drop(ndvi: Optional[float], baseline: Optional[float]) -> float:
    if ndvi is None or not baseline:
        return 0.0
    return clip(1 - ndvi / baseline, 0, 1)


def crop_stress_score(flood: float, drought: float, ndvi: Optional[float], baseline: Optional[float]) -> float:
    """max(flood, drought) blended 0.8 / 0.2 with the simulated NDVI drop."""
    return clip(0.8 * max(flood, drought) + 0.2 * ndvi_drop(ndvi, baseline), 0, 1)


def risk_level(score_pct: float) -> str:
    if score_pct >= RED_FROM:
        return "red"
    if score_pct >= GREEN_BELOW:
        return "amber"
    return "green"


def _evidence(inp: RiskInputs, fc: dict[str, float], dc: dict[str, float]) -> dict[str, dict[str, Optional[float]]]:
    """Per-source agreement (0..1) with each event type: the 'AI Confidence Layer' bars.

    None means the source had no data, which is different from 0 (data that disagrees).
    """
    weather_obs = inp.observed_weather_rain_24h_mm
    flood = {
        "iot": fc["rain"],
        "water_level": fc["level"],
        "soil": fc["soil_sat"],
        "weather": None if weather_obs is None else norm(weather_obs, 20, 200),
        "satellite": inp.flooded_fraction,
    }
    drought = {
        "iot": dc["dry"],
        "water_level": 1 - norm(inp.water_level_cm, 0, 10),
        "soil": dc["soil"],
        "weather": dc["fcst"],
        "satellite": None if inp.ndvi is None else clip(ndvi_drop(inp.ndvi, inp.ndvi_baseline) / 0.3, 0, 1),
    }
    rnd = lambda d: {k: (None if v is None else round(v, 3)) for k, v in d.items()}  # noqa: E731
    return {"flood": rnd(flood), "drought": rnd(drought)}


def _reasons(inp: RiskInputs, fc: dict[str, float], dc: dict[str, float], factors: dict[str, Any]) -> list[str]:
    out = []
    if fc["rain"] > 0:
        out.append(f"Sensor rain in the last 24 h is {inp.rain_24h_mm:.0f} mm.")
    if fc["level"] > 0:
        out.append(f"Standing water is {inp.water_level_cm:.0f} cm.")
    if fc["fcst_rain"] > 0:
        out.append(f"{inp.forecast_rain_72h_mm:.0f} mm of rain is forecast in the next 3 days.")
    if dc["dry"] > 0:
        out.append(f"No real rain for {inp.days_since_rain:.0f} days.")
    if dc["soil"] > 0.5:
        out.append(f"Soil moisture is low at {inp.soil_moisture_pct:.0f}%.")
    for kind, comp in (("flood", fc), ("drought", dc)):
        if comp["crop_factor"] != 1.0:
            out.append(f"{inp.crop.title()} at {inp.stage} stage: {kind} sensitivity x{comp['crop_factor']:g}.")
    for kind in ("flooding", "drought"):
        if not crop_factor(factors, inp.crop, inp.stage, kind)[1]:
            out.append(f"No {kind} factor for {inp.crop}/{inp.stage}; using 1.0.")
    return out or ["All readings are in the normal range."]


def assess(inp: RiskInputs, factors: Optional[dict[str, Any]] = None) -> RiskResult:
    factors = load_crop_factors() if factors is None else factors
    flood, fc = flood_score(inp, factors)
    drought, dc = drought_score(inp, factors)
    stress = crop_stress_score(flood, drought, inp.ndvi, inp.ndvi_baseline)
    top = max(flood, drought)
    return RiskResult(
        flood=round(flood * 100, 1),
        drought=round(drought * 100, 1),
        crop_stress=round(stress * 100, 1),
        level=risk_level(top * 100),
        primary="flood" if flood >= drought else "drought",
        components={"flood": {k: round(v, 4) for k, v in fc.items()},
                    "drought": {k: round(v, 4) for k, v in dc.items()}},
        evidence=_evidence(inp, fc, dc),
        reasons=_reasons(inp, fc, dc, factors),
    )


def forecast_risk(
    *,
    soil_moisture_pct: float,
    water_level_cm: float,
    days_since_rain: float,
    daily_rain_mm: list[float],
    daily_temp_max_c: list[float],
    crop: str,
    stage: str,
    factors: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Run the same formulas for each forecast day (day 1 = today).

    Soil and standing water are projected simply: soil += 0.3 * rain, level +=
    0.15 * rain, each with a daily decay. Forecast windows look ahead from each
    day and are cut off at the end of the forecast.
    """
    factors = load_crop_factors() if factors is None else factors
    soil, level, dry_days = soil_moisture_pct, water_level_cm, days_since_rain
    out = []
    for i, (rain, tmax) in enumerate(zip(daily_rain_mm, daily_temp_max_c)):
        soil = clip(soil + SOIL_GAIN_PER_MM * rain - SOIL_DECAY_PER_DAY - SOIL_HEAT_DECAY * max(0.0, tmax - 30), 0, 100)
        level = max(0.0, level * LEVEL_KEEP_PER_DAY + LEVEL_GAIN_PER_MM * rain)
        dry_days = 0 if rain > RAIN_DAY_MM else dry_days + 1
        inp = RiskInputs(
            rain_24h_mm=rain,
            water_level_cm=level,
            soil_moisture_pct=soil,
            temp_c=tmax,
            forecast_rain_72h_mm=sum(daily_rain_mm[i + 1:i + 4]),
            forecast_rain_7d_mm=sum(daily_rain_mm[i + 1:i + 8]),
            days_since_rain=dry_days,
            crop=crop,
            stage=stage,
        )
        flood, _ = flood_score(inp, factors)
        drought, _ = drought_score(inp, factors)
        top = max(flood, drought)
        out.append({
            "day": i + 1,
            "rain_mm": round(rain, 1),
            "temp_max_c": round(tmax, 1),
            "soil_moisture_pct": round(soil, 1),
            "water_level_cm": round(level, 1),
            "flood": round(flood * 100, 1),
            "drought": round(drought * 100, 1),
            "overall": round(top * 100, 1),
            "level": risk_level(top * 100),
        })
    return out
