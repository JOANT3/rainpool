"""Payout flow: gather the facts from the database, let the pure policy engine
decide, then hash the event and record the payout.

With a chain configured (ORACLE_PRIVATE_KEY + deployed contract) the payout
is the RainPool contract's submitVerifiedEvent. Without one it is a clearly
labelled simulated transfer.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from ..models import Device, Event, Payout, Policy, Reading, WeatherSnapshot
from . import chain as chain_svc
from . import hashing, policy_engine

PAID_STATUSES = ("paid", "simulated")
log = logging.getLogger("rainpool.payouts")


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


# Contract refusals that can never succeed later for this event.
FINAL_CONTRACT_REASONS = ("already paid", "outside period", "coverage exceeded", "inactive")


def _reject(decision: policy_engine.Decision, reason: str, final: bool) -> PayoutRejected:
    decision.eligible = False
    decision.amount_inr = 0.0
    decision.final = final
    decision.reasons.insert(0, reason)
    return PayoutRejected(decision)


def execute(session: Session, event: Event, *, inr_per_token: float,
            chain: Optional[chain_svc.ChainClient] = None) -> tuple[Payout, policy_engine.Decision]:
    """Policy rules decide; then the contract pays (or, with no chain configured, a simulated transfer).

    Raises PayoutRejected (rules or contract said no) or chain_svc.ChainUnavailable.
    """
    decision, facts = decide(session, event)
    if not decision.eligible:
        if decision.final and event.payout_status not in PAID_STATUSES:
            event.payout_status = "rejected"
            session.add(event)
            session.commit()
        raise PayoutRejected(decision)

    # Hash exactly what the rules saw. Nothing is written to the event until the transfer succeeds.
    window = facts.window
    hash_inputs = {**window, "weather_snapshot_id": facts.weather.id if facts.weather else None}
    prev_tier = event.tier
    event.tier = decision.tier
    ev_hash = hashing.event_hash(event, window, facts.readings, facts.weather)
    event.tier = prev_tier

    if chain is not None:
        cid = chain_svc.chain_event_id(event.event_id, event.started_at)
        try:
            tx = chain.submit(facts.policy_row.policy_id, cid, decision.tier, ev_hash)
        except chain_svc.ContractRejected as exc:
            final = any(r in exc.reason for r in FINAL_CONTRACT_REASONS)
            if final:
                event.payout_status = "rejected"
                session.add(event)
                session.commit()
            raise _reject(decision, f"No payout: the contract refused it ({exc.reason}).", final)
        payout = Payout(
            event_id=event.event_id, policy_id=facts.policy_row.policy_id, farm_id=event.farm_id,
            tier=decision.tier, amount_inr=decision.amount_inr,
            amount_token=chain_svc.wei_to_eth(tx.amount_wei), status="paid", tx_hash=tx.tx_hash,
            chain_event_id=tx.chain_event_id, block_number=tx.block_number, network=tx.network,
        )
    else:
        payout = Payout(
            event_id=event.event_id, policy_id=facts.policy_row.policy_id, farm_id=event.farm_id,
            tier=decision.tier, amount_inr=decision.amount_inr,
            amount_token=demo_token_amount(decision.amount_inr, inr_per_token),
            status="simulated", tx_hash=simulated_tx(event.event_id, ev_hash),
        )

    event.tier = decision.tier
    event.hash_inputs = hash_inputs
    event.event_hash = ev_hash
    event.payout_status = "paid"
    event.tx_hash = payout.tx_hash
    session.add(payout)
    session.add(event)
    try:
        session.commit()
    except IntegrityError:  # a concurrent request recorded this event first
        session.rollback()
        if chain is not None:
            log.error("event %s paid on-chain (%s) but the payout row already existed", event.event_id, payout.tx_hash)
        raise _reject(decision, f"No payout: event {event.event_id} has already been paid.", True)
    session.refresh(payout)
    return payout, decision


def integrity(session: Session, event: Event, chain: Optional[chain_svc.ChainClient] = None) -> dict[str, Any]:
    """Recompute the hash from the stored rows and compare with the stored and on-chain hashes (spec 9)."""
    base = {"event_id": event.event_id, "stored_hash": event.event_hash, "recomputed_hash": None,
            "onchain_hash": None, "matches_stored": None, "matches_onchain": None}
    if not event.event_hash:
        return {**base, "status": "not_hashed", "detail": "The event is hashed when it is paid."}
    hi = event.hash_inputs or {}
    readings = readings_between(session, hi.get("device_id"), hi.get("first_seq", 0), hi.get("last_seq"))
    weather = session.get(WeatherSnapshot, hi["weather_snapshot_id"]) if hi.get("weather_snapshot_id") else None
    window = {k: hi.get(k) for k in ("device_id", "first_seq", "last_seq")}
    recomputed = hashing.event_hash(event, window, readings, weather)
    ok = recomputed == event.event_hash
    out = {**base, "recomputed_hash": recomputed, "matches_stored": ok}
    notes = ["The stored hash matches the data." if ok else
             "The data no longer matches the stored hash: the event or its readings changed."]

    payout = session.exec(select(Payout).where(Payout.event_id == event.event_id)).first()
    if payout is None or payout.status == "simulated" or not payout.chain_event_id:
        notes.append("This payout was simulated, so there is no on-chain record.")
    elif chain is None:
        notes.append("The chain is not configured here, so the on-chain hash was not read.")
    else:
        try:
            onchain = chain.onchain_hash(payout.chain_event_id)
            out["onchain_hash"] = onchain
            out["matches_onchain"] = onchain == recomputed
            notes.append("The on-chain hash matches." if out["matches_onchain"] else
                         "The on-chain hash does not match the data.")
        except chain_svc.ChainError as exc:
            notes.append(f"The chain could not be read ({exc}).")
    status_ok = ok and out["matches_onchain"] in (True, None)
    return {**out, "status": "ok" if status_ok else "mismatch", "detail": " ".join(notes)}
