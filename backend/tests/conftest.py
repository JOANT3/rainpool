from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.security import sign

SECRET = "test-secret"


@pytest.fixture
def settings() -> Settings:
    return Settings(database_url="sqlite://", device_shared_secret=SECRET, run_scheduler=False)


@pytest.fixture
def client(settings):
    app = create_app(settings=settings, engine=make_engine(settings.database_url))
    with TestClient(app) as c:
        yield c


def make_reading(seq: int = 1, ts: int | None = None, secret: str = SECRET, **overrides) -> dict:
    body = {
        "device_id": "RP001-NODE1",
        "ts": int(time.time()) if ts is None else ts,
        "seq": seq,
        "rain_mm_interval": 0.4,
        "rain_mm_24h": 12.6,
        "soil_moisture_pct": 61.2,
        "water_level_cm": 8.5,
        "temp_c": 29.4,
        "humidity_pct": 78.0,
        "battery_v": 3.92,
    }
    body.update(overrides)
    body["sig"] = sign(body, secret)
    return body
