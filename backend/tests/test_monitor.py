"""End-to-end verification through /ingest, driven by the simulator's own node model.

The key rule (spec 1.3 and Phase 3): a 500 mm spike gives `anomaly` and never a payout.
"""
import random
import time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import Device, Payout
from app.scenarios import load_scenarios
from simulator import simulate

from .conftest import SECRET

SPEED = 60.0  # one simulated minute per real second


def no_network(lat, lon):
    raise AssertionError("tests must not call Open-Meteo")


class Farm:
    """A TestClient plus simulated farm node and two neighbours, on a replayable clock."""

    def __init__(self, client, seed=11):
        self.c = client
        rng = random.Random(seed)
        normal = load_scenarios()["normal"]
        self.nodes = [(simulate.initial_state(d, normal, 1, random.Random(rng.random()), 6.0),
                       random.Random(rng.random()), d == "RP001-NODE1")
                      for d in ("RP001-NODE1", "RP001-NB1", "RP001-NB2")]
        self.ts = int(time.time()) - 500  # 500 s of headroom inside the 10 min ingest window
        self.scenario = "normal"
        client.app.state.clock = lambda: self.ts

    def switch(self, name):
        assert self.c.post("/demo/scenario", json={"name": name, "speed": SPEED}).status_code == 200
        self.scenario = name
        for st, _, _ in self.nodes:
            simulate.enter_scenario(st, load_scenarios()[name])

    def run(self, samples):
        sc = load_scenarios()[self.scenario]
        for _ in range(samples):
            self.ts += 1
            # neighbours first so the farm node's cycle sees fresh neighbour data
            for st, rng, farm_node in sorted(self.nodes, key=lambda n: n[2]):
                r = simulate.step(st, sc, 60, rng, self.ts, farm_node=farm_node)
                if r is not None:
                    resp = self.c.post("/ingest", json=simulate.sign_payload(r, SECRET))
                    assert resp.status_code == 201, resp.text
        return self

    def idle(self, sim_minutes):
        self.ts += int(sim_minutes * 60 / SPEED)

    def events(self):
        return self.c.get("/farms/RP001/events").json()["events"]

    def status(self):
        return self.c.get("/farms/RP001/verification").json()

    def trust(self):
        with Session(self.c.app.state.engine) as s:
            return s.get(Device, "RP001-NODE1").trust


@pytest.fixture
def farm():
    settings = Settings(database_url="sqlite://", device_shared_secret=SECRET, demo_mode=True, run_scheduler=False)
    with TestClient(create_app(settings, make_engine(settings.database_url), weather_fetch=no_network)) as c:
        f = Farm(c)
        f.switch("normal")
        yield f


def payouts(f):
    with Session(f.c.app.state.engine) as s:
        return s.exec(select(Payout)).all()


def test_normal_running_creates_no_events_and_builds_trust(farm):
    farm.run(40)
    st = farm.status()
    assert st["online"] and farm.events() == []
    assert all(c["status"] != "fail" for c in st["checks"])
    assert farm.trust() > 0.8


def test_500mm_spike_is_anomaly_and_never_pays(farm):
    farm.run(30)
    trust_before = farm.trust()
    farm.switch("sensor_fraud")
    farm.run(5)  # the spike is the 3rd sample
    evs = farm.events()
    assert len(evs) == 1
    ev = evs[0]
    assert ev["type"] == "flood"
    assert ev["verification_status"] == "anomaly" and ev["status_text"] == "Sensor Anomaly"
    assert ev["payout_status"] == "none" and payouts(farm) == []
    failed = {c["name"] for c in ev["checks"] if c["status"] == "fail"}
    assert {"cross_source", "rain_rate", "anomaly_model"} <= failed
    assert any(r.startswith("Sensor Anomaly") for r in ev["reasons"])
    assert farm.trust() < trust_before

    # The fake 500 mm stays in the 24 h window: still anomaly, still no payout, trust keeps falling.
    farm.run(20)
    ev = farm.events()[0]
    assert ev["verification_status"] == "anomaly" and ev["payout_status"] == "none"
    assert payouts(farm) == []
    assert farm.trust() < 0.2

    # Back to normal: the window restarts and the anomaly event closes, unpaid.
    farm.switch("normal")
    farm.run(2)
    ev = farm.events()[0]
    assert ev["ended_at"] is not None and ev["verification_status"] == "anomaly"


