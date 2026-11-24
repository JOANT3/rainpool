"""Unit tests for verification.py and the anomaly model (spec section 7)."""
import random
from types import SimpleNamespace as R

import pytest

from app.ml import anomaly
from app.scenarios import load_scenarios
from app.seed import DEFAULT_POLICY as POLICY
from app.services import verification as v
from simulator import simulate


# --- 7.1 cross-source -------------------------------------------------------

def test_cross_source_within_15_mm_passes():
    c = v.cross_source_check(18.0, {"weather": 4.0, "NB1": 5.0, "NB2": 3.0})
    assert c.status == v.PASS  # |18 - 4| = 14 <= max(1, 15)


def test_cross_source_uses_25_percent_when_larger():
    assert v.cross_source_check(200.0, {"weather": 165.0, "NB1": 170.0, "NB2": 160.0}).status == v.PASS  # 30 <= 42.5
    assert v.cross_source_check(220.0, {"weather": 165.0, "NB1": 170.0, "NB2": 160.0}).status == v.FAIL  # 55 > 42.5


def test_cross_source_500mm_spike_fails_and_explains():
    c = v.cross_source_check(504.0, {"weather": 3.0, "NB1": 4.0, "NB2": 4.4})
    assert c.status == v.FAIL and "504" in c.detail and "median" in c.detail


def test_cross_source_ignores_missing_sources_and_handles_none():
    assert v.cross_source_check(4.0, {"weather": None, "NB1": 4.0}).status == v.PASS
    assert v.cross_source_check(4.0, {"weather": None}).status == v.NA
    assert v.cross_source_check(None, {"weather": 3.0}).status == v.NA


# --- 7.2 plausibility ---------------------------------------------------------

def rd(ts, rain=0.0, level=7.0, soil=55.0):
    return R(ts=ts, rain_mm_interval=rain, water_level_cm=level, soil_moisture_pct=soil)


def by_name(checks):
    return {c.name: c.status for c in checks}


def test_single_500mm_interval_is_implausible():
    assert by_name(v.plausibility_checks([rd(0), rd(1, rain=500)], speed=60))["rain_rate"] == v.FAIL


def test_rain_window_is_10_simulated_minutes():
    # 6 x 10 mm one sim-minute apart = 60 mm in 10 min -> fail
    assert by_name(v.plausibility_checks([rd(i, rain=10) for i in range(6)], speed=60))["rain_rate"] == v.FAIL
    # same rain spread over 30 sim minutes (one every 5 min) -> only 20-30 mm in any 10 min -> pass
    spread = [rd(i * 5, rain=10) for i in range(6)]
    assert by_name(v.plausibility_checks(spread, speed=60))["rain_rate"] == v.PASS


def test_heavy_but_real_rain_is_plausible():
    readings = [rd(i, rain=2.0, level=8 + 0.3 * i, soil=60 + 0.5 * i) for i in range(30)]
    assert all(c.status == v.PASS for c in v.plausibility_checks(readings, speed=60))


def test_water_jump_over_20cm_in_5_min_fails():
    assert by_name(v.plausibility_checks([rd(0, level=8), rd(2, level=30)], speed=60))["water_level_jump"] == v.FAIL
    # the same rise over 30 sim minutes is fine
    slow = [rd(i, level=8 + i * 22 / 30) for i in range(31)]
    assert by_name(v.plausibility_checks(slow, speed=60))["water_level_jump"] == v.PASS


def test_soil_drop_during_heavy_rain_fails():
    checks = v.plausibility_checks([rd(0, soil=60), rd(1, rain=6, soil=55)], speed=60)
    assert by_name(checks)["soil_vs_rain"] == v.FAIL


# --- 7.3 anomaly model --------------------------------------------------------

@pytest.fixture(scope="module")
def model():
    return anomaly.load_model()


def test_model_flags_500mm_spike(model):
    flagged, score, oor = model.is_anomaly([500.0, 0.0, 0.0, 29.0, 15])
    assert flagged and "rain_rate" in oor


def test_model_flags_impossible_water_jump(model):
    assert model.is_anomaly([0.0, 25.0, 0.0, 29.0, 15])[0]


def stream(name, n, seed=3):
    """Feature vectors from the simulator's farm node for a scenario (one sample = one sim minute)."""
    sc = load_scenarios()[name]
    rng = random.Random(seed)
    st = simulate.initial_state("RP001-NODE1", load_scenarios()["normal"], 1, rng, 6.0)
    for _ in range(20):  # settle in normal first, then switch, as in the demo
        simulate.step(st, load_scenarios()["normal"], 60, rng, 0)
    simulate.enter_scenario(st, sc)
    prev, out = None, []
    for i in range(n):
        r = simulate.step(st, sc, 60, rng, 1_800_000_000 + 60 * i)
        if r is None:
            continue
        cur = R(**r)
        if prev:
            out.append(anomaly.features(prev, cur, speed=1))
        prev = cur
    return out


@pytest.mark.parametrize("name", ["normal", "forecast_flood", "flood", "drought"])
def test_model_does_not_flag_real_scenarios(model, name):
    flagged = [f for f in stream(name, 400) if model.is_anomaly(f)[0]]
    assert flagged == []


