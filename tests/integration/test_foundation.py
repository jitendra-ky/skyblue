from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from tomato.api import create_app
from tomato.config import Settings


@pytest.mark.anyio
async def test_health(settings: Settings) -> None:
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
