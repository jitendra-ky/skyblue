import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from tomato.identity.contracts import Authorizer, Principal
from tomato.shared.exceptions import Refusal

from .contracts import OrderSnapshotReader
from .rules import TERMINAL, TrackingRules


class OrderStreamReader(Protocol):
    async def changed_views(self, cursors: dict[int, int]) -> dict: ...


def utcnow():
    return datetime.now(UTC)


def cursor(view):
    # Each threshold is monotonic even if the ETA passes during GPS silence.
    phase = {"LAST_KNOWN": 2, "UNAVAILABLE": 3}.get(view["freshness"], 0)
    if view["eta_unavailable_reason"] in {"PICKUP_OVERDUE", "ESTIMATE_ELAPSED"} and not phase:
        phase = 1
    return view["revision"], phase


@dataclass(eq=False)
class Subscription:
    principal: Principal
    facts: dict
    last: tuple
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(1))

    def replace(self, value):
        if self.queue.full():
            self.queue.get_nowait()
        self.queue.put_nowait(value)


class SubscriptionHub:
    def __init__(self, reader: OrderStreamReader, rules: TrackingRules, clock=utcnow):
        self.reader = reader
        self.rules = rules
        self.clock = clock
        self.subscribers = set()
        self.wake = asyncio.Event()

    def subscribe(self, principal, facts, last):
        sub = Subscription(principal, facts, last)
        self.subscribers.add(sub)
        self.wake.set()
        return sub

    def unsubscribe(self, sub):
        self.subscribers.discard(sub)

    def authorized(self, sub):
        p = sub.principal
        return p.id == sub.facts["customer_id"] and (
            not p.expires or self.clock().timestamp() < p.expires
        )

    async def tick(self):
        batch = tuple(self.subscribers)
        if not batch:
            return
        cursors = {}
        for sub in batch:
            f = sub.facts
            cursors[f["id"]] = min(cursors.get(f["id"], f["revision"]), f["revision"])
        try:
            changes = await self.reader.changed_views(cursors)
        except Exception:
            changes = dict.fromkeys(cursors)
        for sub in batch:
            f = changes.get(sub.facts["id"], sub.facts)
            if f is None or f["customer_id"] != sub.principal.id or not self.authorized(sub):
                sub.replace(None)
                self.unsubscribe(sub)
                continue
            if f["revision"] < sub.facts["revision"]:
                continue
            sub.facts = f
            view = self.rules.project(f, self.clock())
            if cursor(view) > sub.last:
                sub.replace(f)
            if f["status"] in TERMINAL:
                self.unsubscribe(sub)

    async def serve(self):
        while True:
            self.wake.clear()
            await self.tick()
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=0.5)
            except TimeoutError:
                pass

    async def stream(self, principal, facts):
        view = self.rules.project(facts, self.clock())
        if facts["status"] in TERMINAL:
            yield view
            return
        sub = self.subscribe(principal, facts, cursor(view))
        try:
            if not self.authorized(sub):
                return
            yield view
            while self.authorized(sub):
                try:
                    frame = await asyncio.wait_for(sub.queue.get(), timeout=12)
                except TimeoutError:
                    yield None
                    continue
                if frame is None or not self.authorized(sub):
                    return
                view = self.rules.project(frame, self.clock())
                if cursor(view) <= sub.last:
                    continue
                sub.last = cursor(view)
                yield view
                if view["status"] in TERMINAL:
                    return
        finally:
            self.unsubscribe(sub)


class TrackOrderHandler:
    def __init__(self, reader: OrderSnapshotReader, hub: SubscriptionHub, access: Authorizer):
        self.reader = reader
        self.hub = hub
        self.access = access

    async def handle(self, principal, order_id):
        if principal.role != "CUSTOMER":
            raise Refusal(403, "FORBIDDEN")
        view = await self.reader.read_snapshot(principal, order_id)
        self.access.require(principal, "track", view["relation"])
        return self.hub.stream(principal, view["relation"])
