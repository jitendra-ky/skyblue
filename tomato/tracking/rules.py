from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Protocol

from tomato.shared.types import Row

TERMINAL = {"CANCELLED", "DELIVERED"}


def progress(f: Row) -> str:
    if f["status"] == "PLACED":
        return "WAITING_FOR_RESTAURANT" if f["paid_at"] else "AWAITING_PAYMENT"
    if f["status"] == "READY":
        return "ASSIGNED" if f["offer_id"] else "FINDING_RIDER"
    return "PREPARING" if f["status"] == "ACCEPTED" else f["status"]


class TrackingRules:
    def visible_tracking(self, f: Row, as_of: datetime) -> Row:
        live: Row = dict(
            position=None, eta=None, estimated_at=None, freshness=None, eta_unavailable_reason=None
        )
        if not f.get("offer_id") or f["status"] in TERMINAL:
            return live
        t = f.get("usable_at")
        age = (as_of - t).total_seconds() if t else None
        if age is None or age < 0 or age >= 60 or f.get("lat") is None:
            return live | dict(
                freshness="UNAVAILABLE", eta_unavailable_reason="POSITION_UNAVAILABLE"
            )
        live.update(
            position=dict(
                lat=f["lat"],
                lng=f["lng"],
                observed_at=t,
                age_seconds=int(age),
                time_source="RECEIPT" if t == f["received_at"] else "OBSERVATION",
            ),
            freshness="FRESH",
        )
        if age >= 15:
            return live | dict(freshness="LAST_KNOWN", eta_unavailable_reason="STALE_POSITION")
        if f["status"] == "READY" and f["expected_pickup_at"] and as_of >= f["expected_pickup_at"]:
            return live | dict(eta_unavailable_reason="PICKUP_OVERDUE")
        if f["active_load"] > 1:
            return live | dict(eta_unavailable_reason="UNKNOWN_STOP_ORDER")
        if (
            f["assignment_offer_id"] != f["offer_id"]
            or f["position_revision"] != f["gps_revision"]
            or not f["current_eta"]
        ):
            return live | dict(eta_unavailable_reason=f["unavailable_reason"] or "CALCULATING")
        if as_of >= f["current_eta"]:
            return live | dict(eta_unavailable_reason="ESTIMATE_ELAPSED")
        return live | dict(eta=f["current_eta"], estimated_at=f["estimated_at"])

    def project(self, f: Row, as_of: datetime) -> Row:
        return dict(
            id=str(f["id"]),
            status=f["status"],
            progress=progress(f),
            total=f["total_minor"],
            revision=f["revision"],
            as_of=as_of,
            **self.visible_tracking(f, as_of),
        )


class EtaEstimator(Protocol):
    def estimate(self, route: Row, at: datetime) -> tuple[datetime, datetime | None] | None: ...


class DistanceEstimator:
    def __init__(self, speed: float = 18, factor: float = 1.2, allowance: float = 120) -> None:
        self.speed = speed
        self.factor = factor
        self.allowance = allowance

    def estimate(self, route: Row, at: datetime) -> tuple[datetime, datetime | None] | None:
        if self.speed <= 0 or self.factor <= 0 or route["active_load"] != 1:
            return None
        before = route["status"] == "READY"
        legs = [route["to_kitchen"], route["to_customer"]] if before else [route["direct"]]
        if any(d is None or d < 0 or not math.isfinite(d) for d in legs):
            return None
        seconds_per_metre = self.factor * 3.6 / self.speed
        pickup = (
            at + timedelta(seconds=legs[0] * seconds_per_metre + self.allowance) if before else None
        )
        return (pickup or at) + timedelta(seconds=legs[-1] * seconds_per_metre), pickup
