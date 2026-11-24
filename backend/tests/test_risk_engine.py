"""Risk engine unit tests with hand-computed inputs (spec section 6)."""
import pytest

from app.scenarios import load_scenarios
from app.services import risk_engine as re
from app.services.risk_engine import RiskInputs

FACTORS = re.load_crop_factors()


def inputs(**kw) -> RiskInputs:
    base = dict(
        rain_24h_mm=0.0, water_level_cm=0.0, soil_moisture_pct=50.0, temp_c=30.0,
        forecast_rain_72h_mm=0.0, forecast_rain_7d_mm=60.0, days_since_rain=0,
        crop="rice", stage="tillering",  # factor 1.0 for both
    )
    base.update(kw)
    return RiskInputs(**base)


# --- norm ---

@pytest.mark.parametrize("x,expected", [(20, 0.0), (110, 0.5), (200, 1.0), (-5, 0.0), (999, 1.0)])
def test_norm(x, expected):
    assert re.norm(x, 20, 200) == pytest.approx(expected)


# --- flood ---

def test_flood_all_midpoints_is_half():
    # rain 110 -> .5, level 22.5 -> .5, soil 75 -> .5, fcst 135 -> .5
    score, c = re.flood_score(
        inputs(rain_24h_mm=110, water_level_cm=22.5, soil_moisture_pct=75, forecast_rain_72h_mm=135), FACTORS)
    assert (c["rain"], c["level"], c["soil_sat"], c["fcst_rain"]) == pytest.approx((0.5, 0.5, 0.5, 0.5))
    assert score == pytest.approx(0.5)


def test_flood_weights():
    # only rain maxed -> 0.35; only level -> 0.30; only soil -> 0.20; only forecast -> 0.15
    assert re.flood_score(inputs(rain_24h_mm=200), FACTORS)[0] == pytest.approx(0.35)
    assert re.flood_score(inputs(water_level_cm=40), FACTORS)[0] == pytest.approx(0.30)
    assert re.flood_score(inputs(soil_moisture_pct=100), FACTORS)[0] == pytest.approx(0.20)
    assert re.flood_score(inputs(forecast_rain_72h_mm=250), FACTORS)[0] == pytest.approx(0.15)


def test_flood_crop_factor_rice_flowering():
    score, c = re.flood_score(inputs(rain_24h_mm=110, water_level_cm=22.5, soil_moisture_pct=75,
                                     forecast_rain_72h_mm=135, stage="flowering"), FACTORS)
    assert c["crop_factor"] == 1.2
    assert score == pytest.approx(0.6)


def test_flood_is_clipped_at_one():
    score, c = re.flood_score(inputs(rain_24h_mm=500, water_level_cm=90, soil_moisture_pct=100,
                                     forecast_rain_72h_mm=400, stage="flowering"), FACTORS)
    assert c["raw"] == pytest.approx(1.0)
    assert score == 1.0


# --- drought ---

def test_drought_all_midpoints_is_half():
    # dry 12 -> .5, soil 27.5 -> 1-.5, temp 36 -> .5, fcst7d 30 -> 1-.5
    score, c = re.drought_score(
        inputs(days_since_rain=12, soil_moisture_pct=27.5, temp_c=36, forecast_rain_7d_mm=30), FACTORS)
    assert (c["dry"], c["soil"], c["heat"], c["fcst"]) == pytest.approx((0.5, 0.5, 0.5, 0.5))
    assert score == pytest.approx(0.5)


def test_drought_weights():
    wet = dict(soil_moisture_pct=45, forecast_rain_7d_mm=60)
    assert re.drought_score(inputs(days_since_rain=21, **wet), FACTORS)[0] == pytest.approx(0.35)
    assert re.drought_score(inputs(soil_moisture_pct=10, forecast_rain_7d_mm=60), FACTORS)[0] == pytest.approx(0.30)
    assert re.drought_score(inputs(temp_c=42, **wet), FACTORS)[0] == pytest.approx(0.15)
    assert re.drought_score(inputs(soil_moisture_pct=45, forecast_rain_7d_mm=0), FACTORS)[0] == pytest.approx(0.20)


def test_drought_crop_factor_groundnut_pod_fill():
    score, c = re.drought_score(inputs(days_since_rain=12, soil_moisture_pct=27.5, temp_c=36,
                                       forecast_rain_7d_mm=30, crop="groundnut", stage="pod_fill"), FACTORS)
    assert c["crop_factor"] == 1.2 and score == pytest.approx(0.6)


def test_unknown_crop_uses_factor_one_and_says_so():
    r = re.assess(inputs(crop="millet", stage="heading", rain_24h_mm=110))
    assert r.components["flood"]["crop_factor"] == 1.0
    assert any("millet/heading" in s for s in r.reasons)


