"""Verification and anti-fraud (spec section 7). Pure functions, no I/O.

Decides whether a candidate event's evidence is trustworthy:
    verified          cross-checks pass, no anomaly, confidence >= policy min_confidence
    anomaly           the sensor disagrees with other sources or behaves impossibly
    insufficient_data sensor offline (weather + satellite only, manual review),
                      or the evidence is not yet strong enough

Only `verified` events can ever be considered for a payout, and even then the
policy engine (fixed rules) makes the final call.
"""
from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass
from typing import Any, Optional, Sequence

from .risk_engine import clip, norm

PASS, FAIL, NA = "pass", "fail", "n/a"

# 7.1 cross-source consistency
CROSS_REL_TOL = 0.25
CROSS_ABS_TOL_MM = 15.0
# 7.2 physical plausibility
RAIN_10MIN_MAX_MM = 50.0
LEVEL_JUMP_5MIN_MAX_CM = 20.0
HEAVY_RAIN_INTERVAL_MM = 5.0
SOIL_DROP_PCT = 2.0
# 7.4 sensor trust
TRUST_START = 0.8
TRUST_AGREE = +0.01
TRUST_DISAGREE = -0.15
TRUST_DROPOUT = -0.05
TRUST_BAD_SIG = -0.05
TRUST_MAX = 0.99
# 7.5 offline fallback
OFFLINE_AFTER_SIM_S = 10 * 60   # 10 missed one-minute readings
OFFLINE_CONFIDENCE_FACTOR = 0.8  # "reduced" confidence

EVIDENCE_WEIGHTS = {"iot": 0.25, "water_level": 0.20, "soil": 0.15, "weather": 0.20, "satellite": 0.20}


@dataclass
class Check:
    name: str
    status: str  # pass | fail | n/a
    detail: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


# --- 7.1 cross-source consistency ------------------------------------------

def cross_source_check(sensor_rain_24h_mm: Optional[float], others: dict[str, Optional[float]]) -> Check:
    """Pass if the sensor's 24 h rain is within max(25%, 15 mm) of the median of the other sources."""
    if sensor_rain_24h_mm is None:
        return Check("cross_source", NA, "No sensor reading to compare.")
    vals = {k: v for k, v in others.items() if v is not None}
    if not vals:
        return Check("cross_source", NA, "No other rain source available.")
    med = statistics.median(vals.values())
    tol = max(CROSS_REL_TOL * med, CROSS_ABS_TOL_MM)
    diff = abs(sensor_rain_24h_mm - med)
    srcs = ", ".join(f"{k} {v:.0f} mm" for k, v in vals.items())
    if diff <= tol:
        return Check("cross_source", PASS,
                     f"Sensor {sensor_rain_24h_mm:.0f} mm agrees with the others (median {med:.0f} mm: {srcs}).")
    return Check("cross_source", FAIL,
                 f"Sensor {sensor_rain_24h_mm:.0f} mm is {diff:.0f} mm from the median of the others "
                 f"({med:.0f} mm: {srcs}); allowed {tol:.0f} mm.")


# --- 7.2 physical plausibility -----------------------------------------------

def plausibility_checks(readings: Sequence[Any], speed: float) -> list[Check]:
    """`readings` oldest -> newest (objects with ts, rain_mm_interval, water_level_cm, soil_moisture_pct).

    Windows are measured in simulated time: (ts difference) x speed.
    """
    if not readings:
        return [Check("plausibility", NA, "No readings.")]
    latest = readings[-1]

    def within(r, sim_s):
        return (latest.ts - r.ts) * speed <= sim_s

    out: list[Check] = []
    rain_10 = sum(r.rain_mm_interval for r in readings if within(r, 600))
    out.append(Check("rain_rate", FAIL if rain_10 > RAIN_10MIN_MAX_MM else PASS,
                     f"{rain_10:.1f} mm of rain in the last 10 min (limit {RAIN_10MIN_MAX_MM:.0f} mm)."))

    recent = [r for r in readings if within(r, 300)]
    jump = latest.water_level_cm - min(r.water_level_cm for r in recent)
    out.append(Check("water_level_jump", FAIL if jump > LEVEL_JUMP_5MIN_MAX_CM else PASS,
                     f"Water level rose {max(jump, 0):.1f} cm in the last 5 min (limit {LEVEL_JUMP_5MIN_MAX_CM:.0f} cm)."))

    soil_bad = None
    for prev, cur in zip(readings, readings[1:]):
        if within(cur, 600) and cur.rain_mm_interval >= HEAVY_RAIN_INTERVAL_MM \
                and prev.soil_moisture_pct - cur.soil_moisture_pct >= SOIL_DROP_PCT:
            soil_bad = cur
    out.append(Check(
        "soil_vs_rain", FAIL if soil_bad else PASS,
        "Soil moisture fell while heavy rain was recorded." if soil_bad else "Soil moisture moves with the rain.",
    ))
    return out


