"""Simulated satellite view (NDVI and flooded fraction). ALWAYS labelled "simulated".

No real satellite data is used in this demo. Values are derived from the farm's
latest sensor reading plus small, repeatable noise, so they move with the
scenario the way a real pass might.
"""
from __future__ import annotations

import random
from typing import Any, Optional

from ..models import Reading, SatelliteSnapshot
from .risk_engine import clip, norm

LABEL = "simulated"

# Healthy-canopy NDVI by crop (illustrative).
NDVI_BASELINE = {"rice": 0.78, "groundnut": 0.70, "cotton": 0.72}


def snapshot(farm_id: str, crop: str, reading: Optional[Reading]) -> SatelliteSnapshot:
    baseline = NDVI_BASELINE.get(crop, 0.72)
    if reading is None:
        return SatelliteSnapshot(farm_id=farm_id, ndvi=baseline, ndvi_baseline=baseline, flooded_fraction=0.0)
    rng = random.Random(f"{farm_id}:{reading.ts}")  # repeatable per reading
    flooded = norm(reading.water_level_cm, 10, 40)
    dryness = 1 - norm(reading.soil_moisture_pct, 15, 45)
    ndvi = clip(baseline * (1 - 0.30 * flooded - 0.35 * dryness) + rng.uniform(-0.01, 0.01), 0, 1)
    return SatelliteSnapshot(
        farm_id=farm_id,
        ndvi=round(ndvi, 3),
        ndvi_baseline=baseline,
        flooded_fraction=round(flooded, 3),
        simulated=True,
    )


def to_dict(s: SatelliteSnapshot) -> dict[str, Any]:
    return {
        "label": LABEL,
        "simulated": True,
        "ndvi": s.ndvi,
        "ndvi_baseline": s.ndvi_baseline,
        "flooded_fraction": s.flooded_fraction,
    }