# --- crop stress, levels, assess ---

def test_crop_stress_blend():
    # 0.8 * max(.6, .2) + 0.2 * (1 - .6/.8) = .48 + .05
    assert re.crop_stress_score(0.6, 0.2, 0.6, 0.8) == pytest.approx(0.53)
    assert re.crop_stress_score(0.6, 0.2, None, None) == pytest.approx(0.48)
    assert re.crop_stress_score(0.0, 0.0, 0.9, 0.8) == 0.0  # NDVI above baseline is no drop


@pytest.mark.parametrize("pct,level", [(0, "green"), (39.9, "green"), (40, "amber"), (69.9, "amber"), (70, "red")])
def test_risk_level(pct, level):
    assert re.risk_level(pct) == level


def test_assess_scales_to_percent_and_explains():
    r = re.assess(inputs(rain_24h_mm=110, water_level_cm=22.5, soil_moisture_pct=75,
                         forecast_rain_72h_mm=135, stage="flowering",
                         observed_weather_rain_24h_mm=110, ndvi=0.6, ndvi_baseline=0.8, flooded_fraction=0.4))
    assert r.flood == 60.0 and r.primary == "flood" and r.level == "amber"
    assert r.crop_stress == pytest.approx(53.0)
    assert r.evidence["flood"] == {"iot": 0.5, "water_level": 0.5, "soil": 0.5, "weather": 0.5, "satellite": 0.4}
    assert any("110 mm" in s for s in r.reasons)


def test_evidence_marks_missing_sources_as_none():
    r = re.assess(inputs())
    assert r.evidence["flood"]["weather"] is None and r.evidence["flood"]["satellite"] is None


def test_normal_conditions_are_green():
    r = re.assess(inputs(rain_24h_mm=4, water_level_cm=7, soil_moisture_pct=52, temp_c=30,
                         forecast_rain_72h_mm=6, forecast_rain_7d_mm=12, days_since_rain=1, stage="flowering"))
    assert r.level == "green" and r.flood < 10 and r.drought < 25


# --- forecast ---

def test_forecast_projection_by_hand():
    # Day 1: soil 50 + .3*20 - 1.5 - .25*(32-30) = 54.0 ; level 10*.8 + .15*20 = 11.0
    d = re.forecast_risk(soil_moisture_pct=50, water_level_cm=10, days_since_rain=5,
                         daily_rain_mm=[20, 0], daily_temp_max_c=[32, 30], crop="rice", stage="tillering")
    assert (d[0]["soil_moisture_pct"], d[0]["water_level_cm"]) == (54.0, 11.0)
    # Day 2, no rain: soil 54 - 1.5 = 52.5 ; level 11 * .8 = 8.8 ; dry days restart after the rain day
    assert (d[1]["soil_moisture_pct"], d[1]["water_level_cm"]) == (52.5, 8.8)
    assert [x["day"] for x in d] == [1, 2]


def test_forecast_dry_days_count_up_and_reset():
    d = re.forecast_risk(soil_moisture_pct=30, water_level_cm=0, days_since_rain=10,
                         daily_rain_mm=[0, 0, 5, 0], daily_temp_max_c=[35] * 4, crop="rice", stage="tillering")
    # drought "dry" sub-score rises over days 1-2, then drops after the 5 mm day
    assert d[1]["drought"] > d[0]["drought"] > d[2]["drought"]


@pytest.mark.parametrize("soil,level", [(55, 7), (57.5, 8), (60, 9)])
def test_forecast_flood_scenario_goes_about_23_to_82(soil, level):
    w = load_scenarios()["forecast_flood"]["weather"]
    d = re.forecast_risk(soil_moisture_pct=soil, water_level_cm=level, days_since_rain=w["days_since_rain_gt2mm"],
                         daily_rain_mm=w["daily_rain_mm"], daily_temp_max_c=w["daily_temp_max_c"],
                         crop="rice", stage="flowering")
    assert 18 <= d[0]["overall"] <= 28
    assert 78 <= d[3]["overall"] <= 86
    assert max(d, key=lambda x: x["overall"])["day"] == 4
    assert d[3]["level"] == "red"


def test_normal_scenario_forecast_stays_green():
    w = load_scenarios()["normal"]["weather"]
    d = re.forecast_risk(soil_moisture_pct=52, water_level_cm=7, days_since_rain=w["days_since_rain_gt2mm"],
                         daily_rain_mm=w["daily_rain_mm"], daily_temp_max_c=w["daily_temp_max_c"],
                         crop="rice", stage="flowering")
    assert all(x["level"] == "green" for x in d)
