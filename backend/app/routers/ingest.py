"""POST /ingest: receive a signed sensor reading (section 4.1).

Check order: JSON object (400) -> schema (422) -> signature (401) ->
known device (404) -> clock skew > 10 min (422) -> reused/old seq (409).
"""
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlmodel import Session

from ..config import Settings
from ..db import get_session, get_settings
from ..models import Device, Reading
from ..schemas import IngestAccepted, ReadingIn
from ..security import verify

router = APIRouter(tags=["ingest"])


@router.post("/ingest", status_code=status.HTTP_201_CREATED, response_model=IngestAccepted)
async def ingest(
    request: Request,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> IngestAccepted:
    try:
        raw = json.loads(await request.body())
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "body must be JSON")
    if not isinstance(raw, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "body must be a JSON object")

    try:
        reading = ReadingIn.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            json.loads(exc.json(include_url=False, include_input=False)),
        )

    # The signature covers the body exactly as the device sent it.
    device = session.get(Device, reading.device_id)
    if not verify(raw, settings.device_shared_secret):
        if device is not None:
            device.bad_sig_count += 1
            session.add(device)
            session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "bad signature")

    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown device {reading.device_id}")

    skew = abs(int(time.time()) - reading.ts)
    if skew > settings.max_clock_skew_s:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"timestamp is {skew} s off server time (limit {settings.max_clock_skew_s} s)",
        )

    if reading.seq <= device.last_seq:
        # last_seq is only revealed to correctly signed callers, so a node can resync.
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"message": "reused or old seq", "seq": reading.seq, "last_seq": device.last_seq},
        )

    row = Reading(farm_id=device.farm_id, **reading.model_dump(exclude={"sig"}))
    device.last_seq = reading.seq
    device.last_seen_ts = reading.ts
    session.add(row)
    session.add(device)
    session.commit()
    session.refresh(row)
    return IngestAccepted(reading_id=row.id, device_id=row.device_id, seq=row.seq)
