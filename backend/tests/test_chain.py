"""Payout -> contract wiring, with a fake chain client (no node needed)."""
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import Settings
from app.db import make_engine
from app.main import create_app
from app.models import Event, Payout
from app.services import chain as chain_svc

from .conftest import SECRET
from .test_monitor import Farm, no_network


class FakeChain:
    """Behaves like ChainClient: records calls, can refuse or be unreachable."""

    def __init__(self):
        self.calls = []
        self.paid = {}  # chain event id -> hash
        self.refuse = None
        self.down = False
        self.network = "fake"

    def submit(self, policy_id, event_id_hex, tier, event_hash_hex):
        if self.down:
            raise chain_svc.ChainUnavailable("ConnectionError: node down")
        if self.refuse:
            raise chain_svc.ContractRejected(self.refuse)
        if event_id_hex in self.paid:
            raise chain_svc.ContractRejected("already paid")
        self.calls.append((policy_id, event_id_hex, tier, event_hash_hex))
        self.paid[event_id_hex] = event_hash_hex
        return chain_svc.TxResult(tx_hash="0x" + "cd" * 32, block_number=7, amount_wei=50_000_000_000_000_000,
                                  chain_event_id=event_id_hex, network=self.network)

    def onchain_hash(self, event_id_hex):
        if self.down:
            raise chain_svc.ChainUnavailable("down")
        return self.paid.get(event_id_hex)

    def status(self):
        return {"mode": "onchain", "network": "fake"}


@pytest.fixture
def farm():
    settings = Settings(database_url="sqlite://", device_shared_secret=SECRET, demo_mode=True, run_scheduler=False)
    with TestClient(create_app(settings, make_engine(settings.database_url), weather_fetch=no_network)) as c:
        c.app.state.chain = FakeChain()
        f = Farm(c)
        f.switch("normal")
        f.run(20).switch("drought")
        f.run(90)  # verified drought: pays the moderate tier
        f.eid = f.events()[0]["event_id"]
        yield f


def chain(f) -> FakeChain:
    return f.c.app.state.chain


def rows(f):
    with Session(f.c.app.state.engine) as s:
        return s.exec(select(Payout)).all(), s.get(Event, f.eid)


def test_payout_goes_through_the_contract(farm):
    r = farm.c.post(f"/events/{farm.eid}/payout")
    assert r.status_code == 201, r.text
    p = r.json()["payout"]
    assert p["status"] == "paid" and not p["simulated"]
    assert p["tx_hash"] == "0x" + "cd" * 32 and p["block_number"] == 7 and p["network"] == "fake"
    assert p["amount_token"] == "0.05" and p["amount_inr"] == 10_000
    assert "On-chain payout" in r.json()["notice"]

    (policy_id, cid, tier, h), = chain(farm).calls
    payouts, ev = rows(farm)
    assert policy_id == "POL-RP001-2026" and tier == "moderate"
    assert h == ev.event_hash and cid == p["chain_event_id"] == payouts[0].chain_event_id
    assert cid == chain_svc.chain_event_id(ev.event_id, ev.started_at)

    assert farm.c.get("/health").json()["payouts"] == "onchain"
    i = farm.c.get(f"/events/{farm.eid}/verify-integrity").json()
    assert i["status"] == "ok" and i["matches_stored"] and i["matches_onchain"]
    assert i["onchain_hash"] == i["recomputed_hash"] == i["stored_hash"]


def test_second_attempt_is_rejected_before_reaching_the_chain(farm):
    assert farm.c.post(f"/events/{farm.eid}/payout").status_code == 201
    r = farm.c.post(f"/events/{farm.eid}/payout")
    assert r.status_code == 409
    assert len(chain(farm).calls) == 1


def test_contract_refusal_is_reported_and_nothing_is_recorded(farm):
    chain(farm).refuse = "pool underfunded"
    r = farm.c.post(f"/events/{farm.eid}/payout")
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["decision"]["reasons"][0] == "No payout: the contract refused it (pool underfunded)."
    assert d["payout_status"] == "none"  # may succeed after the pool is topped up
    payouts, ev = rows(farm)
    assert payouts == [] and ev.event_hash is None and ev.tier is None
    chain(farm).refuse = None
    assert farm.c.post(f"/events/{farm.eid}/payout").status_code == 201


def test_final_contract_refusal_rejects_the_event(farm):
    chain(farm).refuse = "already paid"
    r = farm.c.post(f"/events/{farm.eid}/payout")
    assert r.status_code == 409 and r.json()["detail"]["payout_status"] == "rejected"


def test_unreachable_chain_is_503_and_pays_nothing(farm):
    chain(farm).down = True
    r = farm.c.post(f"/events/{farm.eid}/payout")
    assert r.status_code == 503 and "nothing was paid" in r.json()["detail"]["message"]
    payouts, ev = rows(farm)
    assert payouts == [] and ev.payout_status == "none"
    chain(farm).down = False
    assert farm.c.post(f"/events/{farm.eid}/payout").status_code == 201


def test_integrity_flags_a_different_onchain_hash(farm):
    farm.c.post(f"/events/{farm.eid}/payout")
    cid = next(iter(chain(farm).paid))
    chain(farm).paid[cid] = "00" * 32
    i = farm.c.get(f"/events/{farm.eid}/verify-integrity").json()
    assert i["matches_stored"] and i["matches_onchain"] is False and i["status"] == "mismatch"


def test_integrity_when_chain_is_down(farm):
    farm.c.post(f"/events/{farm.eid}/payout")
    chain(farm).down = True
    i = farm.c.get(f"/events/{farm.eid}/verify-integrity").json()
    assert i["matches_stored"] and i["matches_onchain"] is None and "could not be read" in i["detail"]


# --- helpers -------------------------------------------------------------------

def test_ids_are_keccak_and_unique_per_event_start():
    assert chain_svc.policy_id_hex("POL-RP001-2026") == chain_svc.keccak_text("POL-RP001-2026")
    t1 = datetime(2026, 11, 24, 10, 0, tzinfo=timezone.utc)
    a = chain_svc.chain_event_id("EVT-0001", t1)
    assert a == chain_svc.chain_event_id("EVT-0001", t1.replace(tzinfo=None))  # SQLite drops tz
    assert a != chain_svc.chain_event_id("EVT-0001", t1.replace(minute=1))  # after a demo reset
    assert len(a) == 66 and a.startswith("0x")


def test_wei_to_eth():
    assert chain_svc.wei_to_eth(125_000_000_000_000_000) == "0.125"
    assert chain_svc.wei_to_eth(10**18) == "1"


def test_no_key_means_simulated_mode_and_key_is_never_printed():
    s = Settings(oracle_private_key="0x" + "11" * 32)
    assert "11111111" not in repr(s)
    assert chain_svc.ChainClient.from_settings(Settings()) is None
