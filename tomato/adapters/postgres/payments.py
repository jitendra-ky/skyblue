from __future__ import annotations

from tomato.adapters.postgres.orders import SqlOrderUnitOfWork
from tomato.adapters.postgres.unit_of_work import Transaction
from tomato.payments.types import VerifiedPaymentEvent
from tomato.shared.types import Row

from .unit_of_work import SqlUnitOfWork


class SqlPaymentUnitOfWork(SqlUnitOfWork):
    def __init__(self, tx: Transaction, environment: str, orders: SqlOrderUnitOfWork) -> None:
        super().__init__(tx)
        self.environment = environment
        self.orders = orders

    async def find_event(self, event_id: str) -> Row | None:
        await self.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(:key,-1))",
            key=self.environment + "/mock/" + event_id,
        )
        return await self.one(
            """SELECT id,amount_minor,reported_order_id FROM payment_events
            WHERE environment=:env AND provider='mock' AND event_id=:eid""",
            env=self.environment,
            eid=event_id,
        )

    async def lock_order(self, order_id: int) -> Row | None:
        return await self.orders.lock_order(order_id)

    async def record_once(
        self, event: VerifiedPaymentEvent, order: Row | None, outcome: str
    ) -> Row | None:
        return await self.one(
            """WITH tick AS MATERIALIZED (SELECT clock_timestamp() ts)
            INSERT INTO payment_events(environment,provider,event_id,reported_order_id,order_id,
               amount_minor,signed_at,decided_at,outcome)
            SELECT :env,'mock',:eid,:ref,:oid,:amount,:signed,ts,:result FROM tick
            WHERE :result<>'APPLIED' OR ts<cast(:placed as timestamptz)+interval '10 min'
            RETURNING id,decided_at""",
            env=self.environment,
            eid=event.event_id,
            ref=str(event.order_id),
            oid=event.order_id if order else None,
            amount=event.amount,
            signed=event.signed_at,
            placed=(order or {}).get("placed_at"),
            result=outcome,
        )

    async def open_review_once(self, receipt: int, reason: str) -> None:
        await self.execute(
            """INSERT INTO payment_reviews(payment_event_id,reason,opened_at)
            VALUES(:id,:reason,clock_timestamp()) ON CONFLICT DO NOTHING""",
            id=receipt,
            reason=reason,
        )
