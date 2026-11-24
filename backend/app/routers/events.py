"""Events and live verification status.

GET /farms/{id}/events        events list (spec 5.2), newest first
GET /farms/{id}/verification  the current verification checklist and sensor trust

/events/{id}, payouts and integrity come in Phase 4.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel import Session, col, select

from ..db import get_session
from ..models import Event, Farm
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