def test_one_bad_reading_is_charged_once(farm):
    farm.run(20)
    farm.switch("sensor_fraud")
    farm.run(3)            # spike on the 3rd sample
    farm.switch("normal")  # 24 h window restarts, but the spike is still in the 10 min rain window
    farm.run(1)
    t = farm.trust()
    farm.run(5)            # clean readings while rain_rate still fails on the old spike
    st = farm.status()
    assert next(c for c in st["checks"] if c["name"] == "rain_rate")["status"] == "fail"
    assert farm.trust() == t  # not charged again (and not rewarded while a check still fails)
    farm.run(10)           # spike leaves the window
    assert farm.trust() > t


def test_real_flood_is_verified(farm):
    farm.run(30)
    farm.switch("flood")
    farm.run(150)
    evs = farm.events()
    assert [e["type"] for e in evs] == ["flood"]
    ev = evs[0]
    assert ev["verification_status"] == "verified", ev["reasons"]
    assert ev["confidence"] >= 0.75
    assert set(ev["evidence"]) == {"iot", "water_level", "soil", "weather", "satellite"}
    assert all(c["status"] != "fail" for c in ev["checks"])
    assert ev["payout_status"] == "none"  # payouts come from the policy engine (Phase 4)


def test_drought_is_verified(farm):
    farm.run(20)
    farm.switch("drought")
    farm.run(90)
    evs = farm.events()
    assert [e["type"] for e in evs] == ["drought"]
    assert evs[0]["verification_status"] == "verified", evs[0]["reasons"]


def test_offline_node_is_noticed_and_costs_trust_once(farm):
    farm.run(20)
    t = farm.trust()
    farm.idle(11)  # 11 simulated minutes with no readings
    st = farm.status()
    assert not st["online"]
    assert next(c for c in st["checks"] if c["name"] == "sensor_online")["status"] == "n/a"
    assert farm.trust() == pytest.approx(t - 0.05)
    farm.status()
    assert farm.trust() == pytest.approx(t - 0.05)  # once per dropout


def test_offline_during_heavy_weather_needs_manual_review(farm):
    farm.run(20)
    farm.switch("flood")  # weather now reports 150 mm ...
    farm.idle(15)         # ... but the farm node has gone quiet
    farm.status()
    ev = farm.events()[0]
    assert ev["verification_status"] == "insufficient_data"
    assert ev["manual_review"] and ev["confidence_reduced"]
    assert ev["evidence"]["iot"] is None and ev["evidence"]["weather"] == 1.0
    assert ev["confidence"] < 0.75


def test_offline_scenario_from_simulator(farm):
    farm.run(20)
    farm.switch("offline")
    farm.run(12)  # node silent; neighbours keep reporting
    st = farm.status()
    assert not st["online"]
    assert farm.events() == []


def test_bad_signature_costs_trust(farm):
    farm.run(5)
    t = farm.trust()
    st, rng, _ = farm.nodes[0]
    r = simulate.step(st, load_scenarios()["normal"], 60, rng, farm.ts)
    assert farm.c.post("/ingest", json=simulate.sign_payload(r, "wrong-secret")).status_code == 401
    assert farm.trust() == pytest.approx(t - 0.05)


def test_events_endpoint_404(farm):
    assert farm.c.get("/farms/NOPE/events").status_code == 404
    assert farm.c.get("/farms/NOPE/verification").status_code == 404
