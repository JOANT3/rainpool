"""Policy engine unit tests (spec section 8). Pure functions, hand-built inputs."""
import copy
from datetime import date
from types import SimpleNamespace as NS

import pytest

from app.seed import DEFAULT_POLICY
from app.services import policy_engine as pe

POLICY = copy.deepcopy(DEFAULT_POLICY)


def reading(ts, rain=160.0, level=35.0, soil=95.0):
    return NS(ts=ts, rain_mm_24h=rain, water_level_cm=level, soil_moisture_pct=soil)


def window(minutes, rain=160.0, level=35.0, start=1_000_000):
    """One reading per simulated minute (1 real s at time_scale 60)."""
    return [reading(start + i, rain, level) for i in range(minutes + 1)]


def event(**kw):
    base = dict(event_id="EVT-0001", type="flood", started_at=date(2026, 11, 20),
                verification_status="verified", confidence=0.9)
    base.update(kw)
    return NS(**base)


def ev(readings, e=None, **kw):
    return pe.evaluate(POLICY, readings, e or event(), time_scale=60, **kw)


def failed(d):
    return {c.rule for c in d.checks if not c.passed}


# --- the spec's worked example ---

def test_severe_flood_pays_half_of_coverage():
    d = ev(window(180))
    assert d.eligible and d.tier == "severe" and d.amount_inr == 25_000
    assert d.reasons[0] == "Pays INR 25,000: severe flood, 50% of INR 50,000 coverage."
    assert failed(d) == set()


# --- 1. active period ---

@pytest.mark.parametrize("day,ok", [(date(2026, 6, 1), True), (date(2026, 11, 30), True),
                                    (date(2026, 5, 31), False), (date(2026, 12, 1), False)])
def test_policy_period_inclusive(day, ok):
    assert pe.is_active(POLICY, day) is ok
    d = ev(window(180), event(started_at=day))
    assert d.eligible is ok
    if not ok:
        assert "policy_active" in failed(d) and d.final


# --- 2. duration ---

def test_trigger_must_hold_three_hours():
    d = ev(window(170))  # 2.8 h
    assert not d.eligible and failed(d) == {"trigger_held"}
    assert not d.final  # it may still qualify later
    assert any("held for 2.8 h (needs 3 h)" in r for r in d.reasons)


def test_both_conditions_must_hold():
    assert "trigger_held" in failed(ev(window(200, level=29.9)))
    assert "trigger_held" in failed(ev(window(200, rain=99.9)))


def test_a_dip_restarts_the_clock():
    w = window(100) + [reading(1_000_101, level=20)] + window(100, start=1_000_102)
    assert "trigger_held" in failed(ev(w))  # two 100-minute runs, never 3 h straight


def test_a_long_gap_breaks_the_run():
    w = window(100) + window(100, start=1_000_100 + 15)  # 15 sim-min offline gap
    hours, _ = pe.longest_run(w, lambda r: pe.flood_condition(POLICY, r), 60)
    assert hours == pytest.approx(100 / 60)


def test_time_scale_converts_to_simulated_hours():
    w = window(180)
    assert pe.longest_run(w, lambda r: True, 60)[0] == pytest.approx(3.0)
    assert pe.longest_run(w, lambda r: True, 1)[0] == pytest.approx(180 / 3600)


# --- 3. verification ---

def test_anomaly_never_pays_and_is_final():
    d = ev(window(300), event(verification_status="anomaly", confidence=0.95))
    assert not d.eligible and d.final and d.amount_inr == 0
    assert any("anomalous events never pay" in r for r in d.reasons)


def test_unverified_is_not_paid_yet_but_not_final():
    d = ev(window(300), event(verification_status="insufficient_data", confidence=0.6))
    assert not d.eligible and not d.final and "verified_event" in failed(d)


def test_verified_but_low_confidence_does_not_pay():
    d = ev(window(300), event(confidence=0.74))
    assert not d.eligible and "verified_event" in failed(d)


# --- 4./5. tier and amount ---

@pytest.mark.parametrize("rain,tier,amount", [(100, "moderate", 10_000), (149.9, "moderate", 10_000),
                                               (150, "severe", 25_000), (220, "extreme", 40_000)])
def test_highest_tier_whose_conditions_hold(rain, tier, amount):
    d = ev(window(180, rain=rain))
    assert (d.tier, d.amount_inr) == (tier, amount)


def test_tier_uses_the_peak_inside_the_qualifying_run_only():
    # a 230 mm reading outside the run (water low) must not lift the tier
    w = [reading(999_000, rain=230, level=10)] + window(180, rain=160)
    assert ev(w).tier == "severe"
    w = window(90, rain=160) + [reading(1_000_091, rain=230)] + window(90, rain=160, start=1_000_092)
    assert ev(w).tier == "extreme"


def test_drought_uses_lowest_tier_without_tier_rules():
    w = [NS(ts=1, rain_mm_24h=0.0, water_level_cm=0.0, soil_moisture_pct=15.0)]
    d = ev(w, event(type="drought"), days_since_rain=16)
    assert d.eligible and d.tier == "moderate" and d.amount_inr == 10_000
    assert any("No tier rules for drought" in r for r in d.reasons)


def test_drought_needs_dry_days_and_dry_soil():
    dry = [NS(ts=1, rain_mm_24h=0.0, water_level_cm=0.0, soil_moisture_pct=15.0)]
    wet = [NS(ts=1, rain_mm_24h=0.0, water_level_cm=0.0, soil_moisture_pct=25.0)]
    assert "trigger_held" in failed(ev(dry, event(type="drought"), days_since_rain=13))
    assert "trigger_held" in failed(ev(wet, event(type="drought"), days_since_rain=16))
    assert "trigger_held" in failed(ev(dry, event(type="drought"), days_since_rain=None))


# --- 6. idempotency and caps ---

def test_one_payout_per_event():
    d = ev(window(180), paid_event_ids=["EVT-0001"])
    assert not d.eligible and d.final and "one_payout_per_event" in failed(d)
    assert ev(window(180), paid_event_ids=["EVT-0099"]).eligible


def test_season_payout_cap():
    d = ev(window(180), season_payout_count=2)
    assert not d.eligible and d.final and "season_payout_cap" in failed(d)
    policy = {**POLICY, "max_payouts_per_season": 3}
    assert pe.evaluate(policy, window(180), event(), time_scale=60, season_payout_count=2).eligible


def test_coverage_cap():
    assert ev(window(180), season_payout_count=1, season_paid_inr=25_000).eligible  # 50,000 exactly
    d = ev(window(180), season_payout_count=1, season_paid_inr=40_000)
    assert not d.eligible and d.final and "coverage_cap" in failed(d)


# --- general ---

def test_every_decision_has_reasons_and_every_rule_is_reported():
    for d in (ev(window(180)), ev(window(10)), ev([], event(verification_status="anomaly"))):
        assert d.reasons
        assert {"one_payout_per_event", "policy_active", "trigger_held", "verified_event",
                "tier", "season_payout_cap"} <= {c.rule for c in d.checks}


def test_evaluate_is_pure():
    policy, w, e = copy.deepcopy(POLICY), window(180), event()
    snapshot = (copy.deepcopy(policy), [vars(r).copy() for r in w], vars(e).copy())
    pe.evaluate(policy, w, e, time_scale=60)
    assert (policy, [vars(r) for r in w], vars(e)) == snapshot


def test_decision_serialises():
    d = ev(window(180)).to_dict()
    assert d["eligible"] and d["checks"][0]["rule"] == "one_payout_per_event"
