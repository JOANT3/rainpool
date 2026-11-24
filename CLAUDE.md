# RainPool: Claude Code Build Spec

Put this file in the repo root as `CLAUDE.md`. Then paste the phase prompts from section 14, one at a time, in order. Finish and test each phase before the next.

## 1. Project summary

RainPool is a climate financial safety net for smallholder farmers. An ESP32 sensor node, weather data and (simulated) satellite data feed an AI risk engine. A rule-based policy engine decides whether a flood or drought trigger fired. A smart contract on an EVM testnet then pays the farmer automatically. A recovery assistant helps afterwards.

Tagline: "Predict the risk. Protect the crop. Pay automatically. Recover faster."

### Hard rules (never break these)
1. **AI predicts and explains. Objective policy rules decide payouts.** No payout may depend on an LLM or ML output alone.
2. **No personal data on-chain.** Only policy ID, tier, amount and the SHA-256 event hash.
3. **A payout needs a Verified event.** Anomalous or low-confidence events never pay.
4. **Everything must run without hardware.** Build a sensor simulator first. The ESP32 is a drop-in replacement.
5. **Satellite data is simulated.** Label it "simulated" in the UI.
6. Do not claim blockchain makes a payout legally valid. The UI footer says: "Demo only. Real deployment requires licensed insurer partners."

## 2. Tech stack

| Layer | Choice |
|---|---|
| Firmware | ESP32 (Arduino framework, PlatformIO), ArduinoJson, mbedtls HMAC |
| Backend | Python 3.11, FastAPI, SQLModel + SQLite (Postgres optional), APScheduler |
| ML | scikit-learn (IsolationForest), numpy, pandas |
| Weather | Open-Meteo API (no key) with a cached fallback JSON |
| Contracts | Solidity 0.8.x, Hardhat, ethers v6, Sepolia (or local Hardhat node) |
| Frontend | React + Vite + TypeScript, Tailwind, Recharts |
| Alerts | Twilio SMS/WhatsApp (optional, behind a flag) |
| Assistant | Anthropic API (`claude-sonnet-5-5`) behind `/recovery` |

## 3. Repo layout

```
rainpool/
  CLAUDE.md
  README.md
  .env.example
  docker-compose.yml            # optional
  firmware/
    platformio.ini
    src/main.cpp
    src/config.h
  simulator/
    simulate.py                 # fake sensor node, scenario driven
    scenarios.yaml
  backend/
    pyproject.toml
    app/
      main.py
      config.py
      db.py
      models.py                 # SQLModel tables
      schemas.py                # pydantic
      security.py               # HMAC verify
      routers/
        ingest.py
        farms.py
        risk.py
        events.py
        policies.py
        payouts.py
        recovery.py
        demo.py
      services/
        weather.py
        satellite_sim.py
        risk_engine.py
        verification.py
        policy_engine.py
        chain.py                # web3 / ethers bridge
        notify.py
        hashing.py
        recovery_ai.py
      ml/
        anomaly.py
        train_anomaly.py
    tests/
  contracts/
    hardhat.config.ts
    contracts/RainPool.sol
    scripts/deploy.ts
    test/RainPool.test.ts
  frontend/
    src/
      pages/ Dashboard.tsx Alerts.tsx Policy.tsx Payouts.tsx Recovery.tsx Pool.tsx Demo.tsx
      components/ RiskGauge.tsx EvidenceBars.tsx SensorChart.tsx ForecastChart.tsx TrustBadge.tsx PayoutTimeline.tsx
      lib/api.ts
  docs/
    architecture.md  demo-script.md  impact.md  roadmap.md
```

## 4. Data contracts

### 4.1 Sensor reading (node -> `POST /ingest`)
```json
{
  "device_id": "RP001-NODE1",
  "ts": 1767000000,
  "seq": 1042,
  "rain_mm_interval": 0.4,
  "rain_mm_24h": 12.6,
  "soil_moisture_pct": 61.2,
  "water_level_cm": 8.5,
  "temp_c": 29.4,
  "humidity_pct": 78.0,
  "battery_v": 3.92,
  "sig": "<hex HMAC-SHA256 of the canonical body>"
}
```
Canonical body: JSON with keys sorted, no whitespace, `sig` removed. The server rejects bad signatures with 401, reused or old `seq` with 409, and a timestamp more than 10 minutes off with 422.

