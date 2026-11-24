"""Event hashing (spec section 9). Pure functions.

The hash covers {event_id, farm_id, type, window, sensor readings summary,
weather summary, risk, evidence, verification_status, tier} as canonical JSON
(keys sorted, no whitespace, floats rounded to 3 places), then SHA-256.

Only this hash, never personal data, goes on-chain.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Optional, Sequence

FLOAT_PLACES = 3


def _normalise(x: Any) -> Any:
    """Make values hash-stable: round floats, turn tuples into lists, keep None."""
    if isinstance(x, bool) or x is None or isinstance(x, (int, str)):
        return x
    if isinstance(x, float):
        r = round(x, FLOAT_PLACES)
        return 0.0 if r == 0 else r  # no "-0.0"
    if isinstance(x, dict):
        return {str(k): _normalise(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_normalise(v) for v in x]
    raise TypeError(f"cannot hash value of type {type(x).__name__}")


def canonical_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(_normalise(payload), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def sha256_hex(payload: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def readings_summary(readings: Sequence[Any]) -> dict[str, Any]:
    if not readings:
        return {"count": 0}
    return {
        "count": len(readings),
        "first_seq": readings[0].seq,
        "last_seq": readings[-1].seq,
        "first_ts": readings[0].ts,
        "last_ts": readings[-1].ts,
        "max_rain_24h_mm": max(r.rain_mm_24h for r in readings),
        "total_rain_interval_mm": sum(r.rain_mm_interval for r in readings),
        "max_water_level_cm": max(r.water_level_cm for r in readings),
        "min_soil_moisture_pct": min(r.soil_moisture_pct for r in readings),
        "max_soil_moisture_pct": max(r.soil_moisture_pct for r in readings),
        "max_temp_c": max(r.temp_c for r in readings),
    }


def weather_summary(snapshot: Optional[Any]) -> dict[str, Any]:
    if snapshot is None:
        return {}
    f = snapshot.forecast or {}
    return {
        "snapshot_id": snapshot.id,
        "source": snapshot.source,
        "observed_rain_24h_mm": f.get("observed_rain_24h_mm"),
        "days_since_rain_gt2mm": f.get("days_since_rain_gt2mm"),
        "forecast_rain_mm": [d.get("rain_mm") for d in f.get("daily", [])],
    }


def event_payload(event: Any, window: dict[str, Any], readings: Sequence[Any], weather: Optional[Any]) -> dict[str, Any]:
    return {
        "event_id": event.event_id,
        "farm_id": event.farm_id,
        "type": event.type,
        "window": window,
        "readings": readings_summary(readings),
        "weather": weather_summary(weather),
        "risk": event.risk_score,
        "evidence": event.evidence,
        "verification_status": event.verification_status,
        "tier": event.tier,
    }


def event_hash(event: Any, window: dict[str, Any], readings: Sequence[Any], weather: Optional[Any]) -> str:
    return sha256_hex(event_payload(event, window, readings, weather))
