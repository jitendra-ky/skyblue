from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tomato.riders.rules import RiderRules
from tomato.shared.exceptions import Refusal


def test_stationary_and_age() -> None:
    rules = RiderRules()
    t = datetime.now(UTC)
    ping = dict(lat=0, lng=0, source_sequence=10)
    p = rules.accept_sample(None, ping, t)
    assert rules.is_online(p, t + timedelta(seconds=59.999))
    assert not rules.is_online(p, t + timedelta(seconds=60))
    assert not rules.accept_sample(p, ping, t + timedelta(seconds=60))
    assert not rules.accept_sample(None, ping | {"captured_at": t - timedelta(seconds=60)}, t)
    resumed = rules.accept_sample(p, ping | {"source_sequence": 11}, t + timedelta(seconds=60))
    assert resumed and resumed["online_epoch"] == 2
    for invalid in ({"lat": float("nan")}, {"lng": 181}, {"captured_at": t + timedelta(seconds=6)}):
        with pytest.raises(Refusal):
            rules.accept_sample(None, ping | invalid, t)
