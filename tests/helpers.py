from datetime import UTC, datetime

from tomato.payments.types import VerifiedPaymentEvent


async def ready(app, people, basket, key="lunch"):
    buyer, kitchen, *_ = people
    _, order = await app.call(lambda h: h.place.handle(buyer, basket | {"key": key}))
    oid = int(order["id"])
    event = VerifiedPaymentEvent("pay" + key, oid, order["total"], datetime.now(UTC))
    assert await app.call(lambda h: h.pay.handle(event)) == "APPLIED"
    await app.call(lambda h: h.status.handle(kitchen, oid, "ACCEPTED"))
    await app.call(lambda h: h.status.handle(kitchen, oid, "READY"))
    return oid


async def ping(app, rider, lng=77, lat=12):
    return await app.call(lambda h: h.report.handle(rider, rider.id, dict(lat=lat, lng=lng)))


async def offers(app, rider):
    result = await app.call(lambda h: h.offers.handle(rider, rider.id))
    return [int(o["offer_id"]) for o in result["offers"]]


async def assign(app, people, basket):
    rider = people[2]
    await ping(app, rider)
    oid = await ready(app, people, basket)
    await app.runner.run_once("DISPATCH")
    (offer,) = await offers(app, rider)
    await app.call(lambda h: h.accept.handle(rider, rider.id, offer))
    return oid
