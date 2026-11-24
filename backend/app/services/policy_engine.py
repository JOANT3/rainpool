"""Policy engine (spec section 8). Pure functions: no ML, no network, no database.

Objective rules decide payouts. The risk score and the anomaly model never do.
Every decision carries its reasons so the UI can say why a payout did or did
not happen.

Thresholds come from the stored policy and are simulated placeholders, not
actuarially validated.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any, Iterable, Optional, Sequence

TIER_ORDER = ("moderate", "severe", "extreme")
DEFAULT_MAX_PAYOUTS_PER_SEASON = 2
# A gap longer than this (simulated) breaks a "condition held" run: the node was offline.
MAX_GAP_SIM_S = 10 * 60


@dataclass(frozen=True)
class RuleCheck:
    rule: str
    passed: bool
    detail: str


@dataclass
class Decision:
    eligible: bool
    tier: Optional[str]
    amount_inr: float
    reasons: list[str]
    checks: list[RuleCheck] = field(default_factory=list)
    final: bool = False  # True when the answer can never change (paid, or permanently rejected)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["checks"] = [asdict(c) for c in self.checks]
        return d


# --- individual rules ----------------------------------------------------------

def _as_date(x: date | datetime | str) -> date:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    return date.fromisoformat(str(x)[:10])


def is_active(policy: dict[str, Any], on: date | datetime | str) -> bool:
    d = _as_date(on)
    return _as_date(policy["active_from"]) <= d <= _as_date(policy["active_to"])


def flood_condition(policy: dict[str, Any], r) -> bool:
    f = policy["flood"]
    return r.rain_mm_24h >= f["rain_24h_mm"] and r.water_level_cm >= f["water_level_cm"]


def longest_run(readings: Sequence[Any], cond, time_scale: float) -> tuple[float, list[Any]]:
    """Longest run of consecutive readings where cond holds. Returns (hours held, readings in run).

    Hours are simulated: (ts difference) x time_scale. A gap over 10 simulated
    minutes (node offline) breaks the run, so a condition cannot be "held"
    across missing data.
    """
    best: list[Any] = []
    run: list[Any] = []
    for r in readings:
        if not cond(r):
            run = []
            continue
        if run and (r.ts - run[-1].ts) * time_scale > MAX_GAP_SIM_S:
            run = []
        run.append(r)
        if not best or _span(run, time_scale) > _span(best, time_scale):
            best = list(run)
    return _span(best, time_scale) / 3600, best


def _span(run: Sequence[Any], time_scale: float) -> float:
    return (run[-1].ts - run[0].ts) * time_scale if len(run) >= 2 else 0.0


def select_tier(policy: dict[str, Any], event_type: str, run: Sequence[Any]) -> tuple[Optional[str], str]:
    """Highest tier whose conditions hold at some reading in the qualifying run."""
    rules = policy.get("tier_rules", {}).get(event_type)
    if not rules:
        return "moderate", f"No tier rules for {event_type}; using the lowest tier (moderate)."
    best = None
    for tier in TIER_ORDER:
        cond = rules.get(tier)
        if cond and any(all(getattr(r, _field(k)) >= v for k, v in cond.items()) for r in run):
            best = tier
    if best is None:
        return None, "No tier's conditions held."
    shown = ", ".join(f"{k} >= {v}" for k, v in rules[best].items())
    return best, f"Tier {best}: {shown} held during the event."


def _field(rule_key: str) -> str:
    # policy keys -> reading attributes
    return {"rain_24h_mm": "rain_mm_24h", "water_level_cm": "water_level_cm"}.get(rule_key, rule_key)


# --- evaluate ---------------------------------------------------------------------

def evaluate(
    policy: dict[str, Any],
    readings_window: Sequence[Any],
    event: Any,
    *,
    time_scale: float = 1.0,
    days_since_rain: Optional[float] = None,
    paid_event_ids: Iterable[str] = (),
    season_payout_count: int = 0,
    season_paid_inr: float = 0.0,
) -> Decision:
    """Decide whether `event` pays under `policy`.

    readings_window: the farm node's readings during the event, oldest first
        (objects with ts, rain_mm_24h, water_level_cm, soil_moisture_pct).
    event: object with event_id, type, started_at, verification_status, confidence.
    time_scale: demo time compression in force when the readings were taken.
    """
    checks: list[RuleCheck] = []
    final_fail = False

    def add(rule: str, passed: bool, detail: str, *, permanent: bool = False) -> None:
        nonlocal final_fail
        checks.append(RuleCheck(rule, passed, detail))
        if not passed and permanent:
            final_fail = True

    # 6a. idempotency first: one payout per event
    already = event.event_id in set(paid_event_ids)
    add("one_payout_per_event", not already,
        f"Event {event.event_id} has already been paid." if already else f"Event {event.event_id} has not been paid.",
        permanent=True)

    # 1. policy active on the event date
    active = is_active(policy, event.started_at)
    add("policy_active", active,
        f"Event date {_as_date(event.started_at)} is {'inside' if active else 'outside'} the policy period "
        f"{policy['active_from']} to {policy['active_to']}.", permanent=True)

    # 2. trigger conditions held for the required duration
    run: list[Any] = []
    if event.type == "flood":
        f = policy["flood"]
        hours, run = longest_run(readings_window, lambda r: flood_condition(policy, r), time_scale)
        need = float(f["duration_hours"])
        add("trigger_held", hours >= need,
            f"Rain >= {f['rain_24h_mm']} mm in 24 h and water >= {f['water_level_cm']} cm held for "
            f"{hours:.1f} h (needs {need:g} h).")
    elif event.type == "drought":
        d = policy["drought"]
        last = readings_window[-1] if readings_window else None
        soil_ok = last is not None and last.soil_moisture_pct < d["soil_moisture_pct_below"]
        dry_ok = days_since_rain is not None and days_since_rain >= d["dry_days"]
        run = [last] if last is not None else []
        add("trigger_held", soil_ok and dry_ok,
            f"{days_since_rain if days_since_rain is not None else '?'} dry days (needs {d['dry_days']}) and soil "
            f"{last.soil_moisture_pct if last else '?'}% (needs under {d['soil_moisture_pct_below']}%).")
    else:
        add("trigger_held", False, f"Unknown event type {event.type!r}.", permanent=True)

    # 3. verification
    status = event.verification_status
    min_conf = float(policy["min_confidence"])
    verified = status == "verified" and event.confidence >= min_conf
    if status == "anomaly":
        detail = "Sensor Anomaly: anomalous events never pay."
    elif status == "verified":
        detail = f"Verified with confidence {event.confidence:.2f} (minimum {min_conf:.2f})."
    else:
        detail = f"Not verified ({status}); confidence {event.confidence:.2f} (minimum {min_conf:.2f})."
    add("verified_event", verified, detail, permanent=(status == "anomaly"))

    # 4. tier
    tier, tier_detail = select_tier(policy, event.type, run) if run else (None, "No qualifying readings.")
    add("tier", tier is not None, tier_detail)

    # 5. amount
    coverage = float(policy["coverage_inr"])
    amount = round(coverage * float(policy["tiers"][tier]), 2) if tier else 0.0

    # 6b. season caps
    max_n = int(policy.get("max_payouts_per_season", DEFAULT_MAX_PAYOUTS_PER_SEASON))
    add("season_payout_cap", season_payout_count < max_n,
        f"{season_payout_count} of {max_n} payouts used this season.", permanent=season_payout_count >= max_n)
    if tier:
        fits = season_paid_inr + amount <= coverage
        add("coverage_cap", fits,
            f"INR {season_paid_inr:,.0f} paid this season + INR {amount:,.0f} "
            f"{'is within' if fits else 'would exceed'} coverage INR {coverage:,.0f}.", permanent=not fits)

    eligible = all(c.passed for c in checks)
    if eligible:
        pct = float(policy["tiers"][tier]) * 100
        reasons = [f"Pays INR {amount:,.0f}: {tier} {event.type}, {pct:g}% of INR {coverage:,.0f} coverage."]
    else:
        reasons = ["No payout: " + c.detail for c in checks if not c.passed]
    reasons += [c.detail for c in checks if c.passed]
    return Decision(eligible=eligible, tier=tier, amount_inr=amount if eligible else 0.0,
                    reasons=reasons, checks=checks, final=final_fail)
