from __future__ import annotations

from datetime import timedelta
from typing import Protocol

from tomato.orders.contracts import OrderChangeRecorder, OrderExpiry
from tomato.shared.exceptions import Refusal
from tomato.shared.types import PaymentOutcome, Row
from tomato.shared.unit_of_work import UnitOfWork

from .rules import PaymentRules
from .types import VerifiedPaymentEvent


class PaymentUnitOfWork(UnitOfWork, Protocol):
    async def find_event(self, event_id: str) -> Row | None: ...
    async def lock_order(self, order_id: int) -> Row | None: ...
    async def record_once(
        self, event: VerifiedPaymentEvent, order: Row | None, outcome: str
    ) -> Row | None: ...
    async def open_review_once(self, receipt: int, reason: str) -> None: ...


class PaymentEffects:
    def __init__(self, payments: PaymentUnitOfWork) -> None:
        self.payments = payments

    async def ensure_review(self, work: UnitOfWork, receipt: int, reason: str) -> None:
        await self.payments.open_review_once(receipt, reason)


class ReceivePaymentHandler:
    def __init__(
        self,
        work: PaymentUnitOfWork,
        rules: PaymentRules,
        effects: PaymentEffects,
        expiry: OrderExpiry,
        changes: OrderChangeRecorder,
    ) -> None:
        self.work = work
        self.rules = rules
        self.effects = effects
        self.expiry = expiry
        self.changes = changes

    async def handle(self, event: VerifiedPaymentEvent) -> PaymentOutcome | Refusal:
        prior = await self.work.find_event(event.event_id)
        if prior:
            if (
                prior["reported_order_id"] != str(event.order_id)
                or prior["amount_minor"] != event.amount
            ):
                await self.effects.ensure_review(self.work, prior["id"], "EVENT_CONFLICT")
            return Refusal(409, "DUPLICATE_EVENT")
        order = await self.work.lock_order(event.order_id)
        for _ in range(2):
            if order:
                order = await self.expiry.expire_if_due(self.work, order, await self.work.now())
            outcome = self.rules.decide_receipt(event, order)
            receipt = await self.work.record_once(event, order, outcome)
            if receipt:
                break
        else:
            raise Refusal(503, "PAYMENT_UNCONFIRMED")
        if outcome == "APPLIED":
            at = receipt["decided_at"]
            await self.changes.record_change(
                self.work, event.order_id, "PAID", at, facts={"receipt_id": receipt["id"]}
            )
            self.work.schedule(
                "CheckRestaurant",
                event.order_id,
                at + timedelta(minutes=5),
                receipt_id=receipt["id"],
            )
        elif outcome != "UNKNOWN_ORDER":
            await self.effects.ensure_review(self.work, receipt["id"], outcome)
        return outcome