def anomaly_check(flagged: Optional[bool], score: Optional[float], threshold: Optional[float],
                  out_of_range: Sequence[str] = ()) -> Check:
    if flagged is None:
        return Check("anomaly_model", NA, "Not enough history for the anomaly model.")
    if flagged:
        why = f"rate outside normal data: {', '.join(out_of_range)}" if out_of_range else \
              f"score {score:.2f} above {threshold:.2f}"
        return Check("anomaly_model", FAIL, f"Sensor anomaly ({why}).")
    return Check("anomaly_model", PASS, f"Readings look normal (score {score:.2f}, limit {threshold:.2f}).")


# --- evidence and confidence ---------------------------------------------------

def event_evidence(
    event_type: str,
    policy: dict[str, Any],
    *,
    online: bool,
    rain_24h_mm: Optional[float],
    water_level_cm: Optional[float],
    soil_moisture_pct: Optional[float],
    weather_rain_24h_mm: Optional[float],
    forecast_rain_7d_mm: Optional[float],
    days_since_rain: Optional[float],
    flooded_fraction: Optional[float],
    ndvi: Optional[float],
    ndvi_baseline: Optional[float],
) -> dict[str, Optional[float]]:
    """How strongly each source supports the event type, 0..1, relative to the policy thresholds.

    Offline sensors give None (no data), never 0.
    """
    def r(x):
        return None if x is None else round(clip(x, 0, 1), 3)

    sensor = online
    if event_type == "flood":
        f = policy["flood"]
        return {
            "iot": r(rain_24h_mm / f["rain_24h_mm"]) if sensor and rain_24h_mm is not None else None,
            "water_level": r(water_level_cm / f["water_level_cm"]) if sensor and water_level_cm is not None else None,
            "soil": r(norm(soil_moisture_pct, 50, 90)) if sensor and soil_moisture_pct is not None else None,
            "weather": r(weather_rain_24h_mm / f["rain_24h_mm"]) if weather_rain_24h_mm is not None else None,
            "satellite": r(flooded_fraction / 0.6) if flooded_fraction is not None else None,
        }
    d = policy["drought"]
    drop = None
    if ndvi is not None and ndvi_baseline:
        drop = clip(1 - ndvi / ndvi_baseline, 0, 1)
    return {
        "iot": r(days_since_rain / d["dry_days"]) if sensor and days_since_rain is not None else None,
        "water_level": r(1 - water_level_cm / 5) if sensor and water_level_cm is not None else None,
        "soil": r((45 - soil_moisture_pct) / (45 - d["soil_moisture_pct_below"]))
        if sensor and soil_moisture_pct is not None else None,
        "weather": r(1 - norm(forecast_rain_7d_mm, 0, 60)) if forecast_rain_7d_mm is not None else None,
        "satellite": r(drop / 0.2) if drop is not None else None,
    }


def confidence(evidence: dict[str, Optional[float]], trust: float, *, online: bool) -> float:
    """Weighted mean of the available evidence x sensor trust (x0.8 'reduced' when offline)."""
    avail = {k: v for k, v in evidence.items() if v is not None}
    if not avail:
        return 0.0
    w = sum(EVIDENCE_WEIGHTS[k] for k in avail)
    mean = sum(EVIDENCE_WEIGHTS[k] * v for k, v in avail.items()) / w
    c = mean * trust
    if not online:
        c *= OFFLINE_CONFIDENCE_FACTOR
    return round(clip(c, 0, 1), 3)


# --- 7.5 decision ----------------------------------------------------------------

def decide(*, online: bool, checks: Sequence[Check], confidence_value: float, min_confidence: float
           ) -> tuple[str, list[str], bool]:
    """Return (status, reasons, manual_review)."""
    failed = [c for c in checks if c.status == FAIL]
    if failed:
        return "anomaly", ["Sensor Anomaly: " + c.detail for c in failed], False
    if not online:
        return "insufficient_data", [
            "The farm sensor is offline. Using weather and satellite (simulated) only.",
            f"Confidence is reduced to {confidence_value:.2f}. A person must review this event.",
        ], True
    cross = next((c for c in checks if c.name == "cross_source"), None)
    if cross is None or cross.status != PASS:
        return "insufficient_data", ["Rain could not be cross-checked against other sources."], False
    if confidence_value < min_confidence:
        return "insufficient_data", [
            f"Confidence {confidence_value:.2f} is below the policy minimum {min_confidence:.2f}."], False
    return "verified", [
        "Sensor, weather and neighbour readings agree.",
        "No sensor anomaly found.",
        f"Confidence {confidence_value:.2f} meets the policy minimum {min_confidence:.2f}.",
    ], False


# --- 7.4 trust ---------------------------------------------------------------------

def update_trust(trust: float, *, disagreed: bool, agreed: bool) -> float:
    if disagreed:
        trust += TRUST_DISAGREE
    elif agreed:
        trust += TRUST_AGREE
    return round(clip(trust, 0.0, TRUST_MAX), 3)


def is_online(latest_ts: Optional[int], now_ts: int, speed: float) -> bool:
    return latest_ts is not None and (now_ts - latest_ts) * speed <= OFFLINE_AFTER_SIM_S
