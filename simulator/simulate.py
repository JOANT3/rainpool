"""RainPool sensor node simulator.

Posts signed readings to /ingest exactly like the ESP32 node (section 4.1), so
the whole system runs with no hardware. It does not import the backend: the
signing code here is the same contract the firmware implements.

    python simulator/simulate.py --scenario normal --count 10 --interval 1
    python simulator/simulate.py              # follow the backend's demo scenario
    python simulator/simulate.py --dry-run --count 2
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import math
import os
import random
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
SCENARIOS_FILE = HERE / "scenarios.yaml"
TIP_MM = 0.2
DAY_S = 86_400


# --- signing (must match backend/app/security.py and the firmware) ----------

def canonical_body(payload: dict[str, Any]) -> bytes:
    body = {k: v for k, v in payload.items() if k != "sig"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign_payload(payload: dict[str, Any], secret: str) -> dict[str, Any]:
    sig = hmac.new(secret.encode("utf-8"), canonical_body(payload), hashlib.sha256).hexdigest()
    return {**payload, "sig": sig}


# --- scenario model ---------------------------------------------------------

def load_scenarios(path: Path = SCENARIOS_FILE) -> dict[str, dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _clip(x: float, lo: float, hi: float) -> float:
    return float(max(lo, min(hi, x)))  # float, even at an integer range edge from the YAML


@dataclass
class NodeState:
    device_id: str
    seq: int
    soil: float
    level: float
    battery: float
    start_hour: float
    sim_t: float = 0.0  # simulated seconds since start
    rain_window: deque = field(default_factory=deque)  # (sim_t, mm)

    def rain_24h(self) -> float:
        return sum(mm for _, mm in self.rain_window)


def initial_state(
    device_id: str, scenario: dict[str, Any], seq_start: int, rng: random.Random, start_hour: float
) -> NodeState:
    soil_lo, soil_hi = scenario["soil_moisture_pct"]
    lvl_lo, lvl_hi = scenario["water_level_cm"]
    state = NodeState(
        device_id=device_id,
        seq=seq_start - 1,
        soil=rng.uniform(soil_lo, soil_hi),
        level=rng.uniform(lvl_lo, lvl_hi),
        battery=4.05,
        start_hour=start_hour,
    )
    initial = float(scenario.get("rain", {}).get("initial_24h_mm", 0.0))
    if initial > 0:
        state.rain_window.append((-DAY_S / 2, initial))
    return state


def step(
    state: NodeState, scenario: dict[str, Any], sample_interval_s: float, rng: random.Random, now_ts: int
) -> dict[str, Any]:
    """Advance the simulated node by one sample and return the unsigned reading."""
    state.sim_t += sample_interval_s
    state.seq += 1

    rain_cfg = scenario.get("rain", {})
    rain = 0.0
    if rng.random() < float(rain_cfg.get("chance_per_sample", 0.0)):
        rain = TIP_MM * rng.randint(1, int(rain_cfg.get("tips_max", 1)))
    if rain:
        state.rain_window.append((state.sim_t, rain))
    while state.rain_window and state.rain_window[0][0] <= state.sim_t - DAY_S:
        state.rain_window.popleft()

    soil_lo, soil_hi = scenario["soil_moisture_pct"]
    state.soil = _clip(state.soil + rng.uniform(-0.3, 0.3) + rain * 0.5, soil_lo, soil_hi)
    lvl_lo, lvl_hi = scenario["water_level_cm"]
    state.level = _clip(state.level + rng.uniform(-0.1, 0.1) + rain * 0.2, lvl_lo, lvl_hi)

    hour = (state.start_hour + state.sim_t / 3600) % 24
    t_cfg = scenario["temp_c"]
    temp = t_cfg["mean"] + t_cfg["swing"] * math.sin(2 * math.pi * (hour - 9) / 24) + rng.uniform(-0.3, 0.3)
    hum_lo, hum_hi = scenario["humidity_pct"]
    # Humidity runs opposite to temperature through the day.
    hum_mid, hum_half = (hum_lo + hum_hi) / 2, (hum_hi - hum_lo) / 2
    humidity = _clip(
        hum_mid - hum_half * math.sin(2 * math.pi * (hour - 9) / 24) + rng.uniform(-2, 2), 0, 100
    )

    state.battery = max(3.5, state.battery - 0.00005)
    battery = state.battery + rng.uniform(-0.01, 0.01)

    return {
        "device_id": state.device_id,
        "ts": int(now_ts),
        "seq": state.seq,
        "rain_mm_interval": round(rain, 1),
        "rain_mm_24h": round(state.rain_24h(), 1),
        "soil_moisture_pct": round(state.soil, 1),
        "water_level_cm": round(state.level, 1),
        "temp_c": round(temp, 1),
        "humidity_pct": round(humidity, 1),
        "battery_v": round(battery, 2),
    }


# --- CLI --------------------------------------------------------------------

def _secret_from_env() -> str:
    env_file = REPO_ROOT / ".env"
    if "DEVICE_SHARED_SECRET" not in os.environ and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DEVICE_SHARED_SECRET="):
                os.environ["DEVICE_SHARED_SECRET"] = line.split("=", 1)[1].strip()
    secret = os.environ.get("DEVICE_SHARED_SECRET") or "change-me"
    if secret == "change-me":
        print("warning: using the dev placeholder DEVICE_SHARED_SECRET", file=sys.stderr)
    return secret


def _post(url: str, body: dict[str, Any]):
    import requests  # imported lazily so tests and --dry-run need no network stack

    return requests.post(f"{url}/ingest", json=body, timeout=10)


def _backend_scenario(url: str, set_to: str | None = None) -> str | None:
    """Read (or set) the backend's active demo scenario. None if unavailable (e.g. not DEMO_MODE)."""
    import requests

    try:
        if set_to:
            resp = requests.post(f"{url}/demo/scenario", json={"name": set_to}, timeout=5)
        else:
            resp = requests.get(f"{url}/demo/scenario", timeout=5)
        return resp.json().get("name") if resp.ok else None
    except requests.RequestException:
        return None


