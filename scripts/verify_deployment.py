"""Exercise all ten public routes with a synthetic evaluation delivery over HTTPS."""

import argparse
import asyncio
import hmac
import json
import math
import time
from collections.abc import AsyncIterator
from uuid import uuid4

from httpx import URL, AsyncClient, Response

from tomato.shared.types import OrderStatus, PaymentOutcome, Row

EVALUATION_KEY = b"whsec_aiopen_r2_test"


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def data(response: Response) -> Row:
    response.raise_for_status()
    return response.json()


async def frame(lines: AsyncIterator[str], status: OrderStatus, *, lng: float | None = None) -> Row:
    async with asyncio.timeout(20):
        async for line in lines:
            if line.startswith("data: "):
                event = json.loads(line[6:])
                if event["status"] != status:
                    continue
                if lng is None or (
                    event["position"]
                    and math.isclose(event["position"]["lng"], lng)
                    and event["eta"]
                ):
                    return event
    raise RuntimeError("SSE closed before " + status)


async def verify_support_limit(client: AsyncClient, customer: dict[str, str], oid: str) -> int:
    """Check the default five-request burst with a full customer bucket."""

    async def ask() -> Response:
        return await client.post(
            "/api/support/ask",
            headers=customer,
            json={"order_id": oid, "question": "Where is my order?"},
        )

    responses = await asyncio.gather(*(ask() for _ in range(6)))
    check(sorted(r.status_code for r in responses) == [200] * 5 + [429], "support burst")
    rejected = next(r for r in responses if r.status_code == 429)
    check(rejected.json()["error"]["code"] == "RATE_LIMITED", "support limit error")
    wait = int(rejected.headers["Retry-After"])
    check(1 <= wait <= 10, "support retry delay")
    check(data(await client.get("/api/orders/" + oid, headers=customer))["id"] == oid, "order read")
    await asyncio.sleep(wait)
    check(data(await ask())["order_id"] == oid, "support refill")
    return wait


