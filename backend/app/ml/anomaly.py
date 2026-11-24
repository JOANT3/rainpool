"""Sensor anomaly model (spec section 7.3): IsolationForest on synthetic normal data.

Features, per reading compared with the previous one (rates per minute):
    rain rate (mm/min), water level rate (cm/min), soil moisture rate (%/min),
    temperature (C), hour of day.

"Normal" here means physically plausible, so it includes heavy-but-real rain
with water and soil rising, droughts with soil falling, and recessions after
rain. A rain gauge claiming 500 mm in one interval while water and soil do not
move is far outside that.

The model only flags sensor anomalies. It never decides a payout.
"""
from __future__ import annotations

import logging
import pickle
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np
from sklearn.ensemble import IsolationForest

log = logging.getLogger("rainpool.anomaly")

MODEL_FILE = Path(__file__).with_name("anomaly_model.pkl")
FEATURES = ("rain_rate", "level_rate", "soil_rate", "temp_c", "hour")
SEED = 20260601
N_SAMPLES = 6000
# Margin below the 0.1th percentile of training scores: only clear outliers are flagged.
THRESHOLD_MARGIN = 0.03


def synthetic_normal(n: int = N_SAMPLES, seed: int = SEED) -> np.ndarray:
    rng = np.random.default_rng(seed)
    regime = rng.choice(4, size=n, p=[0.45, 0.25, 0.15, 0.15])  # calm, heavy rain, drought, recession
    rain = np.zeros(n)
    level = np.zeros(n)
    soil = np.zeros(n)

    calm = regime == 0
    tips = rng.random(calm.sum()) < 0.08
    rain[calm] = np.where(tips, 0.2 * rng.integers(1, 4, calm.sum()), 0.0)
    level[calm] = 0.2 * rain[calm] * rng.random(calm.sum()) + rng.normal(0, 0.05, calm.sum())
    soil[calm] = 0.5 * rain[calm] * rng.random(calm.sum()) + rng.normal(0, 0.15, calm.sum())

    heavy = regime == 1
    k = heavy.sum()
    rain[heavy] = 0.2 * rng.integers(1, 21, k)  # 0.2 .. 4.0 mm/min (very heavy but real)
    # Water and soil rise with rain, up to the physical rate, or stay flat when already full.
    level[heavy] = 0.2 * rain[heavy] * rng.random(k) + rng.normal(0, 0.08, k)
    soil[heavy] = 0.5 * rain[heavy] * rng.random(k) + rng.normal(0, 0.15, k)

    dry = regime == 2
    k = dry.sum()
    soil[dry] = rng.uniform(-0.8, 0.1, k)
    level[dry] = rng.uniform(-0.3, 0.05, k)

    rec = regime == 3
    k = rec.sum()
    level[rec] = rng.uniform(-0.5, 0.05, k)
    soil[rec] = rng.uniform(-0.3, 0.1, k)

    temp = rng.uniform(18, 44, n)
    hour = rng.uniform(0, 24, n)
    return np.column_stack([rain, level, soil, temp, hour])


# Isolation trees cannot extrapolate: a value far outside the training data lands in
# the same leaf as the most extreme training value. So the model also flags any rate
# feature beyond the training range by more than this share of that range.
ENVELOPE_MARGIN = 0.25
ENVELOPE_FEATURES = (0, 1, 2)  # rain, level and soil rates


@dataclass
class AnomalyModel:
    forest: IsolationForest
    threshold: float
    lo: list[float]
    hi: list[float]

    def score(self, features: list[float]) -> float:
        """IsolationForest anomaly score: higher is more anomalous."""
        return float(-self.forest.score_samples(np.asarray([features], dtype=float))[0])

    def out_of_range(self, features: list[float]) -> list[str]:
        out = []
        for i in ENVELOPE_FEATURES:
            span = self.hi[i] - self.lo[i]
            if not (self.lo[i] - ENVELOPE_MARGIN * span <= features[i] <= self.hi[i] + ENVELOPE_MARGIN * span):
                out.append(FEATURES[i])
        return out

    def is_anomaly(self, features: list[float]) -> tuple[bool, float, list[str]]:
        """(flagged, score, out-of-range features). Flagged if the score is above the
        threshold or a rate is far outside anything seen in normal data."""
        s = self.score(features)
        oor = self.out_of_range(features)
        return (s > self.threshold or bool(oor)), s, oor


def train(n: int = N_SAMPLES, seed: int = SEED) -> AnomalyModel:
    X = synthetic_normal(n, seed)
    forest = IsolationForest(n_estimators=100, random_state=seed).fit(X)
    scores = -forest.score_samples(X)
    threshold = float(np.quantile(scores, 0.999) + THRESHOLD_MARGIN)
    return AnomalyModel(forest=forest, threshold=threshold, lo=X.min(axis=0).tolist(), hi=X.max(axis=0).tolist())


@lru_cache(maxsize=1)
def load_model(path: Optional[Path] = MODEL_FILE) -> AnomalyModel:
    """Load the trained model, or train it in memory (about a second) if the file is missing."""
    if path is not None and path.is_file():
        try:
            with open(path, "rb") as fh:
                return pickle.load(fh)
        except Exception as exc:  # e.g. scikit-learn version change
            log.warning("could not load %s (%s); retraining", path, exc)
    return train()


def features(prev, cur, speed: float) -> list[float]:
    """Feature vector for reading `cur` after `prev` (Reading rows). speed = demo time compression."""
    dt_min = (cur.ts - prev.ts) * speed / 60
    dt_min = min(max(dt_min, 1.0), 60.0)  # nominal 1 min interval; clamp gaps
    import time as _t

    hour = _t.localtime(cur.ts).tm_hour
    return [
        cur.rain_mm_interval / dt_min,
        (cur.water_level_cm - prev.water_level_cm) / dt_min,
        (cur.soil_moisture_pct - prev.soil_moisture_pct) / dt_min,
        cur.temp_c,
        float(hour),
    ]
