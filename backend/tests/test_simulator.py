"""The simulator must produce readings the backend accepts, like the ESP32 will."""
import random
import time

from simulator import simulate

from .conftest import SECRET


def _node(seed=1):
    scenario = simulate.load_scenarios()["normal"]
    rng = random.Random(seed)
    return scenario, rng, simulate.initial_state("RP001-NODE1", scenario, 1, rng, start_hour=6.0)


def test_simulator_signature_matches_backend():
    from app.security import canonical_body, verify

    scenario, rng, state = _node()
    body = simulate.sign_payload(simulate.step(state, scenario, 60, rng, int(time.time())), SECRET)
    assert simulate.canonical_body(body) == canonical_body(body)
    assert verify(body, SECRET)


def test_normal_scenario_stays_in_range():
    scenario, rng, state = _node(seed=42)
    for _ in range(24 * 60):  # one simulated day at 60 s per sample
        r = simulate.step(state, scenario, 60, rng, int(time.time()))
        assert 45 <= r["soil_moisture_pct"] <= 60
        assert all(isinstance(r[k], float) for k in r if k not in ("device_id", "ts", "seq"))
        assert 5 <= r["water_level_cm"] <= 9
        assert r["rain_mm_24h"] < 30  # light rain only
        assert round(r["rain_mm_interval"] / 0.2, 6) == int(round(r["rain_mm_interval"] / 0.2))
    assert r["seq"] == 24 * 60


def test_rain_window_drops_rain_older_than_24h():
    scenario, rng, state = _node()
    first = simulate.step(state, scenario, 60, rng, 0)["rain_mm_24h"]
    assert first >= 4.0  # initial rain in the window
    state.rain_window.clear()
    state.rain_window.append((state.sim_t, 5.0))
    for _ in range(24 * 60 + 1):
        r =simulate.step(state, {**scenario, "rain": {"chance_per_sample": 0}}, 60, rng, 0)
    assert r["rain_mm_24h"] == 0.0


def test_simulated_readings_are_accepted_by_ingest(client):
    scenario, rng, state = _node()
    for _ in range(5):
        body = simulate.sign_payload(simulate.step(state, scenario, 60, rng, int(time.time())), SECRET)
        assert client.post("/ingest", json=body).status_code == 201
    assert client.get("/farms/RP001/readings").json()["count"] == 5
