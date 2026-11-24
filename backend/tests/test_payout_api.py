"""Payout flow through the API (Phase 4: simulated transfer)."""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import Event, Payout, Reading

from .conftest import SECRET
from .test_monitor import Farm, no_network


@pytest.fixture
def farm():
    settings = Settings(database_url="sqlite://", device_shared_secret=SECRET, demo_mode=True, run_scheduler=False)
    with TestClient(create_app(settings, make_engine(settings.database_url), weather_fetch=no_network)) as c:
        f = Farm(c)
        f.switch("normal")
        yield f


def payout_rows(f):
    with Session(f.c.app.state.engine) as s:
        return s.exec(select(Payout)).all()


def test_verified_flood_pays_once_and_hash_checks_out(farm):
    farm.run(20).switch("flood")
    farm.run(150)  # verified, but water has not been over 30 cm for 3 h yet
    eid = farm.events()[0]["event_id"]

    r = farm.c.post(f"/events/{eid}/payout")
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["payout_status"] == "none"  # not final: it can still qualify
    assert {c["rule"] for c in d["decision"]["checks"] if not c["passed"]} == {"trigger_held"}
    assert any("needs 3 h" in x for x in d["decision"]["reasons"])

    farm.run(160)  # now past 3 simulated hours with margin
    detail = farm.c.get(f"/events/{eid}").json()
    assert detail["policy_check"]["eligible"] and detail["payout"] is None

    r = farm.c.post(f"/events/{eid}/payout")
    assert r.status_code == 201, r.text
    body = r.json()
    p = body["payout"]
    assert (p["tier"], p["amount_inr"], p["amount_token"]) == ("severe", 25_000, "0.125000")
    assert p["simulated"] and p["tx_hash"].startswith("0x") and len(p["tx_hash"]) == 66
    assert body["event"]["payout_status"] == "paid" and len(body["event"]["event_hash"]) == 64
    assert "Demo only" in body["notice"]
    assert body["decision"]["reasons"][0].startswith("Pays INR 25,000")

    # second attempt is rejected (idempotency)
    r2 = farm.c.post(f"/events/{eid}/payout")
    assert r2.status_code == 409
    assert any("already been paid" in x for x in r2.json()["detail"]["decision"]["reasons"])
    assert len(payout_rows(farm)) == 1

    hist = farm.c.get("/payouts?farm_id=RP001").json()
    assert hist["total_inr"] == 25_000 and hist["payouts"][0]["event_id"] == eid

    # integrity: matches now; more readings after payout do not change the frozen window
    ok = farm.c.get(f"/events/{eid}/verify-integrity").json()
    assert ok["status"] == "ok" and ok["matches_stored"] and ok["recomputed_hash"] == ok["stored_hash"]
    assert ok["onchain_hash"] is None and "simulated" in ok["detail"]
    farm.run(5)
    assert farm.c.get(f"/events/{eid}/verify-integrity").json()["status"] == "ok"

    # tamper with one reading inside the hashed window -> mismatch
    with Session(farm.c.app.state.engine) as s:
        window = s.get(Event, eid).hash_inputs
        assert window["first_seq"] < window["last_seq"]
        mid = (window["first_seq"] + window["last_seq"]) // 2
        r = s.exec(select(Reading).where(Reading.device_id == "RP001-NODE1", Reading.seq == mid)).one()
        r.water_level_cm += 10
        s.add(r)
        s.commit()
    bad = farm.c.get(f"/events/{eid}/verify-integrity").json()
    assert bad["status"] == "mismatch" and not bad["matches_stored"]


def test_anomaly_event_payout_is_rejected_for_good(farm):
    farm.run(20).switch("sensor_fraud")
    farm.run(5)
    eid = farm.events()[0]["event_id"]
    r = farm.c.post(f"/events/{eid}/payout")
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["payout_status"] == "rejected"
    assert any("anomalous events never pay" in x for x in d["decision"]["reasons"])
    assert farm.events()[0]["payout_status"] == "rejected"
    assert payout_rows(farm) == []
    assert farm.c.get(f"/events/{eid}/verify-integrity").json()["status"] == "not_hashed"


def test_fake_spike_during_a_verified_unpaid_flood_blocks_the_payout(farm):
    # Without this, a fake 504 mm would lift the tier to extreme (rain >= 220 mm).
    farm.run(20).switch("flood")
    farm.run(130)
    ev = farm.events()[0]
    assert ev["verification_status"] == "verified" and ev["payout_status"] == "none"
    farm.switch("sensor_fraud")  # water is still above 30 cm, so the flood event stays open
    farm.run(5)
    ev = farm.events()[0]
    assert ev["verification_status"] == "anomaly"
    assert ev["reasons"][0].startswith("Sensor Anomaly after verification")
    r = farm.c.post(f"/events/{ev['event_id']}/payout")
    assert r.status_code == 409 and r.json()["detail"]["payout_status"] == "rejected"
    assert payout_rows(farm) == []


def test_drought_pays_lowest_tier(farm):
    farm.run(20).switch("drought")
    farm.run(90)
    eid = farm.events()[0]["event_id"]
    r = farm.c.post(f"/events/{eid}/payout")
    assert r.status_code == 201, r.text
    assert r.json()["payout"]["tier"] == "moderate" and r.json()["payout"]["amount_inr"] == 10_000


def test_unknown_event_404(farm):
    assert farm.c.get("/events/EVT-9999").status_code == 404
    assert farm.c.post("/events/EVT-9999/payout").status_code == 404
    assert farm.c.get("/events/EVT-9999/verify-integrity").status_code == 404


def test_payouts_empty(farm):
    assert farm.c.get("/payouts").json() == {"farm_id": None, "payouts": [], "total_inr": 0}
