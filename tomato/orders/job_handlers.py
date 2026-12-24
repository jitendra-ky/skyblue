from __future__ import annotations

from tomato.orders.effects import OrderEffects
from tomato.orders.ports import OrderUnitOfWork
from tomato.shared.types import Row


class CheckPaymentJobHandler:
    def __init__(self, work: OrderUnitOfWork, effects: OrderEffects) -> None:
        self.work = work
        self.effects = effects

    async def run(self, claim: Row) -> None:
        order = await self.work.lock_order(claim["order_id"])
        if (
            not order
            or order["status"] != "PLACED"
            or order["receipt_id"] != claim["inputs"].get("receipt_id")
        ):
            return
        now = await self.work.now()
        due = self.effects.rules.pending_deadline(order)
        if due is None:
            return
        if now < due:
            self.work.schedule(claim["kind"], order["id"], due, **claim["inputs"])
        else:
            await self.effects.expire_if_due(self.work, order, now)


class CheckRestaurantJobHandler(CheckPaymentJobHandler):
    """The receipt in the claim selects the paid deadline."""
