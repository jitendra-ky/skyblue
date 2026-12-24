from scripts.scenarios import Scenario
from scripts.simulator import point, stats


def test_nearest_rank_and_percentiles() -> None:
    assert stats([]) == {"n": 0}
    assert stats(list(map(float, range(1, 101)))) == {
        "p50": 50,
        "p95": 95,
        "p99": 99,
        "max": 100,
        "n": 100,
    }
    locations = [point(i, 100) for i in range(100)]
    assert len({(p["lat"], p["lng"]) for p in locations}) == 100
    assert all(position != point(i, 100, 1) for i, position in enumerate(locations))
    assert Scenario.BURST.value == "burst"
