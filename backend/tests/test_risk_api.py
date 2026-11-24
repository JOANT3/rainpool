import time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import RiskScore, SatelliteSnapshot

from .conftest import SECRET, make_reading


def no_network(lat, lon):
    raise AssertionError("tests must not call Open-Meteo")


@pytest.fixture
def demo_client():
    settings = Settings(database_url="sqlite://", device_shared_secret=SECRET, demo_mode=True, run_scheduler=False)
    with TestClient(create_app(settings, make_engine(settings.database_url), weather_fetch=no_network)) as c:
        yield c


def post(c, seq, **kw):
    r = c.post("/ingest", json=make_reading(seq=seq, **kw))
    assert r.status_code == 201, r.text


def normal_reading(c, seq=1, **kw):
    vals = dict(rain_mm_interval=0.0, rain_mm_24h=4.0, soil_moisture_pct=57.5, water_level_cm=8.0, temp_c=29.5)
    vals.update(kw)
    post(c, seq, **vals)


def test_risk_needs_a_reading(demo_client):
    r = demo_client.get("/farms/RP001/risk")
    assert r.status_code == 409 and "simulator" in r.text
    assert demo_client.get("/farms/RP001/forecast-risk").status_code == 409


def test_unknown_farm_404(demo_client):
    assert demo_client.get("/farms/NOPE/risk").status_code == 404
    assert demo_client.get("/farms/NOPE/forecast-risk").status_code == 404


def test_normal_risk_is_green_with_evidence_and_labels(demo_client):
    normal_reading(demo_client)
    r = demo_client.get("/farms/RP001/risk").json()
    assert r["level"] == "green" and r["flood"] < 40 and r["drought"] < 40
    assert set(r["evidence"]["flood"]) == {"iot", "water_level", "soil", "weather", "satellite"}
    assert r["satellite"]["label"] == "simulated" and r["satellite"]["simulated"] is True
    assert r["weather"]["source"] == "demo scenario"
    assert "not actuarially validated" in r["notice"] and "never decide a payout" in r["notice"]
    assert r["reasons"]


def test_forecast_flood_goes_about_23_to_82(demo_client):
    assert demo_client.post("/demo/scenario", json={"name": "forecast_flood"}).status_code == 200
    normal_reading(demo_client)
    f = demo_client.get("/farms/RP001/forecast-risk").json()
    overall = [d["overall"] for d in f["days"]]
    assert len(overall) == 7
    assert 18 <= overall[0] <= 28 and 78 <= overall[3] <= 86
    assert f["peak"]["day"] == 4 and f["peak"]["level"] == "red"
    assert f["days"][0]["date"]
    # today's risk from the (normal) sensors stays green
    assert demo_client.get("/farms/RP001/risk").json()["level"] == "green"


def test_heavy_sensor_rain_raises_flood_risk(demo_client):
    normal_reading(demo_client, seq=1)
    low = demo_client.get("/farms/RP001/risk").json()["flood"]
    post(demo_client, 2, rain_mm_24h=160.0, water_level_cm=34.0, soil_moisture_pct=95.0)
    high = demo_client.get("/farms/RP001/risk").json()
    assert high["flood"] > low and high["level"] == "red" and high["primary"] == "flood"
    assert high["satellite"]["flooded_fraction"] > 0.7
    assert high["inputs"]["days_since_rain"] == 0  # wet sensor overrides weather history


def test_one_stored_score_per_reading(demo_client):
    normal_reading(demo_client, seq=1)
    for _ in range(3):
        demo_client.get("/farms/RP001/risk")
    normal_reading(demo_client, seq=2)
    demo_client.get("/farms/RP001/risk")
    with Session(demo_client.app.state.engine) as s:
        assert len(s.exec(select(RiskScore)).all()) == 2
        assert all(x.simulated for x in s.exec(select(SatelliteSnapshot)).all())


def test_demo_scenario_endpoints(demo_client):
    g = demo_client.get("/demo/scenario").json()
    assert g["name"] == "normal" and {"normal", "forecast_flood"} <= set(g["available"])
    assert demo_client.post("/demo/scenario", json={"name": "nope"}).status_code == 422
    assert demo_client.post("/demo/scenario", json={"name": "normal", "speed": 0}).status_code == 422
    assert demo_client.post("/demo/scenario", json={"name": "forecast_flood", "speed": 60}).json()["speed"] == 60


def test_demo_endpoints_off_outside_demo_mode():
    settings = Settings(database_url="sqlite://", device_shared_secret=SECRET, demo_mode=False, run_scheduler=False)
    with TestClient(create_app(settings, make_engine(settings.database_url), weather_fetch=no_network)) as c:
        assert c.get("/demo/scenario").status_code == 403
        assert c.post("/demo/scenario", json={"name": "normal"}).status_code == 403
        # and live weather is used, falling back when the network fails
        c.post("/ingest", json=make_reading(seq=1, ts=int(time.time())))
        assert c.get("/farms/RP001/risk").json()["weather"]["source"] == "fallback"
