"""Demo scenario switch (spec section 11). Only available in DEMO_MODE.

The simulator polls GET /demo/scenario and follows it, so the Demo page can
switch scenarios with no hardware. /demo/reset comes in a later phase.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from ..scenarios import load_scenarios

router = APIRouter(prefix="/demo", tags=["demo"])


class ScenarioIn(BaseModel):
    name: str
    speed: float = Field(1.0, gt=0, le=3600)


def _require_demo(request: Request) -> None:
    if not request.app.state.settings.demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "demo endpoints need DEMO_MODE=true")


@router.get("/scenario")
def get_scenario(request: Request) -> dict:
    _require_demo(request)
    scenarios = load_scenarios()
    return {
        **request.app.state.demo,
        "available": {k: v.get("description", "") for k, v in scenarios.items()},
    }


@router.post("/scenario")
def set_scenario(body: ScenarioIn, request: Request) -> dict:
    _require_demo(request)
    if body.name not in load_scenarios():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"unknown scenario {body.name!r}")
    request.app.state.demo = {"name": body.name, "speed": body.speed}
    return request.app.state.demo
