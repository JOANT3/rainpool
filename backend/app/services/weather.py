"""Weather for a farm: Open-Meteo (no key) with a cached fallback.

Order of sources:
1. DEMO_MODE and the active scenario defines `weather` -> scenario values (repeatable demo).
2. Open-Meteo live forecast (past 21 days + 7 forecast days).
3. The last good Open-Meteo snapshot in the database ("cache").
4. The bundled fallback JSON ("fallback").

A snapshot is reused for 15 minutes (spec 5.3) unless the scenario changes.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlmodel import Session, col, select

from ..models import Farm, WeatherSnapshot
from ..scenarios import load_scenarios

log = logging.getLogger("rainpool.weather")

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
PAST_DAYS = 21
FORECAST_DAYS = 7
REFRESH = timedelta(minutes=15)
RAIN_DAY_MM = 2.0
FALLBACK_FILE = Path(__file__).with_name("weather_fallback.json")

Fetcher = Callable[[float, float], dict[str, Any]]


def fetch_open_meteo(lat: float, lon: float) -> dict[str, Any]:
    import requests

    resp = requests.get(
        OPEN_METEO_URL,
        params={
            "latitude": lat,
            "longitude": lon,
            "daily": "precipitation_sum,temperature_2m_max",
            "past_days": PAST_DAYS,
            "forecast_days": FORECAST_DAYS,
            "timezone": "auto",
        },
        timeout=6,
    )
    resp.raise_for_status()
    return resp.json()


def days_since_rain(past_daily_rain_mm: list[float]) -> int:
    """Count trailing days (oldest -> yesterday) with rain <= 2 mm."""
    n = 0
    for mm in reversed(past_daily_rain_mm):
        if mm > RAIN_DAY_MM:
            break
        n += 1
    return n


def _days(start: date, rain: list[float], tmax: list[float]) -> list[dict[str, Any]]:
    return [
        {"date": (start + timedelta(days=i)).isoformat(), "rain_mm": float(r), "temp_max_c": float(t)}
        for i, (r, t) in enumerate(zip(rain, tmax))
    ]


def parse_open_meteo(raw: dict[str, Any]) -> dict[str, Any]:
    daily = raw["daily"]
    times = daily["time"]
    rain = [float(x or 0.0) for x in daily["precipitation_sum"]]
    tmax = [float(x) if x is not None else 30.0 for x in daily["temperature_2m_max"]]
    if len(times) < PAST_DAYS + FORECAST_DAYS:
        raise ValueError(f"expected {PAST_DAYS + FORECAST_DAYS} daily values, got {len(times)}")
    past = rain[:PAST_DAYS]
    return {
        "observed_rain_24h_mm": past[-1],
        "days_since_rain_gt2mm": days_since_rain(past),
        "daily": _days(date.fromisoformat(times[PAST_DAYS]), rain[PAST_DAYS:], tmax[PAST_DAYS:]),
    }


def from_fallback(today: date, path: Path = FALLBACK_FILE) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    past = data["past_daily_rain_mm"]
    return {
        "observed_rain_24h_mm": past[-1],
        "days_since_rain_gt2mm": days_since_rain(past),
        "daily": _days(today, data["daily_rain_mm"], data["daily_temp_max_c"]),
    }


def from_scenario(weather: dict[str, Any], today: date) -> dict[str, Any]:
    return {
        "observed_rain_24h_mm": float(weather["observed_rain_24h_mm"]),
        "days_since_rain_gt2mm": int(weather["days_since_rain_gt2mm"]),
        "daily": _days(today, weather["daily_rain_mm"], weather["daily_temp_max_c"]),
    }


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class WeatherService:
    def __init__(self, fetch: Optional[Fetcher] = None, now: Callable[[], datetime] | None = None):
        self.fetch = fetch or fetch_open_meteo
        self.now = now or (lambda: datetime.now(timezone.utc))

    def get(self, session: Session, farm: Farm, *, demo_mode: bool, scenario: Optional[str]) -> dict[str, Any]:
        """Return weather for the farm, refreshing at most every 15 minutes."""
        scen_weather = None
        if demo_mode and scenario:
            scen_weather = load_scenarios().get(scenario, {}).get("weather")
        key = f"scenario:{scenario}" if scen_weather else "live"

        latest = session.exec(
            select(WeatherSnapshot)
            .where(WeatherSnapshot.farm_id == farm.id)
            .order_by(col(WeatherSnapshot.fetched_at).desc())
            .limit(1)
        ).first()
        if latest and latest.forecast.get("key") == key and self.now() - _aware(latest.fetched_at) < REFRESH:
            return self._out(latest)
        return self._out(self.refresh(session, farm, key, scen_weather))

    def refresh(self, session: Session, farm: Farm, key: str, scen_weather: Optional[dict]) -> WeatherSnapshot:
        today = self.now().date()
        note = None
        if scen_weather:
            data, source = from_scenario(scen_weather, today), "demo scenario"
        else:
            try:
                data, source = parse_open_meteo(self.fetch(farm.lat, farm.lon)), "open-meteo"
            except Exception as exc:  # network, HTTP or format error -> fall back
                log.warning("Open-Meteo unavailable (%s); using cached weather", exc)
                note = f"Open-Meteo unavailable: {type(exc).__name__}"
                cached = session.exec(
                    select(WeatherSnapshot)
                    .where(WeatherSnapshot.farm_id == farm.id, WeatherSnapshot.source == "open-meteo")
                    .order_by(col(WeatherSnapshot.fetched_at).desc())
                    .limit(1)
                ).first()
                if cached:
                    data, source = dict(cached.forecast), "cache"
                    data["cached_from"] = _aware(cached.fetched_at).isoformat()
                else:
                    data, source = from_fallback(today), "fallback"
        data = {**data, "key": key, "note": note}
        snap = WeatherSnapshot(
            farm_id=farm.id,
            fetched_at=self.now(),
            source=source,
            observed_rain_24h_mm=data.get("observed_rain_24h_mm"),
            forecast=data,
        )
        session.add(snap)
        session.commit()
        session.refresh(snap)
        return snap

    @staticmethod
    def _out(snap: WeatherSnapshot) -> dict[str, Any]:
        f = snap.forecast
        return {
            "source": snap.source,
            "simulated": snap.source in ("demo scenario", "fallback"),
            "fetched_at": _aware(snap.fetched_at).isoformat(),
            "cached_from": f.get("cached_from"),
            "note": f.get("note"),
            "observed_rain_24h_mm": f.get("observed_rain_24h_mm"),
            "days_since_rain_gt2mm": f.get("days_since_rain_gt2mm", 0),
            "daily": f.get("daily", []),
        }
