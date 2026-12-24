from __future__ import annotations

from tomato.payments.types import VerifiedPaymentEvent
from tomato.shared.types import PaymentOutcome, Row


class PaymentRules:
    def decide_receipt(self, event: VerifiedPaymentEvent, order: Row | None) -> PaymentOutcome:
        if not order:
            return PaymentOutcome.UNKNOWN_ORDER
        if event.amount != order["total_minor"]:
            return PaymentOutcome.AMOUNT_MISMATCH
        if order["status"] == "CANCELLED":
            return PaymentOutcome.LATE
        if order["paid_at"] or order["status"] != "PLACED":
            return PaymentOutcome.EXTRA
        return PaymentOutcome.APPLIED
