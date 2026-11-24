"""Payout flow: gather the facts from the database, let the pure policy engine
decide, then hash the event and record the payout.

Phase 4: the transfer is simulated (no chain call). Phase 5 replaces
`simulated_tx` with the RainPool contract's `submitVerifiedEvent`.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from ..models import Device, Event, Payout, Policy, Reading, WeatherSnapshot
from . import hashing, policy_engine

PAID_STATUSES = ("paid", "simulated")


@dataclass
class Facts:
    policy_row: Policy
    readings: list[Reading]
    window: dict[str, Any]
    weather: Optional[WeatherSnapshot]
    paid_event_ids: list[str]
    season_count: int
    season_paid_inr: float


def _farm_node(session: Session, farm_id: str) -> Optional[Device]:
    return session.exec(
        select(Device).where(Device.farm_id == farm_id, Device.is_neighbour == False).order_by(Device.id)  # noqa: E712
    ).first()


def readings_between(session: Session, device_id: str, first_seq: int, last_seq: Optional[int]) -> list[Reading]:
    q = select(Reading).where(Reading.device_id == device_id, Reading.seq >= first_seq)
    if last_seq is not None:
        q = q.where(Reading.seq <= last_seq)
    return list(session.exec(q.order_by(col(Reading.seq))))


def gather(session: Session, event: Event) -> Facts:
    policy_row = session.exec(select(Policy).where(Policy.farm_id == event.farm_id)).first()
    node = _farm_node(session, event.farm_id)
    readings = readings_between(session, node.id, event.first_seq, event.last_seq) if node else []
    weather = session.exec(
        select(WeatherSnapshot).where(WeatherSnapshot.farm_id == event.farm_id)
        .order_by(col(WeatherSnapshot.fetched_at).desc()).limit(1)
    ).first()
    paid = session.exec(
        select(Payout).where(Payout.policy_id == policy_row.policy_id, col(Payout.status).in_(PAID_STATUSES))
    ).all()
    return Facts(
        policy_row=policy_row,
        readings=readings,
        window={
            "device_id": node.id if node else None,
            "first_seq": event.first_seq,
            "last_seq": readings[-1].seq if readings else event.last_seq,
        },
        weather=weather,
        paid_event_ids=[p.event_id for p in paid],
        season_count=len(paid),
        season_paid_inr=sum(p.amount_inr for p in paid),
    )


def decide(session: Session, event: Event) -> tuple[policy_engine.Decision, Facts]:
    facts = gather(session, event)
    days = (facts.weather.forecast or {}).get("days_since_rain_gt2mm") if facts.weather else None
    if days is not None and facts.readings and facts.readings[-1].rain_mm_24h > 2.0:
        days = 0  # a wet sensor reading overrides the weather history
    decision = policy_engine.evaluate(
        facts.policy_row.data,
        facts.readings,
        event,
        time_scale=event.time_scale,
        days_since_rain=days,
        paid_event_ids=facts.paid_event_ids,
        season_payout_count=facts.season_count,
        season_paid_inr=facts.season_paid_inr,
    )
    return decision, facts


def demo_token_amount(amount_inr: float, inr_per_token: float) -> str:
    """Demo currency only. Fixed rate, rounded down to 6 places."""
    return str((Decimal(str(amount_inr)) / Decimal(str(inr_per_token))).quantize(Decimal("0.000001"), ROUND_DOWN))


def simulated_tx(event_id: str, event_hash: str) -> str:
    return "0x" + hashlib.sha256(f"simulated:{event_id}:{event_hash}".encode()).hexdigest()


class PayoutRejected(Exception):
    def __init__(self, decision: policy_engine.Decision):
        self.decision = decision


def execute(session: Session, event: Event, *, inr_per_token: float) -> tuple[Payout, policy_engine.Decision]:
    decision, facts = decide(session, event)
    if not decision.eligible:
        if decision.final and event.payout_status not in PAID_STATUSES:
            event.payout_status = "rejected"
            session.add(event)
            session.commit()
        raise PayoutRejected(decision)

    # Freeze what the hash covers, so /verify-integrity can recompute it from the same data.
    event.tier = decision.tier
    window = facts.window
    event.hash_inputs = {**window, "weather_snapshot_id": facts.weather.id if facts.weather else None}
    event.event_hash = hashing.event_hash(event, window, facts.readings, facts.weather)
    tx = simulated_tx(event.event_id, event.event_hash)
    payout = Payout(
        event_id=event.event_id,
        policy_id=facts.policy_row.policy_id,
        farm_id=event.farm_id,
        tier=decision.tier,
        amount_inr=decision.amount_inr,
        amount_token=demo_token_amount(decision.amount_inr, inr_per_token),
        status="simulated",
        tx_hash=tx,
    )
    event.payout_status = "paid"
    event.tx_hash = tx
    session.add(payout)
    session.add(event)
    try:
        session.commit()
    except IntegrityError:  # a concurrent request paid this event first
        session.rollback()
        decision.eligible = False
        decision.reasons.insert(0, f"No payout: event {event.event_id} has already been paid.")
        raise PayoutRejected(decision)
    session.refresh(payout)
    return payout, decision


def integrity(session: Session, event: Event) -> dict[str, Any]:
    """Recompute the hash from the stored rows and compare (spec section 9)."""
    if not event.event_hash:
        return {"event_id": event.event_id, "status": "not_hashed", "stored_hash": None, "recomputed_hash": None,
                "onchain_hash": None, "matches_stored": None, "matches_onchain": None,
                "detail": "The event is hashed when it is paid."}
    hi = event.hash_inputs or {}
    readings = readings_between(session, hi.get("device_id"), hi.get("first_seq", 0), hi.get("last_seq"))
    weather = session.get(WeatherSnapshot, hi["weather_snapshot_id"]) if hi.get("weather_snapshot_id") else None
    window = {k: hi.get(k) for k in ("device_id", "first_seq", "last_seq")}
    recomputed = hashing.event_hash(event, window, readings, weather)
    ok = recomputed == event.event_hash
    return {
        "event_id": event.event_id,
        "status": "ok" if ok else "mismatch",
        "stored_hash": event.event_hash,
        "recomputed_hash": recomputed,
        "onchain_hash": None,
        "matches_stored": ok,
        "matches_onchain": None,
        "detail": ("The stored hash matches the data. " if ok else
                   "The data no longer matches the stored hash: the event or its readings changed. ")
        + "The payout was simulated, so there is no on-chain record yet (Phase 5).",
    }
