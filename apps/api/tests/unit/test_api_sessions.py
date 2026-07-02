"""Unit tests for the PURE session-token helpers (mint/verify, fail-closed).

No settings, no clock, no I/O: secret and `now` are passed explicitly, so every
rejection path (tamper, expiry, malformed encoding, wrong prefix) is exercised
deterministically.
"""

from __future__ import annotations

import base64
import json

from garmindash.api.deps import (
    SESSION_TOKEN_PREFIX,
    Session,
    mint_session_token,
    verify_session_token,
)

SECRET = "unit-test-secret-0123456789abcdef0123456789abcdef"
NOW = 1_750_000_000.0
OWNER = Session(user_id=1, username="owner")


def _mint(exp: float = NOW + 3600, secret: str = SECRET) -> str:
    return mint_session_token(OWNER, secret=secret, expires_at=exp)


def test_round_trip_valid_token() -> None:
    token = _mint()
    session = verify_session_token(token, secret=SECRET, now=NOW)
    assert session == OWNER


def test_token_format_prefix_and_cookie_safe_charset() -> None:
    token = _mint()
    assert token.startswith(SESSION_TOKEN_PREFIX)
    body = token[len(SESSION_TOKEN_PREFIX) :]
    assert body.count(".") == 1
    # b64url without padding: no characters that are awkward in cookie values.
    assert not any(c in body for c in "=+/ ;,")


def test_payload_is_inspectable_json_but_signed() -> None:
    """The payload segment is plain b64url JSON (signed, not encrypted)."""
    token = _mint()
    payload_b64 = token[len(SESSION_TOKEN_PREFIX) :].split(".")[0]
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    claims = json.loads(base64.urlsafe_b64decode(padded))
    assert claims == {"exp": int(NOW + 3600), "user_id": 1, "username": "owner"}


def test_expired_token_rejected() -> None:
    token = _mint(exp=NOW - 1)
    assert verify_session_token(token, secret=SECRET, now=NOW) is None


def test_exp_equal_to_now_rejected() -> None:
    token = _mint(exp=NOW)
    assert verify_session_token(token, secret=SECRET, now=NOW) is None


def test_wrong_secret_rejected() -> None:
    token = _mint()
    assert verify_session_token(token, secret="another-secret-that-is-long-enough!!", now=NOW) is (
        None
    )


def test_tampered_payload_rejected() -> None:
    token = _mint()
    prefix_len = len(SESSION_TOKEN_PREFIX)
    payload_b64, sig_b64 = token[prefix_len:].split(".")
    # Forge a payload with a different user but reuse the original signature.
    forged_claims = json.dumps(
        {"exp": int(NOW + 3600), "user_id": 2, "username": "mallory"},
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    forged_b64 = base64.urlsafe_b64encode(forged_claims).rstrip(b"=").decode()
    forged = f"{SESSION_TOKEN_PREFIX}{forged_b64}.{sig_b64}"
    assert verify_session_token(forged, secret=SECRET, now=NOW) is None


def test_tampered_signature_rejected() -> None:
    token = _mint()
    flipped = token[:-1] + ("A" if token[-1] != "A" else "B")
    assert verify_session_token(flipped, secret=SECRET, now=NOW) is None


def test_signature_from_other_token_rejected() -> None:
    token_a = _mint(exp=NOW + 3600)
    token_b = _mint(exp=NOW + 7200)
    payload_a = token_a[len(SESSION_TOKEN_PREFIX) :].split(".")[0]
    sig_b = token_b[len(SESSION_TOKEN_PREFIX) :].split(".")[1]
    spliced = f"{SESSION_TOKEN_PREFIX}{payload_a}.{sig_b}"
    assert verify_session_token(spliced, secret=SECRET, now=NOW) is None


def test_wrong_prefix_rejected() -> None:
    body = _mint()[len(SESSION_TOKEN_PREFIX) :]
    assert verify_session_token("gd.sess." + body, secret=SECRET, now=NOW) is None


def test_iron_session_fe26_cookie_rejected() -> None:
    """We mint our own HMAC tokens; a structurally-plausible Fe26.2 seal is NOT accepted."""
    fe26 = "Fe26.2**aaaa*bbbb*cccc*dddd*eeee"
    assert verify_session_token(fe26, secret=SECRET, now=NOW) is None


def test_malformed_base64_rejected() -> None:
    assert verify_session_token(f"{SESSION_TOKEN_PREFIX}!!!!.####", secret=SECRET, now=NOW) is None


def test_payload_not_json_rejected() -> None:
    not_json = base64.urlsafe_b64encode(b"definitely not json").rstrip(b"=").decode()
    # Sign it correctly so only the JSON parse fails.
    import hashlib
    import hmac as hmac_mod

    sig = hmac_mod.new(SECRET.encode(), b"definitely not json", hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode()
    token = f"{SESSION_TOKEN_PREFIX}{not_json}.{sig_b64}"
    assert verify_session_token(token, secret=SECRET, now=NOW) is None


def test_wrong_segment_count_rejected() -> None:
    token = _mint()
    assert verify_session_token(token + ".extra", secret=SECRET, now=NOW) is None
    one_segment = SESSION_TOKEN_PREFIX + "onlyonesegment"
    assert verify_session_token(one_segment, secret=SECRET, now=NOW) is None


def test_none_and_empty_and_garbage_rejected() -> None:
    assert verify_session_token(None, secret=SECRET, now=NOW) is None
    assert verify_session_token("", secret=SECRET, now=NOW) is None
    assert verify_session_token("complete garbage", secret=SECRET, now=NOW) is None


def _signed_token_for_claims(claims: object) -> str:
    import hashlib
    import hmac as hmac_mod

    payload = json.dumps(claims, separators=(",", ":"), sort_keys=True).encode()
    sig = hmac_mod.new(SECRET.encode(), payload, hashlib.sha256).digest()
    p = base64.urlsafe_b64encode(payload).rstrip(b"=").decode()
    s = base64.urlsafe_b64encode(sig).rstrip(b"=").decode()
    return f"{SESSION_TOKEN_PREFIX}{p}.{s}"


def test_correctly_signed_but_malformed_claims_rejected() -> None:
    cases: list[object] = [
        ["not", "a", "dict"],
        {},
        {"user_id": "1", "username": "owner", "exp": NOW + 60},  # user_id wrong type
        {"user_id": True, "username": "owner", "exp": NOW + 60},  # bool is not a user id
        {"user_id": 1, "username": 42, "exp": NOW + 60},  # username wrong type
        {"user_id": 1, "username": "owner", "exp": "later"},  # exp wrong type
        {"user_id": 1, "username": "owner"},  # exp missing
    ]
    for claims in cases:
        token = _signed_token_for_claims(claims)
        assert verify_session_token(token, secret=SECRET, now=NOW) is None, claims
