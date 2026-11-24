"""HMAC-SHA256 signing of sensor readings (section 4.1).

Canonical body: the JSON object with `sig` removed, keys sorted, no whitespace.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any


def canonical_body(payload: dict[str, Any]) -> bytes:
    body = {k: v for k, v in payload.items() if k != "sig"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sign(payload: dict[str, Any], secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), canonical_body(payload), hashlib.sha256).hexdigest()


def verify(payload: dict[str, Any], secret: str) -> bool:
    sig = payload.get("sig")
    if not isinstance(sig, str) or not sig:
        return False
    return hmac.compare_digest(sign(payload, secret), sig.strip().lower())
