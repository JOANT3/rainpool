"""Demo reset and the policies endpoints."""
import copy

from app.seed import DEFAULT_POLICY

from .test_monitor import Farm  # noqa: F401  (fixture helpers)
from .test_payout_api import farm  # noqa: F401  (pytest fixture)


def test_reset_clears_demo_data_and_keeps_seq(farm):
    farm.run(20).switch("sensor_fraud")
    farm.run(5)
    assert farm.events() and farm.trust() < 0.8
    r = farm.c.post("/demo/reset")
    assert r.status_code == 200 and r.json()["name"] == "normal"
    assert farm.events() == []
    assert farm.c.get("/farms/RP001/readings").json()["count"] == 0
    assert farm.trust() == 0.8
    # sequence numbers survive, so an old signed reading cannot be replayed
    assert farm.c.get("/farms/RP001").json()["devices"][2]["last_seq"] > 0
    farm.switch("normal")
    farm.run(3)  # the simulator carries on with higher seq numbers
    assert farm.c.get("/farms/RP001/readings").json()["count"] == 3


def test_get_policy(farm):
    p = farm.c.get("/policies/RP001").json()
    assert p == DEFAULT_POLICY
    assert farm.c.get("/policies/NOPE").status_code == 404


def test_put_policy_validates_and_keeps_ids(farm):
    body = copy.deepcopy(DEFAULT_POLICY)
    body["coverage_inr"] = 60000
    body["policy_id"] = "HACKED"
    r = farm.c.put("/policies/RP001", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["coverage_inr"] == 60000 and r.json()["policy_id"] == "POL-RP001-2026"

    bad = copy.deepcopy(DEFAULT_POLICY)
    bad["tiers"] = {"moderate": 0.5, "severe": 0.2, "extreme": 0.8}
    assert farm.c.put("/policies/RP001", json=bad).status_code == 422
    bad = copy.deepcopy(DEFAULT_POLICY)
    bad["active_to"] = "2026-01-01"
    assert farm.c.put("/policies/RP001", json=bad).status_code == 422

    farm.c.post("/demo/reset")
    assert farm.c.get("/policies/RP001").json()["coverage_inr"] == 50000
