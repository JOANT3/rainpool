from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends
from sqlmodel import Session, col, select

from ..db import get_session
from ..models import Payout
from .events import payout_dict

router = APIRouter(tags=["payouts"])


@router.get("/payouts")
def list_payouts(farm_id: Optional[str] = None, session: Session = Depends(get_session)) -> dict[str, Any]:
    q = select(Payout)
    if farm_id:
        q = q.where(Payout.farm_id == farm_id)
    rows = session.exec(q.order_by(col(Payout.created_at).desc())).all()
    return {"farm_id": farm_id, "payouts": [payout_dict(p) for p in rows],
            "total_inr": sum(p.amount_inr for p in rows)}
