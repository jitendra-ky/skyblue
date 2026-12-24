from __future__ import annotations

import hmac
import json
import logging
import re
from datetime import UTC, datetime

from tomato.payments.types import VerifiedPaymentEvent
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row


def unambiguous(pairs: list[tuple[str, object]]) -> Row:
    if len(pairs) != len(dict(pairs)):
        raise ValueError()
    return dict(pairs)


class WebhookVerifier:
    def __init__(self, secret: str | None) -> None:
        self.secret = secret

    def verify_delivery(
        self, raw: bytes, signatures: list[str], now: datetime | None
    ) -> VerifiedPaymentEvent:
        if not self.secret or now is None:
            logging.getLogger(__name__).error("webhook verification unavailable")
            raise Refusal(503, "PAYMENTS_UNAVAILABLE")
        if len(signatures) != 1 or not (
            m := re.fullmatch(r"t=([0-9]{1,12}),v1=([a-fA-F0-9]{64})", signatures[0])
        ):
            raise Refusal(401, "INVALID_SIGNATURE")
        timestamp, digest = m.groups()
        expected = hmac.digest(self.secret.encode(), timestamp.encode() + b"." + raw, "sha256")
        if (
            not hmac.compare_digest(expected, bytes.fromhex(digest))
            or abs(int(now.timestamp()) - int(timestamp)) > 300
        ):
            raise Refusal(401, "INVALID_SIGNATURE")
        try:
            body = json.loads(raw.decode("utf8"), object_pairs_hook=unambiguous)
            if (
                not isinstance(body, dict)
                or set(body) != {"id", "type", "data"}
                or not isinstance(body["type"], str)
            ):
                raise ValueError()
            eid, data = body["id"], body["data"]
            if (
                not isinstance(eid, str)
                or not eid.strip()
                or len(eid) > 256
                or "\x00" in eid
                or not eid.isprintable()
            ):
                raise ValueError()
            if not isinstance(data, dict) or set(data) != {"order_id", "amount"}:
                raise ValueError()
            oid, amount = data["order_id"], data["amount"]
            if (
                type(oid) not in (str, int)
                or not re.fullmatch("[1-9][0-9]{0,18}", str(oid))
                or int(oid) >= 2**63
            ):
                raise ValueError()
            if type(amount) is not int or not 0 < amount < 2**63:
                raise ValueError()
        except (ValueError, TypeError, RecursionError):
            raise Refusal(400, "MALFORMED_EVENT") from None
        if body["type"] != "payment.succeeded":
            raise Refusal(422, "UNSUPPORTED_EVENT")
        return VerifiedPaymentEvent(
            eid, int(oid), amount, datetime.fromtimestamp(int(timestamp), UTC)
        )
