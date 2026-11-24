import time

from sqlmodel import Session

from app.models import Device

from .conftest import make_reading


def _device(client) -> Device:
    with Session(client.app.state.engine) as s:
        return s.get(Device, "RP001-NODE1")


def test_valid_reading_is_accepted(client):
    r = client.post("/ingest", json=make_reading(seq=1))
    assert r.status_code == 201, r.text
    assert r.json()["seq"] == 1
    dev = _device(client)
    assert dev.last_seq == 1 and dev.last_seen_ts is not None


# --- signature (401) ---

def test_wrong_secret_is_401_and_counted(client):
    r = client.post("/ingest", json=make_reading(seq=1, secret="wrong"))
    assert r.status_code == 401
    assert _device(client).bad_sig_count == 1


def test_tampered_value_is_401(client):
    body = make_reading(seq=1)
    body["rain_mm_24h"] = 500.0  # changed after signing
    assert client.post("/ingest", json=body).status_code == 401


def test_malformed_or_missing_sig_is_401(client):
    body = make_reading(seq=1)
    assert client.post("/ingest", json={**body, "sig": "not-hex"}).status_code == 401
    assert client.post("/ingest", json={**body, "sig": ""}).status_code == 401


def test_rejected_reading_is_not_stored(client):
    client.post("/ingest", json=make_reading(seq=1, secret="wrong"))
    assert client.get("/farms/RP001/readings").json()["count"] == 0


# --- replay (409) ---

def test_reused_seq_is_409(client):
    body = make_reading(seq=7)
    assert client.post("/ingest", json=body).status_code == 201
    r = client.post("/ingest", json=body)
    assert r.status_code == 409
    assert r.json()["detail"]["last_seq"] == 7


def test_old_seq_is_409(client):
    assert client.post("/ingest", json=make_reading(seq=10)).status_code == 201
    assert client.post("/ingest", json=make_reading(seq=9)).status_code == 409
    assert client.post("/ingest", json=make_reading(seq=11)).status_code == 201


def test_replay_check_needs_a_valid_signature_first(client):
    client.post("/ingest", json=make_reading(seq=5))
    # An unsigned replay attempt gets 401, and must not learn last_seq.
    r = client.post("/ingest", json=make_reading(seq=5, secret="wrong"))
    assert r.status_code == 401


# --- timestamp (422) ---

def test_timestamp_more_than_10_minutes_old_is_422(client):
    r = client.post("/ingest", json=make_reading(seq=1, ts=int(time.time()) - 601 - 5))
    assert r.status_code == 422
    assert "timestamp" in r.text


def test_timestamp_more_than_10_minutes_ahead_is_422(client):
    r = client.post("/ingest", json=make_reading(seq=1, ts=int(time.time()) + 606))
    assert r.status_code == 422


def test_timestamp_within_10_minutes_is_accepted(client):
    assert client.post("/ingest", json=make_reading(seq=1, ts=int(time.time()) - 540)).status_code == 201


def test_rejected_timestamp_does_not_advance_seq(client):
    client.post("/ingest", json=make_reading(seq=3, ts=int(time.time()) - 3600))
    assert _device(client).last_seq == 0
    assert client.post("/ingest", json=make_reading(seq=3)).status_code == 201


# --- other input errors ---

def test_unknown_device_is_404(client):
    r = client.post("/ingest", json=make_reading(seq=1, device_id="NOPE-NODE"))
    assert r.status_code == 404


def test_missing_field_is_422(client):
    body = make_reading(seq=1)
    del body["temp_c"]
    assert client.post("/ingest", json=body).status_code == 422


def test_extra_field_is_422(client):
    assert client.post("/ingest", json=make_reading(seq=1, payout=True)).status_code == 422


def test_non_json_body_is_400(client):
    r = client.post("/ingest", content=b"not json", headers={"content-type": "application/json"})
    assert r.status_code == 400
