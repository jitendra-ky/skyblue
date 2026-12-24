from .ports import DispatchSearchUnitOfWork


class OfferEffects:
    def __init__(self, work: DispatchSearchUnitOfWork):
        self.work = work

    async def close_offer(self, work, offer, reason):
        row = await self.work.close(offer, reason)
        if not row or reason == "ORDER_CLOSED":
            return
        oid = row["order_id"]
        await self.work.change(
            oid, "OFFER_" + row["state"], row["closed_at"], facts={"offer_id": offer}
        )
        await self.work.retry_at(oid, row["closed_at"])

    async def release(self, work, assignment, reason):
        rider = await self.work.release_assignment(assignment, reason)
        if rider:
            await self.work.route_changed(rider)
            work.schedule("WakeNearby", rider)
