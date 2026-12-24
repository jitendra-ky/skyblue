from datetime import timedelta

from tomato.identity.contracts import Authorizer
from tomato.shared.exceptions import Refusal
from tomato.tracking.contracts import OrderSnapshotReader

from .effects import OrderEffects
from .ports import OrderUnitOfWork
from .rules import OrderRules, PricingRules


def receipt(row):
    return dict(id=str(row["id"]), status=row["status"], total=row["total_minor"])


class PlaceOrderHandler:
    def __init__(
        self, work: OrderUnitOfWork, pricing: PricingRules, rules: OrderRules, access: Authorizer
    ):
        self.work = work
        self.pricing = pricing
        self.rules = rules
        self.access = access

    async def handle(self, principal, command):
        self.access.require(principal, "place", {"customer_id": principal.id})
        key = command["key"]
        if not key.strip() or len(key) > 256:
            raise Refusal(400, "INVALID_KEY")
        lines = self.pricing.normalize_lines(command["items"])
        kitchen = command["restaurant_id"]
        point = command["dropoff"]
        fingerprint = self.pricing.fingerprint(kitchen, lines, point)
        previous = await self.work.find_by_key(principal.id, key)
        if previous:
            if fingerprint != previous["request_fingerprint"]:
                raise Refusal(409, "IDEMPOTENCY_CONFLICT")
            return 200, receipt(previous)
        pickup, menu = await self.work.menu_snapshot(kitchen, [k for k, _ in lines])
        total, items = self.pricing.quote(kitchen, menu, lines)
        order = await self.work.save(
            dict(
                customer=principal.id,
                kitchen=kitchen,
                key=key,
                fp=fingerprint,
                total=total,
                pickup=pickup,
                **point,
            ),
            items,
        )
        await self.work.change(
            order["id"], "PLACED", order["placed_at"], principal.id, initial=True
        )
        self.work.schedule("CheckPayment", order["id"], self.rules.pending_deadline(order))
        return 201, receipt(order)


class ChangeStatusHandler:
    def __init__(
        self, work: OrderUnitOfWork, rules: OrderRules, effects: OrderEffects, access: Authorizer
    ):
        self.work = work
        self.rules = rules
        self.effects = effects
        self.access = access

    async def handle(self, principal, order_id, target, reason=None):
        f = await self.work.lock_order(order_id)
        if not f:
            raise Refusal(404, "NOT_FOUND")
        prior = await self.work.replay(order_id, principal.id, target, reason)
        relation = f | {"rider_id": principal.id} if prior and principal.role == "RIDER" else f
        self.access.require(principal, target, relation)
        if prior:
            return receipt(f | {"status": target})
        if (await self.effects.expire_if_due(self.work, f, await self.work.now()))["status"] != f[
            "status"
        ]:
            return Refusal(409, "ORDER_EXPIRED")
        resolved = self.rules.transition(f, target, principal, reason)
        deadline = self.rules.pending_deadline(f)
        if target in {"CANCELLED", "DELIVERED"}:
            result = await self.effects.close_order(
                self.work, f, target, resolved, principal.id, reason, deadline
            )
        else:
            result = await self.work.apply_transition(f, target, None, deadline)
            if result:
                await self.effects.record_change(
                    self.work, order_id, target, result["at"], principal.id
                )
        if not result:
            await self.effects.expire_if_due(self.work, f, await self.work.now())
            return Refusal(409, "ORDER_EXPIRED")
        if target == "READY":
            self.work.schedule("FindRider", order_id, result["at"])
            self.work.schedule("CheckDispatchWait", order_id, result["at"] + timedelta(minutes=2))
        elif target == "PICKED_UP":
            self.work.schedule("RefreshEta", order_id)
        return receipt(f | {"status": target})


class GetOrderHandler:
    def __init__(self, reader: OrderSnapshotReader, access: Authorizer):
        self.reader = reader
        self.access = access

    async def handle(self, principal, order_id):
        view = await self.reader.read_snapshot(principal, order_id)
        self.access.require(principal, "read", view["relation"])
        return view["public"]
