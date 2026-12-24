from __future__ import annotations

import asyncio
import json
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Any

from sqlalchemy import Result, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import TextClause

from tomato.adapters.postgres.database import Database
from tomato.runner.registry import Job
from tomato.shared.exceptions import Refusal, RetryTransaction
from tomato.shared.types import Row


@lru_cache(maxsize=256)
def statement(sql: str) -> TextClause:
    """Reuse immutable SQL templates. Parameters are bound only at execution."""
    return text(sql)


@dataclass
class Transaction:
    session: AsyncSession
    pending: dict[tuple[str, str], Row] = field(default_factory=dict)

    async def flush(self) -> None:
        if not self.pending:
            return
        await self.session.execute(
            statement("""
            INSERT INTO jobs(queue,kind,order_id,rider_id,work_key,due_at,inputs)
            SELECT queue,kind,order_id,rider_id,work_key,coalesce(due_at,clock_timestamp()),inputs
            FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS x(queue text,kind text,order_id bigint,
            rider_id bigint,work_key text,due_at timestamptz,inputs jsonb)
            ORDER BY queue,work_key
            ON CONFLICT(queue,work_key) WHERE state='PENDING' DO UPDATE
            SET due_at=least(jobs.due_at,excluded.due_at), inputs=excluded.inputs
        """),
            {"rows": json.dumps(list(self.pending.values()), default=str)},
        )
        self.pending.clear()


class SqlUnitOfWork:
    def __init__(self, tx: Transaction) -> None:
        self.tx = tx

    async def execute(self, sql: str, **values: object) -> Result[Any]:
        return await self.tx.session.execute(statement(sql), values)

    async def one(self, sql: str, **values: object) -> Row | None:
        row = (await self.execute(sql, **values)).mappings().one_or_none()
        return dict(row) if row is not None else None

    async def required(self, sql: str, **values: object) -> Row:
        return dict((await self.execute(sql, **values)).mappings().one())

    async def all(self, sql: str, **values: object) -> list[Row]:
        return [dict(row) for row in (await self.execute(sql, **values)).mappings()]

    async def now(self) -> datetime:
        return await self.tx.session.scalar(text("select clock_timestamp()"))

    def schedule(self, kind: str, target: int, due: datetime | None = None, **inputs: int) -> None:
        row = Job(kind, target, due, inputs).row()
        key = row["queue"], row["work_key"]
        previous = self.tx.pending.get(key)
        if previous:
            before = previous["due_at"]
            row["due_at"] = min(before, due) if before and due else None
        self.tx.pending[key] = row

    async def change(
        self,
        order_id: int,
        event: str,
        at: datetime,
        actor: int | None = None,
        facts: Row | None = None,
        *,
        initial: bool = False,
    ) -> int:
        # One material revision and its evidence are committed with the business write.
        result = await self.required(
            """
          WITH changed AS (
            UPDATE orders SET revision=revision+:bump WHERE id=:oid RETURNING revision
          ) INSERT INTO order_events(order_id,revision,event_type,happened_at,actor_id,facts)
          SELECT :oid,revision,:event,:at,:actor,cast(:facts as jsonb) FROM changed RETURNING revision
        """,
            oid=order_id,
            bump=int(not initial),
            event=event,
            at=at,
            actor=actor,
            facts=json.dumps(facts or {}, default=str),
        )
        self.schedule("AssessDelay", order_id)
        return result["revision"]


async def transact[T](db: Database, operation: Callable[[Transaction], Awaitable[T]]) -> T:
    for attempt in range(3):
        try:
            async with db.sessions.begin() as session:
                tx = Transaction(session)
                result = await operation(tx)
                await tx.flush()
            # Some refusals (e.g. expiry) require the preceding cleanup to commit.
            if isinstance(result, Refusal):
                raise result
            return result
        except (DBAPIError, RetryTransaction) as exc:
            if isinstance(exc, DBAPIError) and getattr(exc.orig, "sqlstate", None) not in {
                "40P01",
                "40001",
            }:
                raise
            if attempt == 2:
                raise Refusal(503, "RETRY_TRANSACTION") from exc
            await asyncio.sleep(random.uniform(0.002, 0.02) * (attempt + 1))
    raise Refusal(503, "RETRY_TRANSACTION")
