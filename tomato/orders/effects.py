from __future__ import annotations

from datetime import datetime

from tomato.dispatch.contracts import AssignmentReleaser, OfferCloser
from tomato.payments.contracts import PaymentReviewWriter
from tomato.shared.types import Row
from tomato.shared.unit_of_work import UnitOfWork

from .ports import OrderUnitOfWork
from .rules import OrderRules


class OrderEffects:
    def __init__(
        self,
        orders: OrderUnitOfWork,
        rules: OrderRules,
        closer: OfferCloser,
        releaser: AssignmentReleaser,
        reviews: PaymentReviewWriter,
    ) -> None:
        self.orders = orders
        self.rules = rules
        self.closer = closer
        self.releaser = releaser
        self.reviews = reviews

    async def record_change(
        self,
        work: UnitOfWork,
        order_id: int,
        event: str,
        at: datetime,
        actor: int | None = None,
        facts: Row | None = None,
    ) -> None:
        await self.orders.change(order_id, event, at, actor, facts)

    async def expire_if_due(self, work: UnitOfWork, facts: Row, now: datetime) -> Row:
        reason = self.rules.due_reason(facts, now)
        if reason:
            await self.close_order(work, facts, "CANCELLED", reason, None, reason)
            return facts | {"status": "CANCELLED", "cancellation_reason": reason}
        return facts

    async def close_order(
        self,
        work: UnitOfWork,
        facts: Row,
        target: str,
        reason: str | None,
        actor: int | None,
        requested: str | None,
        cutoff: datetime | None = None,
    ) -> Row | None:
        result = await self.orders.apply_transition(facts, target, reason, cutoff)
        if not result:
            return None
        if facts.get("open_offer"):
            await self.closer.close_offer(work, facts["open_offer"], "ORDER_CLOSED")
        if facts.get("assignment"):
            await self.releaser.release(work, facts["assignment"], target)
        if target == "CANCELLED" and facts.get("receipt_id"):
            await self.reviews.ensure_review(work, facts["receipt_id"], "PAID_CANCELLATION")
        await self.record_change(
            work, facts["id"], target, result["at"], actor, {"reason": requested}
        )
        return result