def test_model_flags_the_fraud_scenario_spike_only(model):
    flags = [model.is_anomaly(f)[0] for f in stream("sensor_fraud", 30)]
    assert sum(flags) == 1


def test_features_use_rates_per_simulated_minute():
    a, b = R(ts=0, rain_mm_interval=0, water_level_cm=8, soil_moisture_pct=50, temp_c=29), \
        R(ts=2, rain_mm_interval=1.0, water_level_cm=9, soil_moisture_pct=52, temp_c=29)
    f = anomaly.features(a, b, speed=60)  # 2 real s x 60 = 2 sim min
    assert f[:3] == pytest.approx([0.5, 0.5, 1.0])


# --- evidence, confidence, decision, trust ---------------------------------------

def flood_ev(**kw):
    base = dict(online=True, rain_24h_mm=160, water_level_cm=35, soil_moisture_pct=95, weather_rain_24h_mm=150,
                forecast_rain_7d_mm=200, days_since_rain=0, flooded_fraction=0.83, ndvi=0.6, ndvi_baseline=0.78)
    base.update(kw)
    return v.event_evidence("flood", POLICY, **base)


def test_flood_evidence_is_relative_to_policy_thresholds():
    assert flood_ev() == {"iot": 1.0, "water_level": 1.0, "soil": 1.0, "weather": 1.0, "satellite": 1.0}
    half = flood_ev(rain_24h_mm=50, water_level_cm=15, soil_moisture_pct=70, weather_rain_24h_mm=50, flooded_fraction=0.3)
    assert half == {"iot": 0.5, "water_level": 0.5, "soil": 0.5, "weather": 0.5, "satellite": 0.5}


def test_offline_sensor_gives_no_sensor_evidence():
    ev = flood_ev(online=False)
    assert ev["iot"] is None and ev["water_level"] is None and ev["soil"] is None
    assert ev["weather"] == 1.0


def test_drought_evidence():
    ev = v.event_evidence("drought", POLICY, online=True, rain_24h_mm=0, water_level_cm=0, soil_moisture_pct=15,
                          weather_rain_24h_mm=0, forecast_rain_7d_mm=0, days_since_rain=16,
                          flooded_fraction=0, ndvi=0.5, ndvi_baseline=0.78)
    assert ev == {"iot": 1.0, "water_level": 1.0, "soil": 1.0, "weather": 1.0, "satellite": 1.0}


def test_confidence_is_weighted_mean_times_trust():
    ev = {"iot": 1.0, "water_level": 0.5, "soil": 1.0, "weather": 0.5, "satellite": 1.0}
    # (.25 + .10 + .15 + .10 + .20) / 1.0 = 0.8 ; x trust 0.9
    assert v.confidence(ev, 0.9, online=True) == pytest.approx(0.72)
    # missing sources are left out and the weights renormalised; offline x0.8
    assert v.confidence({"iot": None, "water_level": None, "soil": None, "weather": 1.0, "satellite": 0.5},
                        1.0, online=False) == pytest.approx(0.6)
    assert v.confidence({k: None for k in ev}, 1.0, online=True) == 0.0


def checks(cross=v.PASS, extra=()):
    return [v.Check("cross_source", cross, ""), v.Check("anomaly_model", v.PASS, ""), *extra]


def test_decide_verified():
    status, reasons, review = v.decide(online=True, checks=checks(), confidence_value=0.9, min_confidence=0.75)
    assert status == "verified" and not review and reasons


def test_decide_anomaly_beats_everything():
    status, reasons, _ = v.decide(online=True, checks=checks(cross=v.FAIL), confidence_value=0.99, min_confidence=0.75)
    assert status == "anomaly" and reasons[0].startswith("Sensor Anomaly")


def test_decide_offline_needs_manual_review():
    status, reasons, review = v.decide(online=False, checks=checks(cross=v.NA), confidence_value=0.9,
                                       min_confidence=0.75)
    assert status == "insufficient_data" and review and "offline" in reasons[0]


def test_decide_low_confidence_is_not_verified():
    status, reasons, _ = v.decide(online=True, checks=checks(), confidence_value=0.7, min_confidence=0.75)
    assert status == "insufficient_data" and "below" in reasons[0]


def test_decide_needs_a_cross_check():
    assert v.decide(online=True, checks=checks(cross=v.NA), confidence_value=0.9, min_confidence=0.75)[0] \
        == "insufficient_data"


def test_trust_updates_and_bounds():
    assert v.update_trust(0.8, disagreed=False, agreed=True) == 0.81
    assert v.update_trust(0.8, disagreed=True, agreed=False) == 0.65
    assert v.update_trust(0.99, disagreed=False, agreed=True) == 0.99
    assert v.update_trust(0.1, disagreed=True, agreed=False) == 0.0
    assert v.update_trust(0.8, disagreed=False, agreed=False) == 0.8


def test_online_uses_simulated_time():
    assert v.is_online(1000, 1009, speed=60)       # 9 sim min
    assert not v.is_online(1000, 1011, speed=60)   # 11 sim min
    assert v.is_online(1000, 1000 + 540, speed=1)
    assert not v.is_online(None, 1000, speed=1)
