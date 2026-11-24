# RainPool

Predict the risk. Protect the crop. Pay automatically. Recover faster.

A climate safety net for smallholder farmers: sensor data, weather and
(simulated) satellite data feed a risk engine, objective policy rules decide
payouts, and a smart contract pays verified events.

> **Demo only. Real deployment requires licensed insurer partners.**
> The AI predicts and explains; fixed policy rules decide the payout.
> Thresholds are simulated placeholders, not actuarially validated.

The full build spec is in [CLAUDE.md](CLAUDE.md).

## Status

| Phase | What | State |
|---|---|---|
| 1 | Skeleton, backend core, simulator (`normal`) | done |
| 2 | Weather (Open-Meteo + fallback), simulated satellite, risk engine, forecast risk, `forecast_flood` | done |
| 3 | Verification and anti-fraud: cross-checks, plausibility, IsolationForest, sensor trust; `flood`, `drought`, `sensor_fraud`, `offline` | done |
| 4 | Policy engine, event hashing, event detail, payout (simulated transfer), integrity check | done |
| 5 | `RainPool.sol` + Hardhat tests, deploy script, on-chain payouts from the API | done |
| 6 to 9 | Frontend (+ Capacitor app), alerts, firmware, demo | to do |

## Run it (no hardware needed)

Windows (Git Bash) paths shown; on macOS/Linux use `.venv/bin/python`.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e "backend[dev]"
cp .env.example .env   # then set DEVICE_SHARED_SECRET
```

Optional: pay on a local chain instead of simulating. Needs Node.js.

```bash
cd contracts && npm install && npx hardhat test
```

```bash
cd contracts && npx hardhat node
```

In a second terminal, deploy (writes the address and ABI to
`backend/app/contracts.json`):

```bash
cd contracts && npx hardhat run scripts/deploy.ts --network localhost
```

Then put the private key of the node's **Account #1** (the oracle; the node
prints it at start-up, and it is a public Hardhat test key) in `.env` as
`ORACLE_PRIVATE_KEY`. Never use a real key. Without it, payouts are simulated
and labelled so. `GET /chain` shows the mode and pool balance.

Start the API (from `backend/`). Use another port with `--port` if 8000 is
taken, and pass the same URL to the simulator with `--url`.

```bash
cd backend && ../.venv/Scripts/python -m uvicorn app.main:app --port 8000
```

Send signed readings from the simulated node (from the repo root). With no
`--scenario` it follows the backend's demo scenario; switch it with
`curl -X POST localhost:8000/demo/scenario -H "content-type: application/json" -d '{"name":"forecast_flood"}'`.

```bash
.venv/Scripts/python simulator/simulate.py --scenario normal --count 10 --interval 1
```

Look at the data:

```bash
curl http://127.0.0.1:8000/farms/RP001
curl "http://127.0.0.1:8000/farms/RP001/readings?hours=24"
curl http://127.0.0.1:8000/farms/RP001/risk
curl http://127.0.0.1:8000/farms/RP001/forecast-risk
curl http://127.0.0.1:8000/farms/RP001/verification
curl http://127.0.0.1:8000/farms/RP001/events
curl http://127.0.0.1:8000/events/EVT-0001
curl -X POST http://127.0.0.1:8000/events/EVT-0001/payout
curl http://127.0.0.1:8000/events/EVT-0001/verify-integrity
curl http://127.0.0.1:8000/payouts
```

The anomaly model trains in memory on first use (about a second). To save it
to a file instead: `cd backend && ../.venv/Scripts/python -m app.ml.train_anomaly`.

Scenarios: `normal`, `forecast_flood`, `flood`, `drought`, `sensor_fraud`,
`offline`. The simulator sends the farm node plus two neighbour nodes, paced by
the backend's demo speed (default 60: one simulated minute per second).

If you ran an earlier phase, delete `backend/rainpool.db` once: new columns
were added and there are no migrations yet.

Tests (from `backend/`):

```bash
cd backend && ../.venv/Scripts/python -m pytest
```

## Ingest contract

`POST /ingest` takes the JSON in spec section 4.1. `sig` is the hex
HMAC-SHA256 of the body with `sig` removed, keys sorted and no whitespace,
using `DEVICE_SHARED_SECRET`. Responses:

| Code | Meaning |
|---|---|
| 201 | Accepted |
| 400 | Body is not a JSON object |
| 401 | Bad or missing signature (counted against the device) |
| 404 | Unknown device |
| 409 | `seq` reused or older than the last accepted one; the reply includes `last_seq` so a node can resync |
| 422 | Schema error, or timestamp more than 10 minutes from server time |

The signature check runs before the replay and timestamp checks, so an
unsigned caller learns nothing. Floats are signed as Python's `json.dumps`
writes them (for example `12.6`), so the firmware must send values rounded the
same way. A test vector is in `backend/tests/test_security.py`.