### 4.2 Policy (stored JSON)
```json
{
  "policy_id": "POL-RP001-2026",
  "farm_id": "RP001",
  "coverage_inr": 50000,
  "flood": { "rain_24h_mm": 100, "water_level_cm": 30, "duration_hours": 3 },
  "drought": { "dry_days": 14, "soil_moisture_pct_below": 20 },
  "tiers": { "moderate": 0.20, "severe": 0.50, "extreme": 0.80 },
  "tier_rules": {
    "flood": {
      "moderate": { "rain_24h_mm": 100 },
      "severe":   { "rain_24h_mm": 150 },
      "extreme":  { "rain_24h_mm": 220 }
    }
  },
  "min_confidence": 0.75,
  "active_from": "2026-06-01",
  "active_to": "2026-11-30"
}
```
Example: severe flood pays 50% of 50,000 = INR 25,000. Thresholds are simulated placeholders, not actuarially validated. Say so in the UI.

### 4.3 Event record
```json
{
  "event_id": "EVT-0001",
  "farm_id": "RP001",
  "type": "flood",
  "started_at": "...",
  "tier": "severe",
  "risk_score": 91,
  "evidence": { "iot": 0.94, "water_level": 0.89, "soil": 0.86, "weather": 0.92, "satellite": 0.88 },
  "confidence": 0.90,
  "verification_status": "verified | anomaly | insufficient_data",
  "payout_status": "none | pending | paid | rejected",
  "event_hash": "sha256 hex",
  "tx_hash": null
}
```

## 5. Backend

### 5.1 Tables
`Farm`, `Device`, `Reading`, `WeatherSnapshot`, `SatelliteSnapshot`, `RiskScore`, `Policy`, `Event`, `Payout`, `Alert`, `PoolStats`.

### 5.2 Endpoints
| Method | Path | Purpose |
|---|---|---|
| POST | `/ingest` | Receive a signed reading (section 4.1) |
| GET | `/farms/{id}` | Farm profile plus latest reading |
| GET | `/farms/{id}/readings?hours=24` | Sensor history |
| GET | `/farms/{id}/risk` | Current flood, drought and crop-stress scores plus evidence |
| GET | `/farms/{id}/forecast-risk` | 7-day forward risk per day |
| GET | `/farms/{id}/events` | Events list |
| GET | `/events/{id}` | Event detail with evidence and hash |
| GET/PUT | `/policies/{farm_id}` | Read or update the policy |
| POST | `/events/{id}/payout` | Run the policy check and call the contract |
| GET | `/payouts?farm_id=` | Payout history |
| GET | `/pool` | Community pool stats |
| POST | `/recovery` | Recovery assistant chat |
| POST | `/demo/scenario` | Set demo scenario (section 11) |
| POST | `/demo/reset` | Reset demo state |

### 5.3 Background jobs (APScheduler)
- Every 15 min: refresh weather and the simulated satellite snapshot.
- Every 1 min (every 5 s in demo mode): recompute risk, run verification, create or update events, and send alerts on threshold crossings.

## 6. Risk engine (`services/risk_engine.py`)

All sub-scores are normalised to 0..1, then the final score is multiplied by 100.

**Normalisation helper:** `norm(x, lo, hi) = clip((x - lo) / (hi - lo), 0, 1)`

**Flood risk**
```
rain      = norm(rain_24h_mm, 20, 200)
level     = norm(water_level_cm, 5, 40)
soil_sat  = norm(soil_moisture_pct, 50, 100)
fcst_rain = norm(forecast_rain_72h_mm, 20, 250)
flood_raw = 0.35*rain + 0.30*level + 0.20*soil_sat + 0.15*fcst_rain
flood     = clip(flood_raw * crop_flood_factor(crop, stage), 0, 1)
```

**Drought risk**
```
dry   = norm(days_since_rain>2mm, 3, 21)
soil  = 1 - norm(soil_moisture_pct, 10, 45)
heat  = norm(temp_c, 30, 42)
fcst  = 1 - norm(forecast_rain_7d_mm, 0, 60)
drought_raw = 0.35*dry + 0.30*soil + 0.15*heat + 0.20*fcst
drought     = clip(drought_raw * crop_drought_factor(crop, stage), 0, 1)
```

