import json
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from scripts import monitor
from scripts.verify_deployment import verify
from tomato.api import create_app
from tomato.config import Settings


def test_monitor_thresholds() -> None:
    assert monitor.Health(40, 24, 29, 0).ok
    assert not monitor.Health(40, 23, 0, 0).ok
    assert not monitor.Health(40, 48, 30, 0).ok
    assert not monitor.Health(40, 48, 0, 1).ok


def test_monitor_hides_connection_details(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unavailable() -> monitor.Health:
        raise ConnectionError("sensitive connection string")

    monkeypatch.setattr(monitor, "check", unavailable)
    assert monitor.main() == 1
    result = capsys.readouterr()
    assert json.loads(result.out) == {"ok": False, "error": "ConnectionError"}
    assert not result.err


@pytest.mark.anyio
async def test_failed_spatial_probe_is_unhealthy(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(Settings(_env_file=None, enable_model=False))
    monkeypatch.setattr(app.state.db, "health", AsyncMock(return_value=False))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"


@pytest.mark.anyio
async def test_verifier_requires_clean_https_origin() -> None:
    for url in ("http://example.org", "https://example.org/path", "https://user@example.org"):
        with pytest.raises(ValueError, match="HTTPS origin"):
            await verify(url)
