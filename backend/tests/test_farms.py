import time

from .conftest import make_reading


def test_seeded_farm_profile(client):
    r = client.get("/farms/RP001")
    assert r.status_code == 200
    farm = r.json()
    assert (farm["crop"], farm["stage"], farm["acres"], farm["region"]) == ("rice", "flowering", 2.0, "Tamil Nadu")
    assert farm["policy_id"] == "POL-RP001-2026"
    assert farm["coverage_inr"] == 50000
    assert [d["id"] for d in farm["devices"]] == ["RP001-NB1", "RP001-NB2", "RP001-NODE1"]
    assert [d["is_neighbour"] for d in farm["devices"]] == [True, True, False]
    assert farm["latest_reading"] is None


def test_latest_reading_is_the_newest(client):
    now = int(time.time())
    client.post("/ingest", json=make_reading(seq=1, ts=now - 120, soil_moisture_pct=50.0))
    client.post("/ingest", json=make_reading(seq=2, ts=now, soil_moisture_pct=55.5))
    latest = client.get("/farms/RP001").json()["latest_reading"]
    assert latest["seq"] == 2 and latest["soil_moisture_pct"] == 55.5
    assert "sig" not in latest


def test_readings_in_time_order(client):
    now = int(time.time())
    for seq in range(1, 4):
        client.post("/ingest", json=make_reading(seq=seq, ts=now - 300 + seq))
    body = client.get("/farms/RP001/readings?hours=24").json()
    assert body["count"] == 3
    assert [r["seq"] for r in body["readings"]] == [1, 2, 3]


def test_readings_hours_bounds(client):
    assert client.get("/farms/RP001/readings?hours=0").status_code == 422
    assert client.get("/farms/RP001/readings?hours=721").status_code == 422


def test_policy_seeded_from_section_4_2(client):
    from sqlmodel import Session

    from app.models import Policy

    with Session(client.app.state.engine) as s:
        p = s.get(Policy, "POL-RP001-2026")
    assert p.data["flood"] == {"rain_24h_mm": 100, "water_level_cm": 30, "duration_hours": 3}
    assert p.data["tiers"]["severe"] == 0.50
    assert p.data["min_confidence"] == 0.75


def test_unknown_farm_is_404(client):
    assert client.get("/farms/NOPE").status_code == 404
    assert client.get("/farms/NOPE/readings").status_code == 404


def test_seed_is_idempotent(settings):
    from fastapi.testclient import TestClient

    from app.db import make_engine
    from app.main import create_app

    engine = make_engine(settings.database_url)
    for _ in range(2):
        with TestClient(create_app(settings=settings, engine=engine)) as c:
            assert c.get("/farms/RP001").status_code == 200
