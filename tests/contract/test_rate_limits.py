import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import jwt
import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.api import create_app
from tomato.config import Settings
from tomato.shared.types import Row

pytestmark = pytest.mark.anyio
SUPPORT = "/api/support/ask"


@asynccontextmanager
async def api_client(
    settings: Settings, model: AsyncMock | None = None
) -> AsyncIterator[AsyncClient]:
    api = create_app(settings)
    api.state.services.ask.model = model
    async with (
        api.router.lifespan_context(api),
        AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as client,
    ):
        yield client


def bearer(profile: Row) -> dict[str, str]:
    return {"Authorization": "Bearer " + profile["token"]}


async def place(client: AsyncClient, customer: Row, basket: Row, key: str) -> Row:
    response = await client.post(
        "/api/orders",
        headers=bearer(customer) | {"Idempotency-Key": key},
        json={k: v for k, v in basket.items() if k != "key"},
    )
    assert response.status_code == 201
    return {"order_id": response.json()["id"], "question": "Where is my order?"}


async def test_shared_support_burst(
    settings: Settings, db: Database, profiles: Row, basket: Row
) -> None:
    customer, other = profiles["customers"]
    headers = bearer(customer)
    model = AsyncMock()
    model.request_tools.return_value = ["get_order_snapshot"]
    model.explain.return_value = ""
    async with api_client(settings, model) as first, api_client(settings, model) as second:
        question = await place(first, customer, basket, "one")
        barrier = asyncio.Barrier(6)

        async def ask(client: AsyncClient) -> Response:
            await barrier.wait()
            return await client.post(SUPPORT, headers=headers, json=question)

        responses = await asyncio.gather(*(ask(c) for c in (first, second) * 3))
        assert sorted(r.status_code for r in responses) == [200] * 5 + [429]
        rejected = next(r for r in responses if r.status_code == 429)
        error = rejected.json()["error"]
        assert set(error) == {"code", "message", "request_id"}
        assert error["code"] == "RATE_LIMITED"
        assert 1 <= int(rejected.headers["Retry-After"]) <= 10
        assert model.request_tools.await_count == model.explain.await_count == 5
        async with db.sessions() as session:
            assert await session.scalar(text("SELECT count(*) FROM support_tool_calls")) == 10

        # An empty support budget must not block checkout, order reads or another actor.
        another = await place(second, customer, basket, "two")
        order = "/api/orders/" + another["order_id"]
        assert (await second.get(order, headers=headers)).status_code == 200
        own = await place(first, other, basket, "one")
        assert (await first.post(SUPPORT, headers=bearer(other), json=own)).status_code == 200

    # Renewing a token or switching orders cannot reset this actor's budget.
    assert settings.jwt_secret
    secret = settings.jwt_secret.get_secret_value()
    claims = jwt.decode(
        customer["token"], secret, algorithms=["HS256"], audience=settings.jwt_audience
    )
    renewed = jwt.encode(claims | {"exp": claims["exp"] + 60}, secret, algorithm="HS256")
    async with api_client(settings) as restarted:
        r = await restarted.post(
            SUPPORT, headers={"Authorization": "Bearer " + renewed}, json=another
        )
        assert r.status_code == 429


async def test_support_limit_auth_and_switch(
    settings: Settings, db: Database, profiles: Row, basket: Row
) -> None:
    customer = profiles["customers"][0]
    headers = bearer(customer)
    policy = settings.model_copy(
        update={"support_rate_limit_burst": 1, "support_rate_limit_refill_seconds": 60}
    )
    async with api_client(policy) as client:
        question = await place(client, customer, basket, "one")
        rider = bearer(profiles["riders"][0])
        assert (await client.post(SUPPORT, json=question)).status_code == 401
        assert (await client.post(SUPPORT, json=question, headers=rider)).status_code == 403
        assert (await client.post(SUPPORT, json={}, headers=headers)).status_code == 422
        async with db.sessions() as session:
            assert await session.scalar(text("SELECT count(*) FROM rate_limit_buckets")) == 0
        assert (await client.post(SUPPORT, json=question, headers=headers)).status_code == 200
        denied = await client.post(SUPPORT, json=question, headers=headers)
        assert denied.status_code == 429
        assert 10 < int(denied.headers["Retry-After"]) <= 60

    disabled = policy.model_copy(update={"support_rate_limit_enabled": False})
    async with api_client(disabled) as client:
        assert (await client.post(SUPPORT, json=question, headers=headers)).status_code == 200


async def test_admission_precedes_order_lookup(
    settings: Settings, profiles: Row, basket: Row
) -> None:
    customer, other = profiles["customers"]
    policy = settings.model_copy(update={"support_rate_limit_burst": 1})
    async with api_client(policy) as client:
        question = await place(client, customer, basket, "private")
        for status in (404, 429):
            response = await client.post(SUPPORT, headers=bearer(other), json=question)
            assert response.status_code == status
        assert (
            await client.post(SUPPORT, headers=bearer(customer), json=question)
        ).status_code == 200
