from __future__ import annotations

import hmac
from datetime import UTC, datetime

import pytest

from tomato.http.webhook import WebhookVerifier
from tomato.shared.exceptions import Refusal


def test_signed_bytes() -> None:
    verifier = WebhookVerifier("secret")
    now = datetime.now(UTC)
    raw = b'{"id":"evt","type":"payment.succeeded","data":{"amount":1,"order_id":"2"}}'

    def sign(body: bytes, delta: int = 0) -> str:
        ts = str(int(now.timestamp()) + delta)
        return (
            "t=" + ts + ",v1=" + hmac.digest(b"secret", ts.encode() + b"." + body, "sha256").hex()
        )

    for delta in (-300, 300):
        assert verifier.verify_delivery(raw, [sign(raw, delta)], now).order_id == 2
    for headers in (
        [sign(raw, 301)],
        [sign(raw, -301)],
        [sign(raw)] * 2,
        [],
        [sign(raw + b" ")],
        [sign(raw) + ",v1=00"],
    ):
        with pytest.raises(Refusal, match="INVALID_SIGNATURE"):
            verifier.verify_delivery(raw, headers, now)
    for body in (
        raw.replace(b'"amount":1', b'"amount":true'),
        raw.replace(b'"id"', b'"id":"x","id"'),
        b"{}",
    ):
        with pytest.raises(Refusal, match="MALFORMED_EVENT"):
            verifier.verify_delivery(body, [sign(body)], now)
