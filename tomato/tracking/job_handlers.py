from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

from tomato.shared.types import Row
from tomato.shared.unit_of_work import UnitOfWork

from .rules import EtaEstimator, TrackingRules


class TrackingUnitOfWork(UnitOfWork, Protocol):
    async def inputs(self, oid: int) -> Row | None: ...
    async def save_if_current(
        self, facts: Row, estimate: tuple[datetime, datetime | None] | None, reason: str | None
    ) -> bool: ...


class RefreshEtaJobHandler:
    def __init__(
        self, work: TrackingUnitOfWork, estimator: EtaEstimator, rules: TrackingRules
    ) -> None:
        self.work = work
        self.estimator = estimator
        self.rules = rules

    async def run(self, claim: Row) -> None:
        f = await self.work.inputs(claim["order_id"])
        if not f or not f["offer_id"]:
            return
        live = self.rules.visible_tracking(f, f["observed"])
        reason = live["eta_unavailable_reason"]
        estimate = None
        if live["freshness"] == "FRESH" and reason not in {"PICKUP_OVERDUE", "UNKNOWN_STOP_ORDER"}:
            at = max(f["usable_at"], f["picked_up_at"] or f["assigned_at"])
            estimate = self.estimator.estimate(f, at)
            reason = None if estimate else "ROUTE_UNAVAILABLE"
            if estimate and estimate[0] <= f["observed"]:
                estimate, reason = None, "ESTIMATE_ELAPSED"
        if not await self.work.save_if_current(f, estimate, reason):
            self.work.schedule("RefreshEta", f["id"])


class CheckFreshnessJobHandler:
    def __init__(self, work: TrackingUnitOfWork) -> None:
        self.work = work

    async def run(self, claim: Row) -> None:
        args = claim["inputs"]
        f = await self.work.inputs(claim["order_id"])
        if (
            not f
            or f["offer_id"] != args["offer_id"]
            or f["gps_revision"] != args["position_revision"]
        ):
            return
        due = f["usable_at"] + timedelta(seconds=args["age"])
        if f["observed"] < due:
            self.work.schedule("CheckFreshness", f["id"], due, **args)
        else:
            reason = (
                "POSITION_UNAVAILABLE"
                if f["observed"] >= f["usable_at"] + timedelta(seconds=60)
                else "STALE_POSITION"
            )
            if not await self.work.save_if_current(f, None, reason):
                self.work.schedule("RefreshEta", f["id"])


class CheckPickupJobHandler:
    def __init__(self, work: TrackingUnitOfWork) -> None:
        self.work = work

    async def run(self, claim: Row) -> None:
        f = await self.work.inputs(claim["order_id"])
        if (
            not f
            or f["offer_id"] != claim["inputs"]["offer_id"]
            or f["status"] != "READY"
            or not f["expected_pickup_at"]
        ):
            return
        if f["observed"] < f["expected_pickup_at"]:
            self.work.schedule("CheckPickup", f["id"], f["expected_pickup_at"], **claim["inputs"])
        elif not await self.work.save_if_current(f, None, "PICKUP_OVERDUE"):
            self.work.schedule("RefreshEta", f["id"])
