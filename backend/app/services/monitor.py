"""Monitoring cycle (spec 5.3): verify the latest readings, update sensor trust,
and open, update or close candidate events.

Runs after each reading from a farm node and on a timer (so an offline node is
noticed). Safe to run repeatedly: trust only changes once per new reading, and
verified or anomaly events are final.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any, Optional

from sqlmodel import Session, col, select

from ..config import Settings
from ..ml import anomaly
from ..models import Device, Event, Farm, Policy, Reading, utcnow
from . import risk_engine, satellite_sim
from . import verification as v

log = logging.getLogger("rainpool.monitor")

HISTORY = 60  # readings of the farm node used for plausibility and the model
_lock = threading.Lock()  # the scheduler thread and request handlers share the DB


def build_inputs(farm: Farm, reading: Reading, weather: dict[str, Any], sat) -> risk_engine.RiskInputs:
    daily = weather["daily"]
    return risk_engine.RiskInputs(
        rain_24h_mm=reading.rain_mm_24h,
        water_level_cm=reading.water_level_cm,
        soil_moisture_pct=reading.soil_moisture_pct,
        temp_c=reading.temp_c,
        forecast_rain_72h_mm=sum(d["rain_mm"] for d in daily[:3]),
        forecast_rain_7d_mm=sum(d["rain_mm"] for d in daily[:7]),
        # A wet sensor reading overrides the weather history.
        days_since_rain=0 if reading.rain_mm_24h > risk_engine.RAIN_DAY_MM else weather["days_since_rain_gt2mm"],
        crop=farm.crop,
        stage=farm.stage,
        observed_weather_rain_24h_mm=weather["observed_rain_24h_mm"],
        ndvi=sat.ndvi,
        ndvi_baseline=sat.ndvi_baseline,
        flooded_fraction=sat.flooded_fraction,
    )


def _dt(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc)


def demo_speed(settings: Settings, demo: dict[str, Any]) -> float:
    return float(demo.get("speed", 1.0)) if settings.demo_mode else 1.0


def _latest(session: Session, device_id: str, n: int) -> list[Reading]:
    rows = session.exec(
        select(Reading).where(Reading.device_id == device_id)
        .order_by(col(Reading.ts).desc(), col(Reading.seq).desc()).limit(n)
    ).all()
    return list(reversed(rows))


def _next_event_id(session: Session) -> str:
    n = len(session.exec(select(Event.event_id)).all())
    return f"EVT-{n + 1:04d}"


def run_cycle(
    session: Session,
    farm: Farm,
    *,
    settings: Settings,
    demo: dict[str, Any],
    weather_service,
    model: Optional[anomaly.AnomalyModel] = None,
    now_ts: Optional[int] = None,
) -> dict[str, Any]:
    with _lock:
        return _run_cycle(session, farm, settings=settings, demo=demo, weather_service=weather_service,
                          model=model or anomaly.load_model(),
                          now_ts=int(time.time()) if now_ts is None else now_ts)


def _run_cycle(session, farm, *, settings, demo, weather_service, model, now_ts) -> dict[str, Any]:
    speed = demo_speed(settings, demo)
    policy_row = session.exec(select(Policy).where(Policy.farm_id == farm.id)).first()
    policy = policy_row.data if policy_row else None
    devices = list(session.exec(select(Device).where(Device.farm_id == farm.id).order_by(Device.id)))
    node = next((d for d in devices if not d.is_neighbour), None)
    neighbours = [d for d in devices if d.is_neighbour]

    readings = _latest(session, node.id, HISTORY) if node else []
    latest = readings[-1] if readings else None
    online = v.is_online(latest.ts if latest else None, now_ts, speed)
    weather = weather_service.get(session, farm, demo_mode=settings.demo_mode, scenario=demo.get("name"))

    # --- checks --------------------------------------------------------------
    checks: list[v.Check] = []
    age_sim_s = None if latest is None else max(0, (now_ts - latest.ts) * speed)
    if online:
        checks.append(v.Check("sensor_online", v.PASS, f"Last reading {age_sim_s / 60:.0f} min ago."))
    else:
        checks.append(v.Check("sensor_online", v.NA, "No readings yet." if latest is None else
                              f"Offline: last reading {age_sim_s / 60:.0f} min ago."))

    others: dict[str, Optional[float]] = {"weather": weather["observed_rain_24h_mm"]}
    for nb in neighbours:
        nb_last = _latest(session, nb.id, 1)
        if nb_last and v.is_online(nb_last[0].ts, now_ts, speed):
            others[nb.id] = nb_last[0].rain_mm_24h
    checks.append(v.cross_source_check(latest.rain_mm_24h if (online and latest) else None, others))

    if online:
        checks += v.plausibility_checks(readings, speed)
        if len(readings) >= 2:
            flagged, score, oor = model.is_anomaly(anomaly.features(readings[-2], readings[-1], speed))
            checks.append(v.anomaly_check(flagged, score, model.threshold, oor))
        else:
            checks.append(v.anomaly_check(None, None, None))
    else:
        checks.append(v.Check("plausibility", v.NA, "Sensor offline."))
        checks.append(v.Check("anomaly_model", v.NA, "Sensor offline."))
    failed = any(c.status == v.FAIL for c in checks)
    cross_ok = any(c.name == "cross_source" and c.status == v.PASS for c in checks)
    # For trust, a windowed plausibility failure only counts if the newest reading caused it,
    # so one bad reading is not charged again on every clean reading after it.
    new_failure = any(c.status == v.FAIL and c.name in ("cross_source", "anomaly_model") for c in checks)
    if online and not new_failure and len(readings) >= 2:
        before = {c.name: c.status for c in v.plausibility_checks(readings[:-1], speed)}
        new_failure = any(c.status == v.FAIL and before.get(c.name) != v.FAIL for c in checks
                          if c.name in before)
    elif online and len(readings) == 1:
        new_failure = failed

    # --- trust (7.4): once per new reading, and once per dropout ------------------
    if node:
        if online and latest and latest.seq > node.last_checked_seq:
            node.trust = v.update_trust(node.trust, disagreed=new_failure, agreed=cross_ok and not failed)
            node.last_checked_seq = latest.seq
        if online:
            node.offline_since = None
        elif latest is not None and node.offline_since is None:
            node.offline_since = now_ts
            node.trust = round(max(0.0, node.trust + v.TRUST_DROPOUT), 3)
        session.add(node)

    # --- candidate events ---------------------------------------------------------
    events_out = []
    if policy:
        sat = satellite_sim.snapshot(farm.id, farm.crop, latest)
        days_dry = weather["days_since_rain_gt2mm"]
        if online and latest and latest.rain_mm_24h > risk_engine.RAIN_DAY_MM:
            days_dry = 0
        fcst7 = sum(d["rain_mm"] for d in weather["daily"][:7])
        f, d = policy["flood"], policy["drought"]
        if online and latest:
            claims = {
                "flood": latest.rain_mm_24h >= f["rain_24h_mm"] or latest.water_level_cm >= f["water_level_cm"],
                "drought": latest.soil_moisture_pct < d["soil_moisture_pct_below"] and days_dry >= d["dry_days"],
            }
        else:  # offline fallback: weather only
            obs = weather["observed_rain_24h_mm"] or 0.0
            claims = {"flood": obs >= f["rain_24h_mm"], "drought": weather["days_since_rain_gt2mm"] >= d["dry_days"]}

        risk = risk_engine.assess(build_inputs(farm, latest, weather, sat)) if latest else None
        for etype in ("flood", "drought"):
            ev = session.exec(
                select(Event).where(Event.farm_id == farm.id, Event.type == etype, Event.ended_at == None)  # noqa: E711
            ).first()
            if not claims[etype]:
                if ev and online:
                    ev.ended_at = _dt(now_ts)
                    ev.last_seq = latest.seq
                    ev.updated_at = utcnow()
                    session.add(ev)
                    events_out.append(ev.event_id)
                continue
            if ev is None:
                ev = Event(event_id=_next_event_id(session), farm_id=farm.id, type=etype, started_at=_dt(now_ts),
                           first_seq=latest.seq if latest else 0, time_scale=speed)
                session.add(ev)
                session.flush()
            if ev.verification_status == "verified" and ev.payout_status != "paid" and failed:
                # A verified event is not immune: a later bad reading (e.g. a fake spike that would
                # lift the tier) turns it into an anomaly until it is paid.
                ev.verification_status = "anomaly"
                ev.reasons = ["Sensor Anomaly after verification: " + c.detail for c in checks if c.status == v.FAIL]
                ev.checks = [c.to_dict() for c in checks]
                ev.updated_at = utcnow()
                session.add(ev)
            elif ev.verification_status not in ("verified", "anomaly"):  # anomaly is final; verified holds
                evidence = v.event_evidence(
                    etype, policy, online=online,
                    rain_24h_mm=latest.rain_mm_24h if latest else None,
                    water_level_cm=latest.water_level_cm if latest else None,
                    soil_moisture_pct=latest.soil_moisture_pct if latest else None,
                    weather_rain_24h_mm=weather["observed_rain_24h_mm"],
                    forecast_rain_7d_mm=fcst7,
                    days_since_rain=days_dry,
                    flooded_fraction=sat.flooded_fraction if latest else None,
                    ndvi=sat.ndvi if latest else None,
                    ndvi_baseline=sat.ndvi_baseline if latest else None,
                )
                conf = v.confidence(evidence, node.trust if node else v.TRUST_START, online=online)
                status, reasons, review = v.decide(online=online, checks=checks, confidence_value=conf,
                                                   min_confidence=policy["min_confidence"])
                ev.evidence = evidence
                ev.confidence = conf
                ev.verification_status = status
                ev.reasons = reasons
                ev.checks = [c.to_dict() for c in checks]
                ev.manual_review = review
                ev.confidence_reduced = not online
                if risk:
                    ev.risk_score = risk.flood if etype == "flood" else risk.drought
                ev.updated_at = utcnow()
                session.add(ev)
            events_out.append(ev.event_id)

    session.commit()
    return {
        "farm_id": farm.id,
        "online": online,
        "last_reading_age_sim_s": age_sim_s,
        "speed": speed,
        "device_id": node.id if node else None,
        "trust": node.trust if node else None,
        "checks": [c.to_dict() for c in checks],
        "events": events_out,
        "weather_source": weather["source"],
    }


def run_all(engine, settings: Settings, get_demo, weather_service) -> None:
    """Scheduler job: one cycle for every farm. Never raises."""
    try:
        with Session(engine) as s:
            for farm in s.exec(select(Farm)).all():
                run_cycle(s, farm, settings=settings, demo=get_demo(), weather_service=weather_service)
    except Exception:  # keep the scheduler alive
        log.exception("monitor cycle failed")