**Crop stress** is the maximum of the flood and drought scores, blended 0.8/0.2 with a simulated NDVI drop (`1 - ndvi/ndvi_baseline`).

**Crop factors** (`crop_factors.yaml`, easy to edit):
```yaml
rice:
  flooding_sensitivity: {seedling: 0.9, tillering: 1.0, flowering: 1.2, grain_fill: 1.1}
  drought_sensitivity:  {seedling: 1.0, tillering: 1.0, flowering: 1.2, grain_fill: 1.1}
groundnut:
  flooding_sensitivity: {sowing: 1.1, pegging: 1.2, pod_fill: 1.0}
  drought_sensitivity:  {sowing: 0.9, pegging: 1.1, pod_fill: 1.2}
cotton:
  flooding_sensitivity: {vegetative: 0.9, flowering: 1.1, boll: 1.0}
  drought_sensitivity:  {vegetative: 1.0, flowering: 1.2, boll: 1.1}
```
The factors are heuristic placeholders. Add this to docs.

**Forecast risk:** run the same formulas per forecast day, using forecast rain and temperature. Soil moisture and water level are projected simply (`soil += rain_mm * 0.3`, with daily decay). Return 7 values, which drive the "23% -> 82%" chart.

**Evidence breakdown:** each source gets an agreement score 0..1 for how strongly it supports the event type. Show this as the "AI Confidence Layer" bars.

## 7. Verification and anti-fraud (`services/verification.py`)

A candidate event is created when a trigger condition holds for the duration. Then:

1. **Cross-source consistency**
   - Sensor 24h rain vs. weather API observed rain vs. nearby sensor rain (use 2 to 3 simulated neighbour sensors).
   - Pass if the sensor value is within max(25%, 15 mm) of the median of the others.
2. **Physical plausibility**
   - Rain intervals above 50 mm in 10 min, a water level jump of more than 20 cm in 5 min, or a soil moisture drop at the same time as heavy rain are marked suspicious.
3. **Anomaly model** (`ml/anomaly.py`)
   - IsolationForest trained on synthetic normal data (features: rain delta, level delta, soil delta, temp, hour of day).
   - Returns an `anomaly_score`. Above the threshold -> sensor anomaly.
4. **Sensor trust score** (0..1, per device)
   - Starts at 0.8. It rises with consistent agreement and falls with disagreements, dropouts and a bad signature count.
   - Event confidence = weighted mean of the evidence scores x sensor trust.
5. **Decision**
   - `verified` if the cross-checks pass, the anomaly check is clean and confidence >= policy `min_confidence`.
   - `anomaly` if the sensor disagrees with the other sources. The UI shows "Sensor Anomaly" and no payout is created.
   - `insufficient_data` if the sensor has been offline. Fall back to weather and satellite only, mark confidence as "reduced" and require manual review.

## 8. Policy engine (`services/policy_engine.py`)

Pure functions with no ML and no network calls, and every function unit tested.

```python
def evaluate(policy, readings_window, event) -> Decision:
    # 1. policy active on the event date?
    # 2. all trigger conditions held for >= duration_hours?
    # 3. event.verification_status == "verified" and confidence >= min_confidence?
    # 4. tier from tier_rules (highest tier whose conditions hold)
    # 5. amount = coverage * tiers[tier]
    # 6. idempotency: only one payout per event_id, and a max payouts-per-season cap
    return Decision(eligible, tier, amount_inr, reasons=[...])
```
Always return the `reasons` list, because the UI shows why a payout did or did not happen.

## 9. Event hashing (`services/hashing.py`)
Canonical JSON of {event_id, farm_id, type, window, sensor readings summary, weather summary, risk, evidence, verification_status, tier}, then SHA-256. The hash goes into the contract call. Add `GET /events/{id}/verify-integrity`, which recomputes the hash and compares it with the stored one and the on-chain one.

## 10. Smart contract (`contracts/RainPool.sol`)

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "@openzeppelin/contracts/access/Ownable.sol";
import "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

