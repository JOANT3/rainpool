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
    samples_in_scenario: int = 0
    spiked: bool = False

    def rain_24h(self) -> float:
        return sum(mm for _, mm in self.rain_window)


def enter_scenario(state: NodeState, scenario: dict[str, Any]) -> None:
    """Start (or switch to) a scenario: the 24 h rain window restarts from its initial value."""
    state.rain_window.clear()
    initial = float(scenario.get("rain", {}).get("initial_24h_mm", 0.0))
    if initial > 0:
        state.rain_window.append((state.sim_t - DAY_S / 2, initial))
    state.samples_in_scenario = 0
    state.spiked = False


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
    enter_scenario(state, scenario)
    return state


def _toward(old: float, new: float, lo: float, hi: float, step: float) -> float:
    """Keep `new` in [lo, hi], but if `old` was outside (after a scenario switch), move back gradually."""
    if new > hi:
        return float(max(hi, old - step))
    if new < lo:
        return float(min(lo, old + step))
    return float(new)


def is_offline(state: NodeState, scenario: dict[str, Any], farm_node: bool) -> bool:
    return bool(farm_node and scenario.get("offline")
                and state.samples_in_scenario <= int(scenario.get("offline_samples", 30)))


def step(
    state: NodeState, scenario: dict[str, Any], sample_interval_s: float, rng: random.Random, now_ts: int,
    *, farm_node: bool = True,
) -> dict[str, Any] | None:
    """Advance the simulated node by one sample. Returns the unsigned reading, or None when offline.

    Neighbour nodes (farm_node=False) follow the same weather but never spike or go offline.
    """
    state.sim_t += sample_interval_s
    state.samples_in_scenario += 1

    rain_cfg = scenario.get("rain", {})
    rain = 0.0
    stop = rain_cfg.get("stop_after_24h_mm")
    if (stop is None or state.rain_24h() < float(stop)) and rng.random() < float(rain_cfg.get("chance_per_sample", 0.0)):
        rain = TIP_MM * rng.randint(int(rain_cfg.get("tips_min", 1)), int(rain_cfg.get("tips_max", 1)))
    reported = rain
    spike = scenario.get("spike")
    if farm_node and spike and not state.spiked and state.samples_in_scenario >= int(spike["after_samples"]):
        reported = rain + float(spike["rain_mm"])  # fake: soil and water do not respond
        state.spiked = True
    if reported:
        state.rain_window.append((state.sim_t, reported))
    while state.rain_window and state.rain_window[0][0] <= state.sim_t - DAY_S:
        state.rain_window.popleft()

    soil_lo, soil_hi = scenario["soil_moisture_pct"]
    new_soil = state.soil + rng.uniform(-0.3, 0.3) + rain * 0.5 + float(scenario.get("soil_drift_per_sample", 0.0))
    state.soil = _toward(state.soil, new_soil, soil_lo, soil_hi, 0.25)
    lvl_lo, lvl_hi = scenario["water_level_cm"]
    new_level = state.level + rng.uniform(-0.1, 0.1) + rain * 0.2 + float(scenario.get("level_drift_per_sample", 0.0))
    state.level = _toward(state.level, new_level, lvl_lo, lvl_hi, 0.4)

    if is_offline(state, scenario, farm_node):
        return None
    state.seq += 1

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
        "rain_mm_interval": round(reported, 1),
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


def _backend_scenario(url: str, set_to: str | None = None) -> dict[str, Any] | None:
    """Read (or set) the backend's demo state {name, speed}. None if unavailable (e.g. not DEMO_MODE)."""
    import requests

    try:
        if set_to:
            resp = requests.post(f"{url}/demo/scenario", json={"name": set_to}, timeout=5)
        else:
            resp = requests.get(f"{url}/demo/scenario", timeout=5)
        return resp.json() if resp.ok else None
    except requests.RequestException:
        return None


