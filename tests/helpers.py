from __future__ import annotations

from datetime import UTC, datetime

from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.payments.types import VerifiedPaymentEvent
from tomato.shared.types import Row


async def ready(app: Application, people: list[Principal], basket: Row, key: str = "lunch") -> int:
    buyer, kitchen, *_ = people
    _, order = await app.call(lambda h: h.place.handle(buyer, basket | {"key": key}))
    oid = int(order["id"])
    event = VerifiedPaymentEvent("pay" + key, oid, order["total"], datetime.now(UTC))
    assert await app.call(lambda h: h.pay.handle(event)) == "APPLIED"
    await app.call(lambda h: h.status.handle(kitchen, oid, "ACCEPTED"))
    await app.call(lambda h: h.status.handle(kitchen, oid, "READY"))
    return oid


async def ping(app: Application, rider: Principal, lng: float = 77, lat: float = 12) -> Row:
    return await app.call(lambda h: h.report.handle(rider, rider.id, dict(lat=lat, lng=lng)))


async def offers(app: Application, rider: Principal) -> list[int]:
    result = await app.call(lambda h: h.offers.handle(rider, rider.id))
    return [int(o["offer_id"]) for o in result["offers"]]


async def assign(app: Application, people: list[Principal], basket: Row) -> int:
    rider = people[2]
    await ping(app, rider)
    oid = await ready(app, people, basket)
    await app.runner.run_once("DISPATCH")
    (offer,) = await offers(app, rider)
    await app.call(lambda h: h.accept.handle(rider, rider.id, offer))
    return oid
