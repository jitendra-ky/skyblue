from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from tomato.identity.contracts import Authorizer, Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row

from .contracts import OrderSnapshotReader
from .rules import TERMINAL, TrackingRules


class OrderStreamReader(Protocol):
    async def changed_views(self, cursors: dict[int, int]) -> dict[int, Row | None]: ...


def utcnow() -> datetime:
    return datetime.now(UTC)


def cursor(view: Row) -> tuple[int, int]:
    # Each threshold is monotonic even if the ETA passes during GPS silence.
    phase = {"LAST_KNOWN": 2, "UNAVAILABLE": 3}.get(view["freshness"], 0)
    if view["eta_unavailable_reason"] in {"PICKUP_OVERDUE", "ESTIMATE_ELAPSED"} and not phase:
        phase = 1
    return view["revision"], phase


@dataclass(eq=False)
class Subscription:
    principal: Principal
    facts: Row
    last: tuple[int, int]
    queue: asyncio.Queue[Row | None] = field(default_factory=lambda: asyncio.Queue(1))

    def replace(self, value: Row | None) -> None:
        if self.queue.full():
            self.queue.get_nowait()
        self.queue.put_nowait(value)


class SubscriptionHub:
    def __init__(
        self,
        reader: OrderStreamReader,
        rules: TrackingRules,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.reader = reader
        self.rules = rules
        self.clock = clock
        self.subscribers: set[Subscription] = set()
        self.wake = asyncio.Event()

    def subscribe(self, principal: Principal, facts: Row, last: tuple[int, int]) -> Subscription:
        sub = Subscription(principal, facts, last)
        self.subscribers.add(sub)
        self.wake.set()
        return sub

    def unsubscribe(self, sub: Subscription) -> None:
        self.subscribers.discard(sub)

    def authorized(self, sub: Subscription) -> bool:
        p = sub.principal
        return p.id == sub.facts["customer_id"] and (
            not p.expires or self.clock().timestamp() < p.expires
        )

    async def tick(self) -> None:
        batch = tuple(self.subscribers)
        if not batch:
            return
        cursors: dict[int, int] = {}
        for sub in batch:
            previous = sub.facts
            cursors[previous["id"]] = min(
                cursors.get(previous["id"], previous["revision"]), previous["revision"]
            )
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

    async def serve(self) -> None:
        while True:
            self.wake.clear()
            await self.tick()
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=0.5)
            except TimeoutError:
                pass

    async def stream(self, principal: Principal, facts: Row) -> AsyncGenerator[Row | None, None]:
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
    def __init__(
        self, reader: OrderSnapshotReader, hub: SubscriptionHub, access: Authorizer
    ) -> None:
        self.reader = reader
        self.hub = hub
        self.access = access

    async def handle(self, principal: Principal, order_id: int) -> AsyncGenerator[Row | None, None]:
        if principal.role != "CUSTOMER":
            raise Refusal(403, "FORBIDDEN")
        view = await self.reader.read_snapshot(principal, order_id)
        self.access.require(principal, "track", view["relation"])
        return self.hub.stream(principal, view["relation"])
