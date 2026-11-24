from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlmodel import Session, col, select

from ..db import get_session
from ..models import Device, Farm, Policy, Reading
from ..schemas import DeviceOut, FarmOut, ReadingOut, ReadingsOut

router = APIRouter(prefix="/farms", tags=["farms"])


def _farm_or_404(session: Session, farm_id: str) -> Farm:
    farm = session.get(Farm, farm_id)
    if farm is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown farm {farm_id}")
    return farm


def _own_devices(session: Session, farm_id: str) -> list[Device]:
    return list(session.exec(select(Device).where(Device.farm_id == farm_id).order_by(Device.id)))


@router.get("/{farm_id}", response_model=FarmOut)
def get_farm(farm_id: str, session: Session = Depends(get_session)) -> FarmOut:
    farm = _farm_or_404(session, farm_id)
    devices = _own_devices(session, farm_id)
    own_ids = [d.id for d in devices if not d.is_neighbour]
    latest = None
    if own_ids:
        latest = session.exec(
            select(Reading)
            .where(col(Reading.device_id).in_(own_ids))
            .order_by(col(Reading.ts).desc(), col(Reading.seq).desc())
            .limit(1)
        ).first()
    policy = session.exec(select(Policy).where(Policy.farm_id == farm_id)).first()
    return FarmOut(
        **farm.model_dump(exclude={"created_at"}),
        policy_id=policy.policy_id if policy else None,
        coverage_inr=policy.data.get("coverage_inr") if policy else None,
        devices=[DeviceOut.model_validate(d) for d in devices],
        latest_reading=ReadingOut.model_validate(latest) if latest else None,
    )


@router.get("/{farm_id}/readings", response_model=ReadingsOut)
def get_readings(
    farm_id: str,
    hours: int = Query(24, ge=1, le=720),
    session: Session = Depends(get_session),
) -> ReadingsOut:
    _farm_or_404(session, farm_id)
    cutoff = int(time.time()) - hours * 3600
    own_ids = [d.id for d in _own_devices(session, farm_id) if not d.is_neighbour]
    rows = list(
        session.exec(
            select(Reading)
            .where(col(Reading.device_id).in_(own_ids), Reading.ts >= cutoff)
            .order_by(col(Reading.ts), col(Reading.seq))
        )
    )
    return ReadingsOut(
        farm_id=farm_id,
        hours=hours,
        count=len(rows),
        readings=[ReadingOut.model_validate(r) for r in rows],
    )
