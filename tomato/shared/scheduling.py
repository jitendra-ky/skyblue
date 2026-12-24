from __future__ import annotations

from datetime import timedelta

from tomato.shared.types import Row
from tomato.shared.unit_of_work import UnitOfWork


def track_position(work: UnitOfWork, order_id: int, offer_id: int, position: Row) -> None:
    work.schedule("RefreshEta", order_id)
    for age in (15, 60):
        work.schedule(
            "CheckFreshness",
            order_id,
            position["usable_at"] + timedelta(seconds=age),
            offer_id=offer_id,
            position_revision=position["revision"],
            age=age,
        )
