# RainPool architecture

> Demo only. Real deployment requires licensed insurer partners.
> The AI predicts and explains; fixed policy rules decide the payout.

## Data flow (so far)

```
sensor node / simulator --signed JSON--> POST /ingest --> Reading
                                                              |
Open-Meteo (or demo scenario / cache / fallback) --> WeatherSnapshot
                                                              |
simulated satellite (from the latest reading) --> SatelliteSnapshot
                                                              v
                                              risk_engine (pure functions)
                                                              v
                       GET /farms/{id}/risk, GET /farms/{id}/forecast-risk
```

Later phases add verification, the policy engine, hashing and the contract.

## Risk model (`backend/app/services/risk_engine.py`)

Implements spec section 6 exactly. Every sub-score is `norm(x, lo, hi) =
clip((x - lo) / (hi - lo), 0, 1)`; public scores are x100.

| Score | Formula |
|---|---|
| Flood | `0.35 rain24h(20..200) + 0.30 level(5..40) + 0.20 soil(50..100) + 0.15 forecast72h(20..250)`, x crop flood factor |
| Drought | `0.35 dryDays(3..21) + 0.30 (1 - soil(10..45)) + 0.15 temp(30..42) + 0.20 (1 - forecast7d(0..60))`, x crop drought factor |
| Crop stress | `0.8 max(flood, drought) + 0.2 (1 - ndvi / baseline)` |

Levels: green below 40, amber 40 to 69, red from 70 (the alert threshold).

**Crop factors** live in `backend/app/crop_factors.yaml`. They are heuristic
placeholders, not agronomically or actuarially validated. An unknown crop or
stage uses 1.0 and the API says so in `reasons`.

**Forecast risk** runs the same formulas for 7 days (day 1 = today). Soil and
standing water are projected simply: `soil += 0.3 x rain - 1.5 - 0.25 x
max(0, tmax - 30)` and `level = 0.8 x level + 0.15 x rain`. These constants are
also placeholders.

**Evidence** (the "AI Confidence Layer" bars) gives each source a 0..1
agreement with flood and with drought: IoT rain, water level, soil, weather
(observed rain) and satellite (simulated). `null` means the source had no data,
which is different from 0.

## Weather (`backend/app/services/weather.py`)

1. In `DEMO_MODE`, the active scenario's `weather` block in
   `simulator/scenarios.yaml` (repeatable demos, labelled "demo scenario").
2. Open-Meteo, no key: past 21 days + 7 forecast days.
3. The last good Open-Meteo snapshot in the database ("cache").
4. `weather_fallback.json` ("fallback").

Snapshots are reused for 15 minutes, or refreshed at once when the scenario
changes.

## Satellite (`backend/app/services/satellite_sim.py`)

Simulated, always. NDVI and flooded fraction are derived from the latest
sensor reading with small repeatable noise, and the API labels them
`"simulated"`.

## Demo scenarios

`POST /demo/scenario {"name": "forecast_flood", "speed": 60}` sets the active
scenario (DEMO_MODE only). The simulator polls `GET /demo/scenario` and
follows it, so the Demo page can drive everything with no hardware.
