from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

from tomato.dispatch.contracts import OfferCloser
from tomato.identity.contracts import Authorizer, Principal
from tomato.shared.scheduling import track_position
from tomato.shared.types import Row
from tomato.shared.unit_of_work import UnitOfWork

from .rules import RiderRules
from .types import PositionUpdate


class RiderUnitOfWork(UnitOfWork, Protocol):
    async def lock_rider(self, rid: int) -> tuple[Row, Row | None]: ...
    async def save_position(self, rid: int, sample: Row) -> PositionUpdate: ...
    async def affected(self, rid: int) -> tuple[list[Row], list[Row]]: ...
    async def change(
        self,
        order_id: int,
        event: str,
        at: datetime,
        actor: int | None = None,
        facts: Row | None = None,
    ) -> int: ...


class ReportPositionHandler:
    def __init__(
        self, work: RiderUnitOfWork, rules: RiderRules, closer: OfferCloser, access: Authorizer
    ) -> None:
        self.work = work
        self.rules = rules
        self.closer = closer
        self.access = access

    async def handle(self, principal: Principal, rider_id: int, ping: Row) -> Row:
        self.access.require(principal, "report", dict(rider_id=rider_id))
        rider, previous = await self.work.lock_rider(rider_id)
        now = rider["observed"]
        sample = self.rules.accept_sample(previous, ping, now)
        if not sample:
            return {"accepted": False, "revision": previous["revision"] if previous else 0}
        update = await self.work.save_position(rider_id, sample)
        offers, active = await self.work.affected(rider_id) if update.affected else ([], [])
        for offer in offers:
            if offer["online_epoch"] != sample["online_epoch"] or not offer["in_range"]:
                await self.closer.close_offer(self.work, offer["id"], "LOST_ELIGIBILITY")
        for a in active:
            await self.work.change(
                a["order_id"],
                "POSITION",
                now,
                principal.id,
                {"position_revision": sample["revision"]},
            )
            track_position(self.work, a["order_id"], a["offer_id"], sample)
        self.work.schedule(
            "CheckPresence",
            rider_id,
            now + timedelta(seconds=60),
            position_revision=sample["revision"],
            epoch=sample["online_epoch"],
        )
        if self.rules.has_slot(rider) and (
            not self.rules.is_online(previous, now) or update.improved
        ):
            self.work.schedule("WakeNearby", rider_id)
        return {"accepted": True, "revision": sample["revision"]}


class CheckPresenceJobHandler:
    def __init__(self, work: RiderUnitOfWork, rules: RiderRules, closer: OfferCloser) -> None:
        self.work = work
        self.rules = rules
        self.closer = closer

    async def run(self, claim: Row) -> None:
        rid, inputs = claim["rider_id"], claim["inputs"]
        _, p = await self.work.lock_rider(rid)
        if (
            not p
            or p["revision"] != inputs["position_revision"]
            or p["online_epoch"] != inputs["epoch"]
        ):
            return
        now = await self.work.now()
        if self.rules.is_online(p, now):
            self.work.schedule(
                "CheckPresence", rid, p["received_at"] + timedelta(seconds=60), **inputs
            )
            return
        offers, active = await self.work.affected(rid)
        for offer in offers:
            await self.closer.close_offer(self.work, offer["id"], "OFFLINE")
        for a in active:
            await self.work.change(
                a["order_id"], "RIDER_OFFLINE", now, facts={"position_revision": p["revision"]}
            )
