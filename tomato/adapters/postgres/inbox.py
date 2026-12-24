from __future__ import annotations

import asyncio

from tomato.shared.types import Row

from .database import Database
from .dispatch import SqlInboxReader
from .unit_of_work import SqlUnitOfWork, Transaction


class InboxLookup:
    """Combine pending polls on one API loop. Never cache a finished account read."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.ids: set[int] = set()
        self.pending: asyncio.Task[dict[int, Row]] | None = None

    async def lookup(self, actor_id: int) -> Row | None:
        self.ids.add(actor_id)
        if self.pending is None:
            self.pending = asyncio.create_task(self.fetch())
        # Disconnecting clients cannot cancel another rider's poll.
        rows = await asyncio.shield(self.pending)
        return rows.get(actor_id)

    async def fetch(self) -> dict[int, Row]:
        await asyncio.sleep(0.02)
        ids, self.ids = list(self.ids), set()
        self.pending = None
        async with self.db.reads() as session:
            rows = await SqlUnitOfWork(Transaction(session)).all(
                """SELECT a.id,a.role,EXISTS(SELECT FROM offers
                   WHERE rider_id=a.id AND state='OPEN') pending
                   FROM actors a WHERE enabled AND a.id=ANY(:ids)""",
                ids=ids,
            )
        return {r["id"]: r for r in rows}


class InboxPoll:
    """One request. Resolve active account and empty inbox at the same snapshot."""

    def __init__(self, lookup: InboxLookup) -> None:
        self.lookup = lookup
        self.empty_for: int | None = None

    async def enabled_actor(self, actor_id: int) -> Row | None:
        actor = await self.lookup.lookup(actor_id)
        if actor and not actor["pending"]:
            self.empty_for = actor_id
        return actor

    async def current_offers(self, rider_id: int) -> list[Row]:
        if rider_id == self.empty_for:
            return []
        async with self.lookup.db.reads() as session:
            return await SqlInboxReader(Transaction(session)).current_offers(rider_id)
