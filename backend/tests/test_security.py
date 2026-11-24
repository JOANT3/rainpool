from app.security import canonical_body, sign, verify


def test_canonical_body_sorts_keys_drops_sig_and_whitespace():
    body = {"b": 1, "a": 0.4, "sig": "x", "c": "RP001"}
    assert canonical_body(body) == b'{"a":0.4,"b":1,"c":"RP001"}'


def test_canonical_body_ignores_key_order():
    assert canonical_body({"a": 1, "b": 2}) == canonical_body({"b": 2, "a": 1})


def test_sign_matches_known_vector():
    # Fixed vector, computed independently with
    #   printf '%s' '{"device_id":"RP001-NODE1","seq":1,"ts":1767000000}' | openssl dgst -sha256 -hmac change-me
    # so the firmware (Phase 8) can check its HMAC against the same value.
    body = {"ts": 1767000000, "seq": 1, "device_id": "RP001-NODE1"}
    assert sign(body, "change-me") == "ef9e338eedca5b0d7447a177e89e4ac546feab29165686bfe887fc08f02216f2"


def test_verify_roundtrip_and_tamper():
    body = {"device_id": "RP001-NODE1", "seq": 5, "rain_mm_24h": 12.6}
    body["sig"] = sign(body, "s3cret")
    assert verify(body, "s3cret")
    assert verify({**body, "sig": body["sig"].upper()}, "s3cret")
    assert not verify(body, "other-secret")
    assert not verify({**body, "rain_mm_24h": 500.0}, "s3cret")
    assert not verify({k: v for k, v in body.items() if k != "sig"}, "s3cret")
    assert not verify({**body, "sig": ""}, "s3cret")
