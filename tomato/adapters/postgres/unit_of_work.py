import asyncio
import json
import random
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from tomato.runner.registry import Job
from tomato.shared.exceptions import Refusal, RetryTransaction


@dataclass
class Transaction:
    session: AsyncSession
    pending: dict = field(default_factory=dict)

    async def flush(self):
        if not self.pending:
            return
        await self.session.execute(
            text("""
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
    def __init__(self, tx: Transaction):
        self.tx = tx

    async def execute(self, sql, **values):
        return await self.tx.session.execute(text(sql), values)

    async def one(self, sql, **values):
        row = (await self.execute(sql, **values)).mappings().one_or_none()
        return dict(row) if row is not None else None

    async def all(self, sql, **values):
        return [dict(row) for row in (await self.execute(sql, **values)).mappings()]

    async def now(self):
        return await self.tx.session.scalar(text("select clock_timestamp()"))

    def schedule(self, kind, target, due=None, **inputs):
        row = Job(kind, target, due, inputs).row()
        key = row["queue"], row["work_key"]
        previous = self.tx.pending.get(key)
        if previous:
            before = previous["due_at"]
            row["due_at"] = min(before, due) if before and due else None
        self.tx.pending[key] = row

    async def change(self, order_id, event, at, actor=None, facts=None, *, initial=False):
        # One material revision and its evidence are committed with the business write.
        result = await self.one(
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


async def transact(db, operation):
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