contract RainPool is Ownable, ReentrancyGuard {
    enum Tier { None, Moderate, Severe, Extreme }

    struct Policy {
        address farmer;
        uint256 coverage;          // wei (demo currency)
        uint16[3] tierBps;         // payout % of coverage in basis points
        uint64 activeFrom;
        uint64 activeTo;
        uint256 paidOut;
        bool active;
    }

    address public oracle;
    uint256 public poolBalance;
    mapping(bytes32 => Policy) public policies;       // policyId => Policy
    mapping(bytes32 => bool) public eventPaid;        // eventId => paid
    mapping(bytes32 => bytes32) public eventHash;     // eventId => sha256

    event PolicyRegistered(bytes32 indexed policyId, address indexed farmer, uint256 coverage);
    event PoolFunded(address indexed from, uint256 amount);
    event PayoutExecuted(bytes32 indexed policyId, bytes32 indexed eventId, Tier tier, uint256 amount, bytes32 hash);

    modifier onlyOracle() { require(msg.sender == oracle, "not oracle"); _; }

    constructor(address _oracle) Ownable(msg.sender) { oracle = _oracle; }

    function setOracle(address a) external onlyOwner { oracle = a; }

    function fundPool() external payable {
        poolBalance += msg.value;
        emit PoolFunded(msg.sender, msg.value);
    }

    function registerPolicy(
        bytes32 policyId, address farmer, uint256 coverage,
        uint16[3] calldata tierBps, uint64 from, uint64 to
    ) external onlyOwner {
        require(!policies[policyId].active, "exists");
        policies[policyId] = Policy(farmer, coverage, tierBps, from, to, 0, true);
        emit PolicyRegistered(policyId, farmer, coverage);
    }

    function submitVerifiedEvent(
        bytes32 policyId, bytes32 eventId, Tier tier, bytes32 hash
    ) external onlyOracle nonReentrant {
        Policy storage p = policies[policyId];
        require(p.active, "inactive");
        require(block.timestamp >= p.activeFrom && block.timestamp <= p.activeTo, "outside period");
        require(!eventPaid[eventId], "already paid");
        require(tier != Tier.None, "no tier");

        uint256 amount = (p.coverage * p.tierBps[uint8(tier) - 1]) / 10000;
        require(p.paidOut + amount <= p.coverage, "coverage exceeded");
        require(amount <= poolBalance, "pool underfunded");

        eventPaid[eventId] = true;
        eventHash[eventId] = hash;
        p.paidOut += amount;
        poolBalance -= amount;

        (bool ok, ) = p.farmer.call{value: amount}("");
        require(ok, "transfer failed");
        emit PayoutExecuted(policyId, eventId, tier, amount, hash);
    }
}
```
Notes for Claude Code:
- Use demo ETH on Sepolia, or a local Hardhat node with a script that funds the pool. The UI converts "INR 25,000" to a demo token amount using a fixed rate and shows both.
- Tests: oracle-only access, double payout rejected, coverage cap, outside period, underfunded pool, reentrancy.
- Deploy script writes the address and ABI to `backend/app/contracts.json` and `frontend/src/lib/contracts.json`.

## 11. Simulator and demo mode (`simulator/`)

`simulate.py` posts signed readings to `/ingest` exactly like the ESP32. Scenarios in `scenarios.yaml`:

| Scenario | Behaviour |
|---|---|
| `normal` | Light rain, soil 45 to 60%, level 5 to 9 cm |
| `forecast_flood` | Sensors normal, but the forecast shows heavy rain at day 4 (risk 23% -> 82%) |
| `flood` | Rain ramps to 150+ mm/24h, level rises to 35+ cm for 3+ hours (time-compressed) |
| `drought` | 14+ dry days, soil falls under 20%, temperature rises |
| `sensor_fraud` | One reading of 500 mm in 10 min while neighbours and weather stay calm |
| `offline` | No readings for 30 min, to test the fallback |

`POST /demo/scenario {"name": "flood", "speed": 60}` switches the scenario and compresses time. The Demo page has buttons for every scenario, and it must work with zero hardware.

## 12. Firmware (`firmware/`)

- PlatformIO, `board = esp32dev`, Arduino framework.
- Pins in `config.h`: tipping bucket (interrupt, debounce 50 ms, 0.2 mm per tip), capacitive soil (ADC, wet/dry calibration constants), water level (ADC or ultrasonic), DHT22 or BME280.
- Loop: read every `SAMPLE_INTERVAL_S` (60 s, or 2 s in demo mode), build the JSON, sign it with HMAC-SHA256 (shared secret from `config.h`), POST over HTTPS, and increment `seq`.
- Offline buffer: if the POST fails, store up to 500 readings in flash (LittleFS ring buffer) and flush them in order when Wi-Fi returns.
- Deep sleep is optional (`USE_DEEP_SLEEP`) with the rain tip counter in RTC memory.
- Serial debug output and an optional OLED line for each reading.
- If no hardware is available, the firmware can also be simulated in Wokwi with potentiometers standing in for the soil and water-level sensors.

## 13. Frontend

Mobile-first, because the farmer uses a phone. Plain language, with no blockchain or AI jargon in the farmer views.

- **Dashboard:** crop and acreage, overall risk gauge (green / amber / red), flood and drought %, latest sensor values with a mini chart, coverage, and buttons for Alerts, Insurance and Payouts.
- **Alerts:** 7-day forecast risk chart plus messages like "High flood risk predicted for your farm. Prepare your field and monitor the situation."
- **Policy:** thresholds in plain words ("If it rains more than 100 mm in a day and the water stays above 30 cm for 3 hours"), coverage and payout tiers.
- **Event detail:** the evidence bars (the AI Confidence Layer), the verification checklist (IoT, weather, satellite (simulated), anomaly check), the event hash and a "verify integrity" button.
- **Payouts:** timeline (Event verified -> Policy validated -> Contract executed -> Paid) with the tx link.
- **Community pool:** pool balance, farmers covered, events, total payout.
- **Recovery:** checklist plus a chat box.
- **Demo page:** scenario buttons, speed slider, reset button.
- Show the legal footer from section 1. Add an English / Tamil toggle for the alert and dashboard strings (`i18n.ts`).

## 14. Notifications and recovery assistant

- `notify.py`: when risk crosses 70% (up) or an event is verified or paid, send an SMS or WhatsApp message through Twilio if `TWILIO_ENABLED=true`. Otherwise log the message to the Alerts table and the console. Templates are in English and Tamil. Rate limit to one alert per type per 6 hours.
- `recovery_ai.py`: POST `/recovery` with {farm_id, question}. The system prompt includes the crop, stage, event type and tier, and region. It must:
  - give general, practical recovery guidance (drainage, replanting windows, soil checks);
  - never promise payouts or give legal or financial guarantees;
  - point to local agricultural officers and official schemes for high-stakes decisions;
  - answer in the farmer's chosen language.

## 15. Environment variables (`.env.example`)
```
DATABASE_URL=sqlite:///./rainpool.db
DEVICE_SHARED_SECRET=change-me
DEMO_MODE=true
OPEN_METEO_LAT=10.78
OPEN_METEO_LON=79.13
ANTHROPIC_API_KEY=
RPC_URL=http://127.0.0.1:8545
ORACLE_PRIVATE_KEY=
CONTRACT_ADDRESS=
TWILIO_ENABLED=false
TWILIO_SID=
TWILIO_TOKEN=
TWILIO_FROM=
FARMER_PHONE=
```

## 16. Phase prompts for Claude Code

Paste one at a time. After each, run the tests and fix failures before continuing.

**Phase 1: Skeleton, backend core and simulator**
> Read CLAUDE.md. Create the repo layout from section 3. Implement the FastAPI app with SQLModel tables, `/ingest` with HMAC verification (section 4.1), the readings and farms endpoints, and `simulator/simulate.py` with the `normal` scenario. Seed one farm RP001 (rice, flowering, 2 acres, Tamil Nadu) and the policy from 4.2. Add pytest tests for signature, replay and timestamp rejection. Run everything and show me it working.

**Phase 2: Weather, risk engine and forecast risk**
> Implement `services/weather.py` (Open-Meteo with cached fallback), `satellite_sim.py`, `risk_engine.py` with the exact formulas and `crop_factors.yaml` from section 6, and the `/farms/{id}/risk` and `/forecast-risk` endpoints. Add unit tests with known inputs. Add the `forecast_flood` scenario so risk goes about 23% -> 82%.

**Phase 3: Verification and anti-fraud**
> Implement `verification.py` and `ml/anomaly.py` per section 7, including the sensor trust score and the three decisions. Train the IsolationForest on synthetic data via `train_anomaly.py`. Add the `sensor_fraud` and `offline` scenarios. Tests: the 500 mm spike must give `anomaly` and never a payout.

**Phase 4: Policy engine and hashing**
> Implement `policy_engine.py` and `hashing.py` per sections 8 and 9 as pure, fully unit-tested functions. Add `/events/{id}`, `/events/{id}/payout` (without the chain call yet, return a simulated tx) and `/verify-integrity`. Return reasons for every decision.

**Phase 5: Smart contract**
> In `contracts/`, set up Hardhat and implement `RainPool.sol` from section 10 plus a full test suite. Write the deploy script, deploy to a local node, and implement `services/chain.py` so `/events/{id}/payout` calls `submitVerifiedEvent`. Store the tx hash on the Payout row.

**Phase 6: Frontend**
> Build the React frontend from section 13, mobile-first, wired to the API, with the Demo page. Use Recharts for the gauge, sensor charts and 7-day forecast chart. Add the Tamil and English toggle.

**Phase 7: Notifications, recovery assistant, community pool**
> Implement `notify.py`, `recovery_ai.py` and `/pool` per section 14. Add the Recovery and Pool pages. Keep Twilio behind the flag.

**Phase 8: Firmware**
> Write the PlatformIO firmware per section 12. It must produce the exact signed JSON from section 4.1, with offline buffering. Add a README with the wiring table and the calibration steps.

**Phase 9: Polish and demo**
> Add `docs/demo-script.md` (the 3-minute flow below), `docs/impact.md` and `docs/roadmap.md`. Add a one-command start (`make demo`) that runs the backend, simulator, local chain and frontend. Run the full flow end to end and fix anything that breaks.

## 17. Demo script (3 minutes)

1. **Normal farm** (`normal`): all green, risk low.
2. **Prediction** (`forecast_flood`): risk 23% -> 82%, the SMS arrives.
3. **Physical event:** pour water on the model farm (or switch to `flood`). Level, rain and soil all rise.
4. **Verification:** IoT, weather, satellite (simulated) and the anomaly check all go green. Show the evidence bars.
5. **Fraud test** (`sensor_fraud`): one sensor shows a fake 500 mm and the system refuses to pay.
6. **Trigger and payout:** "Parametric event verified: coverage INR 50,000, payout INR 25,000". The contract executes and the wallet is credited.
7. **Recovery:** the assistant gives a checklist.
8. Close with the tagline.

Line to say out loud: "The AI predicts and explains, but fixed policy rules decide the payout."

## 18. Impact slide numbers (fill with real sources)
- Payout time: minutes (RainPool) vs. weeks to months (traditional claims). Cite your source.
- Sensor node cost: add up your actual BOM.
- Farmers covered per cooperative: use a real cooperative size.

## 19. Known limitations (state these honestly in the pitch)
- Thresholds and crop factors are simulated, not actuarially validated.
- Satellite data is simulated in the demo.
- Basis risk: a trigger can miss real crop damage. Roadmap: manual review and partial-payout tiers.
- Real deployment needs licensed insurers, regulatory approval and a proper payment rail (for example UPI) and not a crypto wallet.

## 20. Definition of done
- [ ] `make demo` starts everything with no hardware
- [ ] All six scenarios work
- [ ] Fraud scenario produces `anomaly` and no payout
- [ ] Verified flood produces one on-chain payout, and a second attempt is rejected
- [ ] Integrity check passes on the stored hash
- [ ] Policy engine, risk engine and contract tests all pass
- [ ] SMS or the logged alert fires at 70% risk
- [ ] ESP32 can replace the simulator with no backend changes

## 21. Project decisions (agreed with the user)
- Repo lives at `E:\rainpool`.
- "App and web": the React + Vite + TS frontend is the web app, and it is also wrapped as an Android app with Capacitor (Phase 6).
- Recovery assistant model: `claude-sonnet-5-5` (newer than the spec's original `claude-sonnet-4-6`).
- Python: the spec says 3.11; the code targets 3.11+ and is tested on the local 3.14.
