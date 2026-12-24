from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tomato.support.rules import DelayRules, wording


def test_order_101() -> None:
    t = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)

    def at(minutes: int) -> datetime:
        return t + timedelta(minutes=minutes)

    f = dict(
        progress="PICKED_UP",
        placed_at=at(-20),
        paid_at=at(-19),
        accepted_at=at(-17),
        ready_at=t,
        assigned_at=at(1),
        picked_up_at=at(10),
        delivered_at=None,
        cancelled_at=None,
        expected_pickup_at=at(8),
        first_eta=at(23),
        eta=at(30),
        as_of=at(26),
        freshness="FRESH",
    )
    rules = DelayRules()
    result = rules.assess_delay(f, dict(travel_shift=300))
    assert [result[k] for k in ("eta_shift_seconds", "past", "remaining")] == [420, 180, 240]
    assert [c["seconds"] for c in result["contributors"]] == [120, 300]
    assert "7 min later" in wording(f, result)[0]
    assert rules.assess_delay(f | {"as_of": at(23), "eta": at(22)}, {})["past"] == 0
    assert (
        rules.assess_delay(f | {"delivered_at": at(31), "eta": None}, {})["eta_shift_seconds"]
        == 480
    )
    assert rules.assess_delay(f | {"cancelled_at": at(24), "eta": None}, {})["past"] == 60
