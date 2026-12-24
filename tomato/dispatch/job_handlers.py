from __future__ import annotations

from datetime import timedelta

from tomato.dispatch.effects import OfferEffects
from tomato.orders.contracts import OrderChangeRecorder
from tomato.riders.contracts import RiderAvailability
from tomato.shared.exceptions import RetryTransaction
from tomato.shared.types import Row

from .ports import DispatchSearchUnitOfWork
from .rules import OfferRules


class FindRiderJobHandler:
    def __init__(
        self, work: DispatchSearchUnitOfWork, rules: OfferRules, effects: OfferEffects
    ) -> None:
        self.work = work
        self.rules = rules
        self.effects = effects

    async def run(self, claim: Row) -> None:
        oid = claim["order_id"]
        initial = await self.work.search(oid)
        if not initial or initial["assigned"]:
            return
        if initial["offer_id"]:
            if initial["expires_at"] <= initial["observed"]:
                await ExpireOfferJobHandler(self.work, self.effects).run(
                    {"order_id": oid, "inputs": {"offer_id": initial["offer_id"]}}
                )
            return
        if not initial["valid"]:
            raise ValueError("invalid pickup")
        candidate = await self.work.rank_nearby(oid)
        if candidate:
            await self.work.lock_candidate(candidate["rider_id"])
        current = await self.work.search(oid, locked=True)
        if not current or current["assigned"] or current["offer_id"]:
            return
        due = current["next_search_at"]
        if due and due > current["observed"]:
            self.work.schedule("FindRider", oid, due)
            return
        winner = await self.work.rank_nearby(oid)
        if (winner or {}).get("rider_id") != (candidate or {}).get("rider_id") or initial[
            "search_round"
        ] != current["search_round"]:
            raise RetryTransaction()
        if winner:
            if not self.rules.eligible(winner, winner["observed"]):
                raise RetryTransaction()
            offer = await self.work.issue(oid, winner)
            self.work.schedule("ExpireOffer", oid, offer["expires_at"], offer_id=offer["id"])
        else:
            await self.work.retry_at(oid, current["observed"] + timedelta(seconds=5), empty=True)


class ExpireOfferJobHandler:
    def __init__(self, work: DispatchSearchUnitOfWork, effects: OfferEffects) -> None:
        self.work = work
        self.effects = effects

    async def run(self, claim: Row) -> None:
        oid, i = claim["order_id"], claim["inputs"]["offer_id"]
        row = await self.work.lock_offer(oid, i)
        if not row:
            return
        if row["expires_at"] > await self.work.now():
            self.work.schedule("ExpireOffer", oid, row["expires_at"], offer_id=i)
        else:
            await self.effects.close_offer(self.work, i, "EXPIRED")


class WakeNearbyJobHandler:
    def __init__(self, work: DispatchSearchUnitOfWork, availability: RiderAvailability) -> None:
        self.work = work
        self.availability = availability

    async def run(self, claim: Row) -> None:
        rid = claim["rider_id"]
        rider, rows = await self.work.waiting(rid)
        if (
            not rider
            or not self.availability.has_slot(rider)
            or not self.availability.is_online(rider, rider["observed"])
        ):
            return
        for order in rows:
            self.work.schedule("FindRider", order["id"], order["next_search_at"])
        if len(rows) == 32:
            self.work.schedule("WakeNearby", rid)


class CheckDispatchWaitJobHandler:
    def __init__(self, work: DispatchSearchUnitOfWork, changes: OrderChangeRecorder) -> None:
        self.work = work
        self.changes = changes

    async def run(self, claim: Row) -> None:
        oid = claim["order_id"]
        order = await self.work.search(oid, locked=True)
        if not order or order["assigned"] or order["alerted"]:
            return
        due = order["ready_at"] + timedelta(minutes=2)
        if order["observed"] < due:
            self.work.schedule("CheckDispatchWait", oid, due)
        else:
            await self.changes.record_change(self.work, oid, "DISPATCH_WAIT", order["observed"])
