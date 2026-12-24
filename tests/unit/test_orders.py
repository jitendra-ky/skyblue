from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tomato.orders.rules import OrderRules, PricingRules
from tomato.shared.exceptions import Refusal


def test_checkout() -> None:
    rules = PricingRules()
    line = {"menu_item_id": 11, "quantity": 1}
    lines = rules.normalize_lines([line, line | {"quantity": 2}])
    menu = dict(name="Lunch", price_minor=1250, restaurant_id=2, available=True)
    assert rules.quote(2, {11: menu}, lines).total_minor == 3750
    for value in (True, 0, -1, 1.5, 2**31, "1"):
        with pytest.raises(Refusal):
            rules.normalize_lines([line | {"quantity": value}])
    for change in (
        dict(restaurant_id=3),
        dict(available=False),
        dict(price_minor=0),
        dict(price_minor=2**62),
    ):
        with pytest.raises(Refusal):
            rules.quote(2, {11: menu | change}, lines)


@pytest.mark.parametrize(("paid", "seconds"), [(False, 600), (True, 300)])
def test_cutoff(paid: bool, seconds: int) -> None:
    start = datetime.now(UTC)
    order = dict(status="PLACED", placed_at=start, paid_at=start if paid else None)
    due = start + timedelta(seconds=seconds)
    for delta in (-1, 0, 1):
        assert bool(OrderRules().due_reason(order, due + timedelta(microseconds=delta))) == (
            delta >= 0
        )
