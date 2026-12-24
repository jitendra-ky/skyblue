from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tomato.shared.types import Row
from tomato.tracking.handlers import cursor
from tomato.tracking.rules import DistanceEstimator, TrackingRules


def test_worked_route() -> None:
    at = datetime(2026, 12, 21, 12, 1, tzinfo=UTC)
    route = dict(active_load=1, to_kitchen=1250, to_customer=3750, direct=3750, status="READY")
    before = DistanceEstimator().estimate(route, at)
    assert before is not None
    eta, pickup = before
    assert pickup == at + timedelta(minutes=7)
    assert eta == at + timedelta(minutes=22)
    route["status"] = "PICKED_UP"
    after = DistanceEstimator().estimate(route, at + timedelta(minutes=9))
    assert after and after[0] == at + timedelta(minutes=24)
    slower = DistanceEstimator(speed=12).estimate(
        route | {"direct": 2500}, at + timedelta(minutes=14)
    )
    assert slower and slower[0] == at + timedelta(minutes=29)
    assert not DistanceEstimator(speed=0).estimate(route, at)
    assert not DistanceEstimator().estimate(route | {"active_load": 2}, at)


def test_time_only_visibility() -> None:
    at = datetime.now(UTC)
    f = dict(
        id=1,
        status="PICKED_UP",
        total_minor=1250,
        offer_id=1,
        assignment_offer_id=1,
        gps_revision=3,
        position_revision=3,
        active_load=1,
        current_eta=at + timedelta(minutes=5),
        estimated_at=at,
        received_at=at,
        usable_at=at,
        revision=100,
        lat=0,
        lng=0,
    )

    def read(age: float) -> Row:
        return TrackingRules().project(f, at + timedelta(seconds=age))

    assert read(14.999)["eta"]
    assert read(15)["position"]["age_seconds"] == 15 and not read(15)["eta"]
    assert read(59.999)["position"]
    assert not read(60)["position"]
    assert cursor(read(14)) < cursor(read(15)) < cursor(read(60))
