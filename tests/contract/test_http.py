import hmac
import json
import time
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.api import create_app
from tomato.bootstrap import Application
from tomato.config import Settings
from tomato.shared.types import Row

pytestmark = pytest.mark.anyio


@pytest.fixture
async def client(settings: Settings, db: Database) -> AsyncGenerator[AsyncClient, None]:
    api = create_app(settings)
    async with (
        api.router.lifespan_context(api),
        AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as c,
    ):
        yield c


def bearer(profile: Row) -> dict[str, str]:
    return {"Authorization": "Bearer " + profile["token"]}


async def test_contract(client: AsyncClient, app: Application, settings: Settings) -> None:
    assert (await client.get("/docs")).status_code == 200
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert len(paths) == 10 and "/api/eval/actors" in paths
    limited = {
        path
        for path, methods in paths.items()
        if any("429" in method["responses"] for method in methods.values())
    }
    assert limited == {"/api/support/ask"}
    refusal = paths["/api/support/ask"]["post"]["responses"]["429"]
    assert refusal["headers"]["Retry-After"]["schema"]["minimum"] == 1
    people = (
        await client.post(
            "/api/eval/actors",
            json=dict(
                customers=1, restaurants=1, riders=1, rider_capacity=2, near=dict(lat=12, lng=77)
            ),
        )
    ).json()
    assert set(people) == {"customers", "riders", "restaurants"}
    rider = people["riders"][0]
    kitchen = people["restaurants"][0]
    assert set(rider) == {"token", "capacity", "id"} and set(kitchen) == {"token", "id"}
    customer = bearer(people["customers"][0])
    key = customer | {"Idempotency-Key": "test"}
    post = dict(
        restaurant_id=kitchen["id"],
        items=[dict(menu_item_id=kitchen["id"] + "1", quantity=1)],
        dropoff=dict(lat=12, lng=77.1),
    )
    for expected in (201, 200):
        r = await client.post("/api/orders", headers=key, json=post)
        assert r.status_code == expected, r.text
    oid = r.json()["id"]
    assert r.json() == dict(id=oid, status="PLACED", total=1250)
    order = "/api/orders/" + oid
    path = "/api/riders/" + rider["id"]
    assert (await client.get(order, headers=bearer(kitchen))).status_code == 404
    event = dict(id="pay", type="payment.succeeded", data=dict(order_id=oid, amount=1250))
    raw = json.dumps(event).encode()
    ts = str(int(time.time()))
    sig = (
        "t=" + ts + ",v1=" + hmac.digest(b"test-webhook", ts.encode() + b"." + raw, "sha256").hex()
    )
    hook = "/api/payments/webhook"
    assert (
        await client.post(hook, content=raw, headers=[("X-Signature", sig)] * 2)
    ).status_code == 401
    for expected in (200, 409):
        assert (
            await client.post(hook, content=raw, headers={"X-Signature": sig})
        ).status_code == expected

    async def transition(person: Row, status: str) -> None:
        response = await client.post(
            order + "/status", headers=bearer(person), json=dict(status=status)
        )
        assert response.status_code == 200 and response.json()["status"] == status

    await transition(kitchen, "ACCEPTED")
    await transition(kitchen, "READY")
    assert (
        await client.post(path + "/location", headers=bearer(rider), json={"lat": 12, "lng": 77})
    ).json()["accepted"]
    await app.runner.run_once("DISPATCH")
    (offer,) = (await client.get(path + "/offers", headers=bearer(rider))).json()["offers"]
    assert set(offer) == {"offer_id", "order_id"}
    assert (
        await client.post(path + "/offers/" + offer["offer_id"] + "/accept", headers=bearer(rider))
    ).status_code == 200
    receipt = (await client.get(order, headers=bearer(kitchen))).json()
    assert receipt["status"] == "READY" and "position" not in receipt and "dropoff" not in receipt
    assert (await client.get(order, headers=bearer(rider))).json()["pickup"] == {
        "lat": 12,
        "lng": 77,
    }
    await transition(rider, "PICKED_UP")
    support = await client.post(
        "/api/support/ask", json={"order_id": oid, "question": "Where is it?"}, headers=customer
    )
    assert support.json()["status"] == "PICKED_UP"
    assert (await client.get(order, headers=customer)).json()["status"] == "PICKED_UP"
    await transition(rider, "DELIVERED")
    assert (await client.get(order, headers=bearer(rider))).status_code == 404
    terminal = (await client.get(order, headers=customer)).json()
    assert terminal["position"] is None and terminal["eta"] is None
    stream = await client.get(order + "/track", headers=customer)
    assert stream.headers["content-type"].startswith("text/event-stream")
    assert stream.text.count("event: order") == 1 and '"status":"DELIVERED"' in stream.text
    assert '"position":null' in stream.text and '"eta":null' in stream.text


async def test_rejections(
    client: AsyncClient, profiles: Row, basket: Row, settings: Settings
) -> None:
    api = create_app(settings.model_copy(update={"eval_enabled": False}))
    assert "/api/eval/actors" not in api.openapi()["paths"]
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://test") as c:
        assert (await c.post("/api/eval/actors", json={})).status_code == 404
    customer = bearer(profiles["customers"][0])
    basket.pop("key")
    key = customer | {"Idempotency-Key": "test"}
    for headers, data, status in [
        ({}, basket, 401),
        (customer, basket, 400),
        (key, basket | {"total": 1}, 422),
        (key, basket | {"customer_id": "1"}, 422),
        (key, basket | {"items": [dict(menu_item_id=1, quantity=True)]}, 422),
        (bearer(profiles["riders"][0]) | {"Idempotency-Key": "a"}, basket, 403),
    ]:
        r = await client.post("/api/orders", json=data, headers=headers)
        assert r.status_code == status, r.text
        assert set(r.json()["error"]) == {"code", "message", "request_id"}


async def test_empty_inbox_checks_actor_on_every_poll(
    client: AsyncClient, db: Database, profiles: Row
) -> None:
    rider, other = profiles["riders"]
    path = f"/api/riders/{rider['id']}/offers"
    assert (await client.get(path, headers=bearer(rider))).json() == {"offers": []}
    assert (await client.get(path, headers=bearer(other))).status_code == 404
    assert (await client.get(path, headers=bearer(profiles["customers"][0]))).status_code == 403
    async with db.sessions.begin() as s:
        await s.execute(
            text("UPDATE actors SET enabled=false WHERE id=:id"), {"id": int(rider["id"])}
        )
    assert (await client.get(path, headers=bearer(rider))).status_code == 401
