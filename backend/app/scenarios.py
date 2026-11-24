"""Demo scenario definitions, shared with the simulator (simulator/scenarios.yaml)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from .config import REPO_ROOT

SCENARIOS_FILE = REPO_ROOT / "simulator" / "scenarios.yaml"


@lru_cache(maxsize=2)
def load_scenarios(path: Path = SCENARIOS_FILE) -> dict[str, dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)
