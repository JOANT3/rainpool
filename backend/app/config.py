"""Settings read from environment variables (and an optional repo-root .env file).

Secrets and keys only ever come from the environment, never from code.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("rainpool")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEV_PLACEHOLDER_SECRET = "change-me"


def load_dotenv(path: Path = REPO_ROOT / ".env") -> None:
    """Load KEY=VALUE lines into os.environ without overriding values already set."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./rainpool.db"
    device_shared_secret: str = DEV_PLACEHOLDER_SECRET
    demo_mode: bool = True
    max_clock_skew_s: int = 600  # section 4.1: more than 10 minutes off -> 422
    lat: float = 10.78
    lon: float = 79.13
    run_scheduler: bool = True  # background monitor job (off in tests)
    inr_per_demo_token: float = 200_000.0  # fixed demo rate: INR 25,000 -> 0.125 demo ETH
    rpc_url: str = "http://127.0.0.1:8545"
    contract_address: str = ""  # empty: use contracts.json from the deploy script
    oracle_private_key: str = field(default="", repr=False)  # empty: simulated payouts


def load_settings() -> Settings:
    load_dotenv()
    secret = os.environ.get("DEVICE_SHARED_SECRET") or DEV_PLACEHOLDER_SECRET
    if secret == DEV_PLACEHOLDER_SECRET:
        log.warning("DEVICE_SHARED_SECRET is the dev placeholder; set a real one outside the demo.")
    return Settings(
        database_url=os.environ.get("DATABASE_URL") or Settings.database_url,
        device_shared_secret=secret,
        demo_mode=_bool(os.environ.get("DEMO_MODE"), True),
        lat=float(os.environ.get("OPEN_METEO_LAT") or Settings.lat),
        lon=float(os.environ.get("OPEN_METEO_LON") or Settings.lon),
        run_scheduler=_bool(os.environ.get("RUN_SCHEDULER"), True),
        inr_per_demo_token=float(os.environ.get("INR_PER_DEMO_TOKEN") or Settings.inr_per_demo_token),
        rpc_url=os.environ.get("RPC_URL") or Settings.rpc_url,
        contract_address=os.environ.get("CONTRACT_ADDRESS") or "",
        oracle_private_key=os.environ.get("ORACLE_PRIVATE_KEY") or "",
    )
