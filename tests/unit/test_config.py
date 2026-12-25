from __future__ import annotations

import pytest
from pydantic import ValidationError

from tomato.config import Settings


def test_evaluation_default_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EVAL_ENABLED", raising=False)
    assert not Settings(_env_file=None).eval_enabled


def test_support_rate_limit_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPPORT_RATE_LIMIT_ENABLED", "false")
    monkeypatch.setenv("SUPPORT_RATE_LIMIT_BURST", "12")
    monkeypatch.setenv("SUPPORT_RATE_LIMIT_REFILL_SECONDS", "30")
    settings = Settings(_env_file=None)
    assert not settings.support_rate_limit_enabled
    assert settings.support_rate_limit_burst == 12
    assert settings.support_rate_limit_refill_seconds == 30

    monkeypatch.setenv("SUPPORT_RATE_LIMIT_BURST", "0")
    monkeypatch.setenv("SUPPORT_RATE_LIMIT_REFILL_SECONDS", "-1")
    with pytest.raises(ValidationError) as invalid:
        Settings(_env_file=None)
    assert {e["loc"][0] for e in invalid.value.errors()} == {
        "support_rate_limit_burst",
        "support_rate_limit_refill_seconds",
    }
