from __future__ import annotations

from datetime import datetime

from tomato.adapters.postgres.riders import SqlRiderUnitOfWork
from tomato.adapters.postgres.unit_of_work import Transaction
from tomato.shared.exceptions import RetryTransaction
from tomato.shared.types import Row

from .spatial import within_radius
from .unit_of_work import SqlUnitOfWork

OFFER_FACTS = f"""
SELECT i.id,i.order_id,i.rider_id,i.state,i.expires_at,i.online_epoch,p.online_epoch epoch,
       p.received_at,p.usable_at,p.revision,{within_radius("o.pickup", "p.position")} in_range,
       o.status,r.capacity,r.active_load,a.enabled,accepted.assigned_at,
       EXISTS(SELECT FROM assignments WHERE order_id=i.order_id AND ended_at IS NULL) assigned,
       clock_timestamp() observed
FROM offers i JOIN orders o ON o.id=i.order_id JOIN riders r ON r.id=i.rider_id
JOIN actors a ON a.id=r.id LEFT JOIN rider_positions p ON p.rider_id=r.id
LEFT JOIN assignments accepted ON accepted.offer_id=i.id
"""


class SqlInboxReader(SqlUnitOfWork):
    async def current_offers(self, rider_id: int) -> list[Row]:
        return await self.all(
            OFFER_FACTS + " WHERE i.rider_id=:rid AND i.state='OPEN' ORDER BY o.ready_at,i.id",
            rid=rider_id,
        )


class SqlDispatchRepository(SqlUnitOfWork):
    def __init__(self, tx: Transaction, riders: SqlRiderUnitOfWork) -> None:
        super().__init__(tx)
        self.riders = riders

    async def search(self, oid: int, locked: bool = False) -> Row | None:
        if locked:
            await self.execute("SELECT id FROM orders WHERE id=:oid FOR UPDATE", oid=oid)
        return await self.one(
            """SELECT o.ready_at,o.next_search_at,o.search_round,
            NOT ST_IsEmpty(o.pickup::geometry) valid,clock_timestamp() observed,i.id offer_id,i.expires_at,
            EXISTS(SELECT FROM assignments WHERE order_id=o.id AND ended_at IS NULL) assigned,
            EXISTS(SELECT FROM order_events WHERE order_id=o.id AND event_type='DISPATCH_WAIT') alerted
            FROM orders o LEFT JOIN offers i ON i.order_id=o.id AND i.state='OPEN'
            WHERE o.id=:oid AND o.status='READY'""",
            oid=oid,
        )

    async def rank_nearby(self, oid: int) -> Row | None:
        return await self.one(
            f"""SELECT r.id rider_id,r.active_load,r.capacity,p.received_at,
             p.online_epoch,p.online_epoch epoch,o.status,true in_range,a.enabled,statement_timestamp() observed
          FROM orders o JOIN rider_positions p ON {within_radius("p.position", "o.pickup")}
          JOIN riders r ON p.rider_id=r.id JOIN actors a ON a.id=r.id
          WHERE o.id=:oid AND a.enabled AND r.active_load<r.capacity
          AND p.received_at>statement_timestamp()-interval '60 seconds'
          AND NOT EXISTS (SELECT FROM offers i WHERE i.order_id=o.id AND i.rider_id=r.id
            AND (i.search_round=o.search_round OR (i.state='EXPIRED' AND i.expires_at>statement_timestamp()-interval '30 s')))
          ORDER BY ST_Distance(p.position,o.pickup),r.id LIMIT 1""",
            oid=oid,
        )

    async def lock_candidate(self, rid: int) -> None:
        # Lock both records in dependency order. The separate ranking statement
        # then sees any position committed while this statement was waiting.
        await self.execute(
            """WITH rider AS MATERIALIZED (SELECT id FROM riders WHERE id=:rid FOR UPDATE)
            SELECT p.rider_id FROM rider_positions p JOIN rider r ON p.rider_id=r.id FOR UPDATE OF p""",
            rid=rid,
        )

    async def issue(self, oid: int, candidate: Row) -> Row:
        row = await self.one(
            """WITH tick AS MATERIALIZED (SELECT clock_timestamp() ts),
           ready AS (UPDATE orders SET next_search_at=NULL WHERE id=:oid RETURNING search_round)
           INSERT INTO offers(order_id,rider_id,online_epoch,search_round,issued_at,expires_at)
           SELECT :oid,:rid,:epoch,search_round,ts,ts+interval '30 s' FROM ready,tick
           WHERE ts<cast(:seen as timestamptz)+interval '60 s' RETURNING id,expires_at""",
            oid=oid,
            rid=candidate["rider_id"],
            epoch=candidate["epoch"],
            seen=candidate["received_at"],
        )
        if not row:
            raise RetryTransaction()
        return row

    async def retry_at(self, oid: int, due: datetime, empty: bool = False) -> None:
        row = await self.one(
            """UPDATE orders SET next_search_at=:due,search_round=search_round+:step
           WHERE id=:oid AND status='READY' AND NOT EXISTS(SELECT FROM assignments WHERE order_id=:oid AND ended_at IS NULL)
           AND NOT EXISTS(SELECT FROM offers WHERE order_id=:oid AND state='OPEN') RETURNING clock_timestamp() ts,search_round""",
            oid=oid,
            due=due,
            step=int(empty),
        )
        if row:
            self.schedule("FindRider", oid, due)
            if empty:
                await self.change(
                    oid, "NO_ELIGIBLE_RIDER", row["ts"], facts={"round": row["search_round"] - 1}
                )

    async def waiting(self, rid: int) -> tuple[Row | None, list[Row]]:
        rider = await self.one(
            """SELECT capacity,active_load,received_at,clock_timestamp() observed FROM riders r
            JOIN rider_positions p ON p.rider_id=r.id JOIN actors a ON a.id=r.id
            WHERE r.id=:rid AND a.enabled AND active_load<capacity AND received_at>now()-interval '60 s'""",
            rid=rid,
        )
        if not rider:
            return None, []
        rows = await self.all(
            f"""WITH batch AS (
             SELECT o.id FROM orders o JOIN rider_positions p ON p.rider_id=:rid
             WHERE o.status='READY' AND o.next_search_at>statement_timestamp()
             AND {within_radius("p.position", "o.pickup")}
             ORDER BY o.ready_at,o.id LIMIT 32),
          locked AS MATERIALIZED (SELECT id FROM orders WHERE id IN (SELECT id FROM batch) ORDER BY id FOR UPDATE)
          UPDATE orders o SET next_search_at=statement_timestamp() FROM locked b
          WHERE o.id=b.id AND o.status='READY' AND o.next_search_at>statement_timestamp()
          RETURNING o.id,o.next_search_at,o.ready_at""",
            rid=rid,
        )
        return rider, sorted(rows, key=lambda r: (r["ready_at"], r["id"]))

    async def lock_offer(self, oid: int, offer_id: int) -> Row | None:
        await self.execute("SELECT id FROM orders WHERE id=:oid FOR UPDATE", oid=oid)
        return await self.one(
            """SELECT expires_at FROM offers WHERE id=:i AND order_id=:oid AND state='OPEN' FOR UPDATE""",
            i=offer_id,
            oid=oid,
        )

    async def close(self, offer_id: int, reason: str) -> Row | None:
        return await self.one(
            """WITH tick AS MATERIALIZED (SELECT clock_timestamp() ts)
            UPDATE offers SET closed_at=ts,state=CASE WHEN expires_at<=ts THEN 'EXPIRED' ELSE 'WITHDRAWN' END,
              close_reason=:reason FROM tick WHERE id=:i AND state='OPEN' RETURNING order_id,state,closed_at""",
            i=offer_id,
            reason=reason,
        )

    async def release_assignment(self, assignment: int, reason: str) -> int | None:
        row = await self.one(
            """UPDATE assignments SET ended_at=clock_timestamp(),end_reason=:reason
            WHERE offer_id=:i AND ended_at IS NULL RETURNING rider_id""",
            i=assignment,
            reason=reason,
        )
        return row["rider_id"] if row else None

    async def route_changed(self, rid: int) -> None:
        active = await self.all(
            """SELECT order_id,offer_id,assigned_at FROM assignments
            WHERE rider_id=:rid AND ended_at IS NULL ORDER BY order_id""",
            rid=rid,
        )
        if active:
            await self.execute(
                """UPDATE tracking SET current_eta=NULL,estimated_at=NULL,position_revision=NULL,
                unavailable_reason='ROUTE_CHANGED' WHERE order_id=ANY(:ids)""",
                ids=[a["order_id"] for a in active],
            )
        for a in active:
            self.schedule("RefreshEta", a["order_id"])
            await self.change(
                a["order_id"], "ROUTE_CHANGED", await self.now(), facts={"stops": len(active)}
            )