async def verify(base: str, *, check_rate_limit: bool = False) -> None:
    url = URL(base)
    if (
        url.scheme != "https"
        or not url.host
        or url.userinfo
        or url.path != "/"
        or url.query
        or url.fragment
    ):
        raise ValueError("Pass the HTTPS origin of the evaluator")
    async with AsyncClient(base_url=url, trust_env=False, timeout=25) as client:
        check(data(await client.get("/health")) == {"status": "ok"}, "API not ready")
        docs = await client.get("/docs")
        docs.raise_for_status()
        root = await client.get("/")
        root.raise_for_status()
        check("SwaggerUIBundle" in docs.text and root.content == docs.content, "Swagger at origin")
        paths = data(await client.get("/openapi.json"))["paths"]
        check(len(paths) == 10 and "/api/eval/actors" in paths, "evaluation contract disabled")
        check((await client.get("/api/orders/1")).status_code == 401, "missing authorization check")
        # Separate back-to-back runs from riders still online at a prior pickup.
        key = uuid4().hex
        lat = 12 + int(key[:4], 16) / 65536
        near = {"lat": lat, "lng": 77.0}
        accounts = data(
            await client.post(
                "/api/eval/actors",
                json={
                    "riders": 1,
                    "customers": 1,
                    "restaurants": 1,
                    "near": near,
                    "rider_capacity": 2,
                },
            )
        )

        def auth(group: str) -> dict[str, str]:
            return {"Authorization": "Bearer " + accounts[group][0]["token"]}

        customer, kitchen, rider = map(auth, ("customers", "restaurants", "riders"))
        restaurant = accounts["restaurants"][0]["id"]
        rider_path = "/api/riders/" + accounts["riders"][0]["id"]
        headers = customer | {"Idempotency-Key": key}
        basket = {
            "restaurant_id": restaurant,
            "items": [{"menu_item_id": restaurant + "1", "quantity": 1}],
            "dropoff": {"lat": lat + 0.02, "lng": 77.02},
        }
        order = data(await client.post("/api/orders", headers=headers, json=basket))
        oid = order["id"]
        order_path = "/api/orders/" + oid
        check(order["status"] == OrderStatus.PLACED and order["total"] == 1250, "quote")
        replay = await client.post("/api/orders", headers=headers, json=basket)
        check(replay.status_code == 200 and data(replay) == order, "checkout replay")
        raw = json.dumps(
            {
                "id": "smoke-" + key,
                "type": "payment.succeeded",
                "data": {"order_id": oid, "amount": order["total"]},
            }
        ).encode()
        ts = str(int(time.time()))
        digest = hmac.digest(EVALUATION_KEY, ts.encode() + b"." + raw, "sha256").hex()
        hook = "/api/payments/webhook"
        signed = {"X-Signature": f"t={ts},v1={digest}", "Content-Type": "application/json"}
        altered = await client.post(hook, content=raw + b" ", headers=signed)
        check(altered.status_code == 401, "altered webhook")
        paid = data(await client.post(hook, content=raw, headers=signed))
        check(paid["outcome"] == PaymentOutcome.APPLIED, "payment")
        duplicate = await client.post(hook, content=raw, headers=signed)
        check(duplicate.status_code == 409, "payment replay")

        async def change(actor: dict[str, str], status: OrderStatus) -> None:
            result = data(
                await client.post(order_path + "/status", headers=actor, json={"status": status})
            )
            check(result["status"] == status, "transition " + status)

        await change(kitchen, OrderStatus.ACCEPTED)
        check(
            data(await client.post(rider_path + "/location", headers=rider, json=near))["accepted"],
            "ping",
        )
        async with client.stream("GET", order_path + "/track", headers=customer) as stream:
            stream.raise_for_status()
            lines = stream.aiter_lines()
            await frame(lines, OrderStatus.ACCEPTED)
            start = time.monotonic()
            await change(kitchen, OrderStatus.READY)
            async with asyncio.timeout(25):
                while True:
                    inbox = data(await client.get(rider_path + "/offers", headers=rider))
                    offer = next((r for r in inbox["offers"] if r["order_id"] == oid), None)
                    if offer:
                        break
                    await asyncio.sleep(0.25)
            polled = time.monotonic() - start
            receipt = data(
                await client.post(
                    rider_path + "/offers/" + offer["offer_id"] + "/accept", headers=rider
                )
            )
            check(receipt["order_id"] == oid, "wrong assignment")
            await frame(lines, OrderStatus.READY, lng=near["lng"])
            await change(rider, OrderStatus.PICKED_UP)
            pickup = await frame(lines, OrderStatus.PICKED_UP, lng=near["lng"])
            halfway = {"lat": lat + 0.01, "lng": 77.01}
            ping = await client.post(rider_path + "/location", headers=rider, json=halfway)
            check(data(ping)["accepted"], "second ping")
            moved = await frame(lines, OrderStatus.PICKED_UP, lng=halfway["lng"])
            check(moved["eta"] != pickup["eta"], "ETA after movement")
            support = data(
                await client.post(
                    "/api/support/ask",
                    headers=customer,
                    json={"order_id": oid, "question": "Why is my order late?"},
                )
            )
            check(
                support["status"] == OrderStatus.PICKED_UP and bool(support["answer"]),
                "grounded support",
            )
            await change(rider, OrderStatus.DELIVERED)
            last = await frame(lines, OrderStatus.DELIVERED)
            check(last["position"] is None and last["eta"] is None, "live fields after closure")
            check(not any([line async for line in lines]), "missing terminal EOF")
        final = data(await client.get(order_path, headers=customer))
        check(final["status"] == OrderStatus.DELIVERED, "final order")
        reconnect = await client.get(order_path + "/track", headers=customer)
        reconnect.raise_for_status()
        check(
            reconnect.text.count("event: order") == 1 and '"status":"DELIVERED"' in reconnect.text,
            "reconnect",
        )
        summary: Row = dict(
            order_id=oid,
            status=final["status"],
            routes=len(paths),
            sse="movement, ETA, terminal and reconnect",
            poll_seconds=round(polled, 3),
        )
        if check_rate_limit:
            # Refill the one token used during pickup before testing a fresh burst.
            await asyncio.sleep(10)
            wait = await verify_support_limit(client, customer, oid)
            summary["support_rate_limit"] = dict(
                admitted=5, limited=1, retry_after=wait, refilled=True
            )
        print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "origin", help="Creates one real synthetic delivery on this evaluation service"
    )
    parser.add_argument(
        "--check-rate-limit",
        action="store_true",
        help="Send seven extra support requests to check the default burst and refill",
    )
    args = parser.parse_args()
    asyncio.run(verify(args.origin, check_rate_limit=args.check_rate_limit))
