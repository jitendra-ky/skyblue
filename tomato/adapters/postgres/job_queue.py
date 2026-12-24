from __future__ import annotations

import logging
import random
from datetime import timedelta

from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.unit_of_work import SqlUnitOfWork, Transaction, transact
from tomato.shared.exceptions import LostClaim
from tomato.shared.types import Row

log = logging.getLogger(__name__)


class SqlJobQueue:
    def __init__(self, db: Database, lease: int = 10) -> None:
        self.db = db
        self.lease = lease

    async def claim_due(self, queue: str, limit: int = 12) -> list[Row]:
        async def claim(tx: Transaction) -> list[Row]:
            return await SqlUnitOfWork(tx).all(
                """
                WITH batch AS (SELECT id FROM jobs WHERE queue=:queue AND state='PENDING'
                    AND due_at<=statement_timestamp() ORDER BY due_at,id LIMIT :n FOR UPDATE SKIP LOCKED)
                UPDATE jobs SET state='RUNNING',claim_token=gen_random_uuid(),
                    lease_until=clock_timestamp()+:lease,attempts=attempts+1
                FROM batch WHERE jobs.id=batch.id RETURNING jobs.*
            """,
                queue=queue,
                n=limit,
                lease=timedelta(seconds=self.lease),
            )

        return sorted(await transact(self.db, claim), key=lambda r: (r["due_at"], r["id"]))

    async def guard(self, tx: Transaction, claim: Row) -> None:
        row = await SqlUnitOfWork(tx).one(
            """SELECT id FROM jobs WHERE id=:id AND state='RUNNING'
           AND claim_token=:token AND lease_until>clock_timestamp() FOR UPDATE""",
            id=claim["id"],
            token=claim["claim_token"],
        )
        if not row:
            raise LostClaim()

    async def finish(self, tx: Transaction, claim: Row) -> None:
        await tx.flush()
        row = await SqlUnitOfWork(tx).one(
            """UPDATE jobs SET state='DONE',claim_token=NULL,lease_until=NULL
           WHERE id=:id AND state='RUNNING' AND claim_token=:token
           AND lease_until>clock_timestamp() RETURNING id""",
            id=claim["id"],
            token=claim["claim_token"],
        )
        if not row:
            raise LostClaim()

    async def retire(
        self, work: SqlUnitOfWork, claim: Row, code: str, permanent: bool = False
    ) -> None:
        failed = permanent or claim["attempts"] >= 5
        await work.execute(
            """UPDATE jobs SET state=:state,last_error_code=:code,claim_token=NULL,
            lease_until=NULL WHERE id=:id""",
            id=claim["id"],
            state="FAILED" if failed else "DONE",
            code=code,
        )
        if failed:
            log.error("failed job id=%s kind=%s code=%s", claim["id"], claim["kind"], code)
            return
        backoff = (
            0
            if code == "ABANDONED"
            else min(5, 0.2 * 2 ** claim["attempts"]) + random.random() * 0.1
        )
        await work.execute(
            """
            INSERT INTO jobs(queue,kind,order_id,rider_id,work_key,due_at,inputs,attempts,last_error_code)
            SELECT queue,kind,order_id,rider_id,work_key,
               CASE WHEN :delay=interval '0' THEN due_at ELSE clock_timestamp()+:delay END,
               inputs,attempts,last_error_code FROM jobs WHERE id=:id
            ON CONFLICT(queue,work_key) WHERE state='PENDING' DO UPDATE SET
              due_at=least(jobs.due_at,excluded.due_at),attempts=greatest(jobs.attempts,excluded.attempts)
        """,
            id=claim["id"],
            delay=timedelta(seconds=backoff),
        )

    async def fail(self, claim: Row, code: str, permanent: bool = False) -> None:
        async def fail_claim(tx: Transaction) -> None:
            await self.guard(tx, claim)
            await self.retire(SqlUnitOfWork(tx), claim, code, permanent)

        await transact(self.db, fail_claim)

    async def reconcile(self) -> None:
        from tomato.adapters.postgres.recovery import restore_missing

        async def recover(tx: Transaction) -> None:
            work = SqlUnitOfWork(tx)
            if not (await work.required("select pg_try_advisory_xact_lock(19023,1) as acquired"))[
                "acquired"
            ]:
                return
            expired = await work.all("""SELECT * FROM jobs WHERE state='RUNNING' AND lease_until<=statement_timestamp()
                ORDER BY queue,work_key,id LIMIT 500 FOR UPDATE""")
            for row in expired:
                await self.retire(work, row, "ABANDONED")
            await restore_missing(work)

        await transact(self.db, recover)