def run(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="RainPool sensor node simulator")
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--device", default="RP001-NODE1")
    p.add_argument("--scenario", default=None,
                   help="set this scenario on the backend too (default: follow the backend, else normal)")
    p.add_argument("--no-follow", action="store_true", help="do not follow the backend's demo scenario")
    p.add_argument("--count", type=int, default=0, help="readings to send (0 = forever)")
    p.add_argument("--interval", type=float, default=2.0, help="real seconds between readings")
    p.add_argument("--sample-interval", type=float, default=60.0, help="simulated seconds per reading")
    p.add_argument("--seq-start", type=int, default=1)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--dry-run", action="store_true", help="print signed readings, do not post")
    args = p.parse_args(argv)

    scenarios = load_scenarios()
    if args.scenario is not None and args.scenario not in scenarios:
        p.error(f"unknown scenario {args.scenario!r}; choose from {', '.join(scenarios)}")
    follow = not (args.dry_run or args.no_follow)
    name = args.scenario or "normal"
    if not args.dry_run:
        backend = _backend_scenario(args.url, set_to=args.scenario)
        if backend in scenarios and follow:
            name = backend
    print(f"scenario: {name}" + (" (following the backend)" if follow else ""), file=sys.stderr)
    scenario = scenarios[name]
    secret = _secret_from_env()
    rng = random.Random(args.seed)
    start_hour = time.localtime().tm_hour + time.localtime().tm_min / 60
    state = initial_state(args.device, scenario, args.seq_start, rng, start_hour)

    sent = 0
    resynced = False
    while args.count == 0 or sent < args.count:
        if follow and sent:
            backend = _backend_scenario(args.url)
            if backend in scenarios and backend != name:
                name, scenario = backend, scenarios[backend]
                print(f"scenario switched to {name}")
        body = sign_payload(step(state, scenario, args.sample_interval, rng, int(time.time())), secret)
        if args.dry_run:
            print(json.dumps(body))
        else:
            resp = _post(args.url, body)
            if resp.status_code == 409 and not resynced:
                # The server has seen a higher seq (e.g. the simulator restarted): jump ahead once.
                last = resp.json().get("detail", {}).get("last_seq", state.seq)
                state.seq = int(last)
                resynced = True
                print(f"seq resynced to {last + 1}")
                continue
            print(f"seq={body['seq']} rain24h={body['rain_mm_24h']} soil={body['soil_moisture_pct']} "
                  f"level={body['water_level_cm']} temp={body['temp_c']} -> {resp.status_code}")
            if resp.status_code >= 400:
                print(resp.text, file=sys.stderr)
        sent += 1
        if args.count == 0 or sent < args.count:
            time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(run())
