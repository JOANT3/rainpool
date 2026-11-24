"""Events and live verification status.

GET /farms/{id}/events        events list (spec 5.2), newest first
GET /farms/{id}/verification  the current verification checklist and sensor trust

GET  /events/{id}                  event detail plus the current policy check
POST /events/{id}/payout           policy check, then a (simulated) payout
GET  /events/{id}/verify-integrity recompute the event hash and compare
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel import Session, col, select

from ..db import get_session
from ..models import Event, Farm, Payout
from ..services import payouts as payouts_svc
from ..services.chain import ChainUnavailable
from ..services.monitor import run_cycle

router = APIRouter(tags=["events"])

STATUS_TEXT = {
    "verified": "Verified",
    "anomaly": "Sensor Anomaly",
    "insufficient_data": "Insufficient data",
}


def event_dict(e: Event) -> dict[str, Any]:
    return {
        "event_id": e.event_id,
        "farm_id": e.farm_id,
        "type": e.type,
        "started_at": e.started_at.isoformat(),
        "ended_at": e.ended_at.isoformat() if e.ended_at else None,
        "tier": e.tier,
        "risk_score": e.risk_score,
        "evidence": e.evidence,
        "confidence": e.confidence,
        "confidence_reduced": e.confidence_reduced,
        "verification_status": e.verification_status,
        "status_text": STATUS_TEXT.get(e.verification_status, e.verification_status),
        "manual_review": e.manual_review,
        "reasons": e.reasons,
        "checks": e.checks,
        "payout_status": e.payout_status,
        "event_hash": e.event_hash,
        "tx_hash": e.tx_hash,
    }


def _farm(session: Session, farm_id: str) -> Farm:
    farm = session.get(Farm, farm_id)
    if farm is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown farm {farm_id}")
    return farm


@router.get("/farms/{farm_id}/events")
def list_events(farm_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    _farm(session, farm_id)
    rows = session.exec(
        select(Event).where(Event.farm_id == farm_id).order_by(col(Event.started_at).desc(), col(Event.event_id).desc())
    ).all()
    return {"farm_id": farm_id, "events": [event_dict(e) for e in rows]}


@router.get("/farms/{farm_id}/verification")
def get_verification(farm_id: str, request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    farm = _farm(session, farm_id)
    return run_cycle(session, farm, settings=request.app.state.settings, demo=request.app.state.demo,
                     weather_service=request.app.state.weather, now_ts=int(request.app.state.clock()))


# --- Phase 4: event detail, payout, integrity --------------------------------

def _event(session: Session, event_id: str) -> Event:
    ev = session.get(Event, event_id)
    if ev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown event {event_id}")
    return ev


def payout_dict(p: Payout) -> dict[str, Any]:
    return {
        "event_id": p.event_id, "policy_id": p.policy_id, "farm_id": p.farm_id, "tier": p.tier,
        "amount_inr": p.amount_inr, "amount_token": p.amount_token, "token": "demo ETH",
        "status": p.status, "simulated": p.status == "simulated", "tx_hash": p.tx_hash,
        "chain_event_id": p.chain_event_id, "block_number": p.block_number, "network": p.network,
        "created_at": p.created_at.isoformat(),
    }


@router.get("/events/{event_id}")
def get_event(event_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Event detail with evidence, checks, hash, and what the policy rules say right now."""
    ev = _event(session, event_id)
    decision, _ = payouts_svc.decide(session, ev)
    payout = session.exec(select(Payout).where(Payout.event_id == event_id)).first()
    return {**event_dict(ev), "policy_check": decision.to_dict(),
            "payout": payout_dict(payout) if payout else None}


@router.post("/events/{event_id}/payout", status_code=status.HTTP_201_CREATED)
def post_payout(event_id: str, request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    """Run the policy check and, if every rule passes, pay. Phase 4: the transfer is simulated."""
    ev = _event(session, event_id)
    try:
        payout, decision = payouts_svc.execute(
            session, ev, inr_per_token=request.app.state.settings.inr_per_demo_token, chain=request.app.state.chain)
    except ChainUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            {"message": "The chain could not be reached; nothing was paid. Try again.",
                             "error": str(exc)})
    except payouts_svc.PayoutRejected as rej:
        raise HTTPException(status.HTTP_409_CONFLICT, {
            "message": "No payout", "event_id": event_id, "payout_status": ev.payout_status,
            "decision": rej.decision.to_dict(),
        })
    how = "Simulated payout" if payout.status == "simulated" else "On-chain payout"
    return {"event": event_dict(ev), "decision": decision.to_dict(), "payout": payout_dict(payout),
            "notice": f"{how} in demo currency. Demo only. Real deployment requires licensed insurer partners."}


@router.get("/events/{event_id}/verify-integrity")
def verify_integrity(event_id: str, request: Request, session: Session = Depends(get_session)) -> dict[str, Any]:
    return payouts_svc.integrity(session, _event(session, event_id), chain=request.app.state.chain)