class SqlOfferAcceptanceUnitOfWork(SqlDispatchRepository):
    async def lock_scope(self, rider_id: int, offer_id: int) -> tuple[Row | None, list[int]]:
        await self.riders.lock_rider(rider_id)
        offers, _ = await self.riders.affected(rider_id)
        row = await self.one(
            OFFER_FACTS + " WHERE i.id=:i AND i.rider_id=:rid", i=offer_id, rid=rider_id
        )
        return row, [o["id"] for o in offers if o["id"] != offer_id]

    async def accept_if_live(self, facts: Row) -> datetime | None:
        row = await self.one(
            """WITH tick AS MATERIALIZED (SELECT clock_timestamp() ts),
            accepted AS (UPDATE offers SET state='ACCEPTED',closed_at=ts FROM tick
              WHERE id=:i AND state='OPEN' AND ts<expires_at AND ts<cast(:seen as timestamptz)+interval '60 s'
              RETURNING id,order_id,rider_id,closed_at)
            INSERT INTO assignments(offer_id,order_id,rider_id,assigned_at)
              SELECT * FROM accepted RETURNING assigned_at""",
            i=facts["id"],
            seen=facts["received_at"],
        )
        if not row:
            return None
        oid = facts["order_id"]
        await self.execute("UPDATE orders SET next_search_at=NULL WHERE id=:oid", oid=oid)
        await self.change(
            oid, "ASSIGNED", row["assigned_at"], facts["rider_id"], {"offer_id": facts["id"]}
        )
        return row["assigned_at"]
