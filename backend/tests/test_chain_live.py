"""Against a real local chain. Skipped unless RAINPOOL_CHAIN_TEST=1.

    cd contracts && npx hardhat node                       # terminal 1
    npx hardhat run scripts/deploy.ts --network localhost  # once
    ORACLE_PRIVATE_KEY=<account #1 key> RAINPOOL_CHAIN_TEST=1 python -m pytest tests/test_chain_live.py
"""
import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("RAINPOOL_CHAIN_TEST") != "1",
                                reason="set RAINPOOL_CHAIN_TEST=1 with a local Hardhat node running")


@pytest.fixture
def farm():
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.db import make_engine
    from app.main import create_app

    from .conftest import SECRET
    from .test_monitor import Farm, no_network

    settings = Settings(database_url="sqlite://", device_shared_secret=SECRET, demo_mode=True, run_scheduler=False,
                        oracle_private_key=os.environ["ORACLE_PRIVATE_KEY"],
                        rpc_url=os.environ.get("RPC_URL", "http://127.0.0.1:8545"))
    with TestClient(create_app(settings, make_engine(settings.database_url), weather_fetch=no_network)) as c:
        assert c.app.state.chain is not None, "contracts.json missing: run the deploy script"
        f = Farm(c)
        f.switch("normal")
        yield f


def test_real_onchain_payout_once(farm):
    from app.services import chain as chain_svc

    st = farm.c.get("/chain").json()
    assert st["oracle_matches"], st
    dep = chain_svc.load_deployment()
    assert dep["policy"]["policyIdHex"] == chain_svc.policy_id_hex("POL-RP001-2026")  # TS and Python agree
    pool_before = float(st["pool_balance_eth"])

    farm.run(20).switch("drought")
    farm.run(90)
    eid = farm.events()[0]["event_id"]
    r = farm.c.post(f"/events/{eid}/payout")
    assert r.status_code == 201, r.text
    p = r.json()["payout"]
    assert p["status"] == "paid" and p["amount_token"] == "0.05" and p["block_number"] > 0
    assert float(farm.c.get("/chain").json()["pool_balance_eth"]) == pytest.approx(pool_before - 0.05)

    i = farm.c.get(f"/events/{eid}/verify-integrity").json()
    assert i["status"] == "ok" and i["matches_onchain"], i

    # The API refuses a second attempt, and so does the contract itself.
    assert farm.c.post(f"/events/{eid}/payout").status_code == 409
    chain = farm.c.app.state.chain
    with pytest.raises(chain_svc.ContractRejected, match="already paid"):
        chain.submit("POL-RP001-2026", p["chain_event_id"], "moderate", i["stored_hash"])
