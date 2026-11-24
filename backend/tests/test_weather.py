from datetime import date, datetime, timedelta, timezone

import pytest
from sqlmodel import Session, SQLModel

from app.db import make_engine
from app.models import Farm, WeatherSnapshot
from app.services import weather as w


def open_meteo_raw(today=date(2026, 11, 24), past=None, fcst=None):
    past = past if past is not None else [0.0] * 18 + [5.0, 0.0, 1.0]
    fcst = fcst if fcst is not None else [3.0, 0.0, 12.0, 4.0, 0.0, 0.0, 1.0]
    times = [(today + timedelta(days=i)).isoformat() for i in range(-21, 7)]
    return {"daily": {"time": times, "precipitation_sum": past + fcst, "temperature_2m_max": [31.0] * 28}}


def test_days_since_rain():
    assert w.days_since_rain([0, 5, 0, 1]) == 2
    assert w.days_since_rain([0, 0, 0]) == 3
    assert w.days_since_rain([3]) == 0
    assert w.days_since_rain([2.0]) == 1  # exactly 2 mm is not a rain day (> 2 mm)


def test_parse_open_meteo():
    d = w.parse_open_meteo(open_meteo_raw())
    assert d["observed_rain_24h_mm"] == 1.0  # yesterday
    assert d["days_since_rain_gt2mm"] == 2
    assert [x["rain_mm"] for x in d["daily"]] == [3.0, 0.0, 12.0, 4.0, 0.0, 0.0, 1.0]
    assert d["daily"][0]["date"] == "2026-11-24"


def test_parse_open_meteo_handles_nulls_and_short_data():
    raw = open_meteo_raw()
    raw["daily"]["precipitation_sum"][22] = None
    assert w.parse_open_meteo(raw)["daily"][1]["rain_mm"] == 0.0
    raw["daily"]["time"] = raw["daily"]["time"][:10]
    with pytest.raises(ValueError):
        w.parse_open_meteo(raw)


class Clock:
    def __init__(self):
        self.t = datetime(2026, 11, 24, 6, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.t


@pytest.fixture
def session():
    engine = make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Farm(id="RP001", name="x", crop="rice", stage="flowering", acres=2, region="TN", lat=10.78, lon=79.13))
        s.commit()
        yield s


def farm(session):
    return session.get(Farm, "RP001")


def test_live_fetch_then_reuse_for_15_minutes(session):
    calls = []
    clock = Clock()
    svc = w.WeatherService(fetch=lambda lat, lon: calls.append((lat, lon)) or open_meteo_raw(), now=clock)
    a = svc.get(session, farm(session), demo_mode=False, scenario=None)
    assert a["source"] == "open-meteo" and not a["simulated"] and calls == [(10.78, 79.13)]
    clock.t += timedelta(minutes=14)
    svc.get(session, farm(session), demo_mode=False, scenario=None)
    assert len(calls) == 1
    clock.t += timedelta(minutes=2)
    svc.get(session, farm(session), demo_mode=False, scenario=None)
    assert len(calls) == 2


def boom(lat, lon):
    raise ConnectionError("offline")


def test_falls_back_to_last_good_snapshot(session):
    clock = Clock()
    w.WeatherService(fetch=lambda *_: open_meteo_raw(), now=clock).get(session, farm(session), demo_mode=False, scenario=None)
    clock.t += timedelta(hours=1)
    out = w.WeatherService(fetch=boom, now=clock).get(session, farm(session), demo_mode=False, scenario=None)
    assert out["source"] == "cache"
    assert out["cached_from"].startswith("2026-11-24T06:00")
    assert "ConnectionError" in out["note"]
    assert out["daily"][2]["rain_mm"] == 12.0


def test_falls_back_to_bundled_json_with_no_cache(session):
    out = w.WeatherService(fetch=boom, now=Clock()).get(session, farm(session), demo_mode=False, scenario=None)
    assert out["source"] == "fallback" and out["simulated"]
    assert len(out["daily"]) == 7 and out["daily"][0]["date"] == "2026-11-24"


def test_demo_scenario_overrides_live_weather(session):
    calls = []
    svc = w.WeatherService(fetch=lambda *_: calls.append(1) or open_meteo_raw(), now=Clock())
    out = svc.get(session, farm(session), demo_mode=True, scenario="forecast_flood")
    assert out["source"] == "demo scenario" and out["simulated"] and calls == []
    assert out["daily"][3]["rain_mm"] == 135.0
    # switching scenario refreshes at once, without waiting 15 minutes
    assert svc.get(session, farm(session), demo_mode=True, scenario="normal")["daily"][3]["rain_mm"] == 1.0


def test_demo_mode_off_ignores_scenario(session):
    out = w.WeatherService(fetch=lambda *_: open_meteo_raw(), now=Clock()).get(
        session, farm(session), demo_mode=False, scenario="forecast_flood")
    assert out["source"] == "open-meteo"


def test_snapshots_are_stored(session):
    w.WeatherService(fetch=boom, now=Clock()).get(session, farm(session), demo_mode=False, scenario=None)
    assert len(session.exec(__import__("sqlmodel").select(WeatherSnapshot)).all()) == 1
