from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Protocol

from tomato.adapters.postgres.unit_of_work import Transaction
from tomato.runner.registry import QUEUES, validate
from tomato.shared.exceptions import LostClaim
from tomato.shared.types import Row

log = logging.getLogger(__name__)


class JobHandler(Protocol):
    async def run(self, claim: Row) -> None: ...


class JobQueue(Protocol):
    async def claim_due(self, queue: str, limit: int) -> list[Row]: ...
    async def guard(self, tx: Transaction, claim: Row) -> None: ...
    async def finish(self, tx: Transaction, claim: Row) -> None: ...
    async def fail(self, claim: Row, code: str, permanent: bool) -> None: ...
    async def reconcile(self) -> None: ...


class JobRunner:
    def __init__(
        self,
        queue: JobQueue,
        transaction: Callable[[Callable[[Transaction], Awaitable[None]]], Awaitable[None]],
        registry: Callable[[Transaction], dict[str, JobHandler]],
    ) -> None:
        self.queue = queue
        self.transaction = transaction
        self.registry = registry

    async def execute(self, claim: Row) -> None:
        async def apply(tx: Transaction) -> None:
            await self.queue.guard(tx, claim)
            await self.registry(tx)[claim["kind"]].run(claim)
            await self.queue.finish(tx, claim)

        try:
            try:
                validate(claim)
                await self.transaction(apply)
            except LostClaim:
                return
            except Exception as exc:
                await self.queue.fail(
                    claim, type(exc).__name__, isinstance(exc, (KeyError, ValueError, TypeError))
                )
        except LostClaim:
            return

    async def run_once(self, name: str, limit: int = 12) -> int:
        batch = await self.queue.claim_due(name, limit)
        await asyncio.gather(*(self.execute(c) for c in batch))
        return len(batch)

    async def serve(self) -> None:
        # Bound each queue independently so a burst of assessment work leaves
        # connections available for expiring invitations and new dispatches.
        budgets = {"DISPATCH": 8, "DEADLINES": 6, "ETA": 4, "OPERATIONS": 2}

        async def poll(name: str | None) -> None:
            while True:
                try:
                    if name is None:
                        await self.queue.reconcile()
                    elif await self.run_once(name, limit=budgets[name]):
                        continue
                    await asyncio.sleep(
                        5 if name is None else 0.075 if name == "DISPATCH" else 0.15
                    )
                except Exception as exc:
                    log.error(
                        "worker temporarily unavailable queue=%s error=%s", name, type(exc).__name__
                    )
                    await asyncio.sleep(1)

        async with asyncio.TaskGroup() as group:
            for name in (*QUEUES, None):
                group.create_task(poll(name))
