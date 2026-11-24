"""Event hashing unit tests (spec section 9)."""
import hashlib
from types import SimpleNamespace as NS

import pytest

from app.services import hashing as h


def test_canonical_json_is_sorted_compact_and_rounded():
    assert h.canonical_json({"b": 1, "a": [0.12345, -0.0], "c": None, "d": True}) == \
        b'{"a":[0.123,0.0],"b":1,"c":null,"d":true}'


def test_key_order_and_float_noise_do_not_change_the_hash():
    assert h.sha256_hex({"a": 0.1 + 0.2, "b": 1}) == h.sha256_hex({"b": 1, "a": 0.3})


def test_hash_is_sha256_of_the_canonical_bytes():
    payload = {"event_id": "EVT-0001", "tier": "severe"}
    expected = hashlib.sha256(b'{"event_id":"EVT-0001","tier":"severe"}').hexdigest()
    assert h.sha256_hex(payload) == expected


def test_unhashable_values_are_refused():
    with pytest.raises(TypeError):
        h.canonical_json({"x": object()})


def make():
    event = NS(event_id="EVT-0002", farm_id="RP001", type="flood", risk_score=91.0,
               evidence={"iot": 0.94, "water_level": 0.89, "soil": 0.86, "weather": 0.92, "satellite": 0.88},
               verification_status="verified", tier="severe")
    readings = [NS(seq=s, ts=1000 + s, rain_mm_interval=1.2, rain_mm_24h=150.0 + s, water_level_cm=31.0 + s,
                   soil_moisture_pct=95.0, temp_c=26.0) for s in range(1, 4)]
    weather = NS(id=7, source="demo scenario",
                 forecast={"observed_rain_24h_mm": 150.0, "days_since_rain_gt2mm": 0,
                           "daily": [{"rain_mm": 120.0}, {"rain_mm": 60.0}]})
    window = {"device_id": "RP001-NODE1", "first_seq": 1, "last_seq": 3}
    return event, window, readings, weather


def test_payload_covers_the_spec_fields():
    p = h.event_payload(*make())
    assert set(p) == {"event_id", "farm_id", "type", "window", "readings", "weather",
                      "risk", "evidence", "verification_status", "tier"}
    assert p["readings"]["count"] == 3 and p["readings"]["max_rain_24h_mm"] == 153.0
    assert p["weather"]["snapshot_id"] == 7 and p["weather"]["forecast_rain_mm"] == [120.0, 60.0]


def test_payload_has_no_personal_data():
    text = h.canonical_json(h.event_payload(*make())).decode()
    for word in ("phone", "name", "address", "farmer", "lat", "lon"):
        assert word not in text


def test_same_inputs_same_hash():
    assert h.event_hash(*make()) == h.event_hash(*make())
    assert len(h.event_hash(*make())) == 64


@pytest.mark.parametrize("change", [
    lambda e, w, r, x: setattr(e, "tier", "extreme"),
    lambda e, w, r, x: e.evidence.update(iot=0.5),
    lambda e, w, r, x: setattr(e, "verification_status", "anomaly"),
    lambda e, w, r, x: setattr(r[1], "water_level_cm", 50.0),
    lambda e, w, r, x: r.pop(),
    lambda e, w, r, x: x.forecast.update(observed_rain_24h_mm=10.0),
    lambda e, w, r, x: w.update(last_seq=4),
])
def test_any_change_changes_the_hash(change):
    base = h.event_hash(*make())
    parts = make()
    change(*parts)
    assert h.event_hash(*parts) != base
