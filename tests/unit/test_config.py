from __future__ import annotations

import pytest

from tomato.config import Settings


def test_evaluation_default_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVAL_ENABLED", raising=False)
    assert not Settings(_env_file=None).eval_enabled
