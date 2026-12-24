import asyncio
import logging
from typing import Protocol

from tomato.runner.registry import QUEUES, validate
from tomato.shared.exceptions import LostClaim

log = logging.getLogger(__name__)


class JobQueue(Protocol):
    async def claim_due(self, queue, limit): ...
    async def guard(self, tx, claim): ...
    async def finish(self, tx, claim): ...
    async def fail(self, claim, code, permanent): ...
    async def reconcile(self): ...


class JobRunner:
    def __init__(self, queue: JobQueue, transaction, registry):
        self.queue = queue
        self.transaction = transaction
        self.registry = registry

    async def execute(self, claim):
        async def apply(tx):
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

    async def run_once(self, name, limit=12):
        batch = await self.queue.claim_due(name, limit)
        await asyncio.gather(*(self.execute(c) for c in batch))
        return len(batch)

    async def serve(self):
        async def poll(name):
            while True:
                try:
                    if name is None:
                        await self.queue.reconcile()
                    elif await self.run_once(name):
                        continue
                    await asyncio.sleep(5 if name is None else 0.15)
                except Exception as exc:
                    log.error(
                        "worker temporarily unavailable queue=%s error=%s", name, type(exc).__name__
                    )
                    await asyncio.sleep(1)

        async with asyncio.TaskGroup() as group:
            for name in (*QUEUES, None):
                group.create_task(poll(name))