def run(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="RainPool sensor node simulator")
    p.add_argument("--url", default="http://127.0.0.1:8000")
    p.add_argument("--device", default="RP001-NODE1")
    p.add_argument("--neighbours", type=int, default=2,
                   help="neighbour nodes to simulate for cross-checks (ids <farm>-NB1, -NB2, ...)")
    p.add_argument("--scenario", default=None,
                   help="set this scenario on the backend too (default: follow the backend, else normal)")
    p.add_argument("--no-follow", action="store_true", help="do not follow the backend's demo scenario")
    p.add_argument("--count", type=int, default=0, help="samples to simulate (0 = forever)")
    p.add_argument("--interval", type=float, default=None,
                   help="real seconds between samples (default: sample interval / backend demo speed)")
    p.add_argument("--sample-interval", type=float, default=60.0, help="simulated seconds per sample")
    p.add_argument("--seq-start", type=int, default=1)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--dry-run", action="store_true", help="print the farm node's signed readings, do not post")
    args = p.parse_args(argv)

    scenarios = load_scenarios()
    if args.scenario is not None and args.scenario not in scenarios:
        p.error(f"unknown scenario {args.scenario!r}; choose from {', '.join(scenarios)}")
    follow = not (args.dry_run or args.no_follow)
    name, speed = args.scenario or "normal", 1.0
    if not args.dry_run:
        backend = _backend_scenario(args.url, set_to=args.scenario)
        if backend:
            speed = float(backend.get("speed", 1.0))
            if follow and backend.get("name") in scenarios:
                name = backend["name"]
    print(f"scenario: {name}" + (" (following the backend)" if follow else ""), file=sys.stderr)
    scenario = scenarios[name]
    secret = _secret_from_env()
    rng = random.Random(args.seed)
    start_hour = time.localtime().tm_hour + time.localtime().tm_min / 60
    farm = args.device.split("-NODE")[0]
    ids = [args.device] + [f"{farm}-NB{i}" for i in range(1, args.neighbours + 1)]
    nodes = [(initial_state(d, scenario, args.seq_start, random.Random(rng.random()), start_hour),
              random.Random(rng.random()), i == 0) for i, d in enumerate(ids)]

    sent = 0
    while args.count == 0 or sent < args.count:
        if follow and sent:
            backend = _backend_scenario(args.url)
            if backend:
                speed = float(backend.get("speed", speed))
                if backend.get("name") in scenarios and backend["name"] != name:
                    name, scenario = backend["name"], scenarios[backend["name"]]
                    for st, _, _ in nodes:
                        enter_scenario(st, scenario)
                    print(f"scenario switched to {name}")
        # Neighbours first: the farm node's reading triggers the backend's cross-check,
        # which must compare it with neighbour readings from the same tick (and, right
        # after a scenario switch, the same scenario), not stale ones.
        for st, node_rng, farm_node in sorted(nodes, key=lambda n: n[2]):
            reading = step(st, scenario, args.sample_interval, node_rng, int(time.time()), farm_node=farm_node)
            if reading is None:
                if farm_node:
                    print(f"{st.device_id} offline ({name})")
                continue
            if args.dry_run:
                if farm_node:
                    print(json.dumps(sign_payload(reading, secret)))
                continue
            resp = _post(args.url, sign_payload(reading, secret))
            if resp.status_code == 409:
                # The server has seen a higher seq (e.g. the simulator restarted): jump ahead and resend.
                st.seq = int(resp.json().get("detail", {}).get("last_seq", st.seq)) + 1
                reading["seq"] = st.seq
                resp = _post(args.url, sign_payload(reading, secret))
            if farm_node:
                print(f"seq={reading['seq']} rain={reading['rain_mm_interval']} rain24h={reading['rain_mm_24h']} "
                      f"soil={reading['soil_moisture_pct']} level={reading['water_level_cm']} "
                      f"temp={reading['temp_c']} -> {resp.status_code}")
            if resp.status_code >= 400:
                print(f"{st.device_id}: {resp.text}", file=sys.stderr)
        sent += 1
        if args.count == 0 or sent < args.count:
            if args.interval is not None:
                time.sleep(args.interval)
            elif not args.dry_run:
                time.sleep(args.sample_interval / max(speed, 1e-6))
    return 0


if __name__ == "__main__":
    sys.exit(run())
