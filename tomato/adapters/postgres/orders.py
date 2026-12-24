from __future__ import annotations

from datetime import datetime

from tomato.shared.exceptions import RetryTransaction
from tomato.shared.types import Row

from .unit_of_work import SqlUnitOfWork


class SqlOrderUnitOfWork(SqlUnitOfWork):
    async def find_by_key(self, uid: int, key: str) -> Row | None:
        # Serialize even the miss/invalid quote path before reading a menu. Collisions only delay.
        await self.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(:key,:uid))", key=key, uid=uid
        )
        return await self.one(
            """SELECT id,status,total_minor,request_fingerprint FROM orders
            WHERE customer_id=:uid AND idempotency_key=:key""",
            uid=uid,
            key=key,
        )

    async def menu_snapshot(
        self, kitchen: int, ids: list[int]
    ) -> tuple[str | None, dict[int, Row]]:
        rows = await self.all(
            """SELECT m.id,m.name,m.restaurant_id,m.price_minor,m.available,
            ST_AsEWKT(r.pickup::geometry) as frozen FROM restaurants r JOIN menu_items m ON m.restaurant_id=r.id
            WHERE r.id=:k AND m.id=ANY(:ids)""",
            k=kitchen,
            ids=ids,
        )
        return rows[0]["frozen"] if rows else None, {m["id"]: m for m in rows}

    async def save(self, order: Row, items: list[Row]) -> Row:
        import json

        result = await self.required(
            """INSERT INTO orders(customer_id,restaurant_id,idempotency_key,
          request_fingerprint,total_minor,currency,pickup,dropoff)
          VALUES(:customer,:kitchen,:key,:fp,:total,'USD',ST_GeogFromText(:pickup),ST_SetSRID(ST_MakePoint(:lng,:lat),4326))
          RETURNING id,status,total_minor,placed_at""",
            **order,
        )
        await self.execute(
            """INSERT INTO order_items(order_id,restaurant_id,menu_item_id,item_name,unit_price_minor,quantity)
            SELECT :oid,:rid,x.* FROM jsonb_to_recordset(cast(:items as jsonb)) AS x(
              menu_item_id bigint,item_name text,unit_price_minor bigint,quantity integer)""",
            oid=result["id"],
            rid=order["kitchen"],
            items=json.dumps(items),
        )
        return result

    async def lock_order(self, order_id: int) -> Row | None:
        # A release also changes the other orders sharing this rider's route.
        rider = await self.one(
            """SELECT r.id FROM riders r JOIN assignments a ON r.id=a.rider_id
            WHERE a.order_id=:oid AND ended_at IS NULL FOR UPDATE OF r""",
            oid=order_id,
        )
        if rider:
            await self.execute(
                """SELECT id FROM orders WHERE id=:oid OR id IN
                (SELECT order_id FROM assignments WHERE rider_id=:rid AND ended_at IS NULL)
                ORDER BY id FOR UPDATE""",
                oid=order_id,
                rid=rider["id"],
            )
        else:
            await self.execute("SELECT id FROM orders WHERE id=:oid FOR UPDATE", oid=order_id)
        f = await self.one(
            """SELECT o.id,o.customer_id,o.restaurant_id,o.status,o.placed_at,o.total_minor,
            p.id receipt_id,p.decided_at paid_at,a.offer_id assignment,a.rider_id,i.id open_offer
            FROM orders o LEFT JOIN payment_events p ON p.order_id=o.id AND p.outcome='APPLIED'
            LEFT JOIN assignments a ON a.order_id=o.id AND a.ended_at IS NULL
            LEFT JOIN offers i ON i.order_id=o.id AND i.state='OPEN' WHERE o.id=:oid""",
            oid=order_id,
        )
        if f and f["rider_id"] != (rider or {}).get("id"):
            raise RetryTransaction()
        return f

    async def replay(self, oid: int, uid: int, target: str, reason: str | None) -> Row | None:
        return await self.one(
            """SELECT id FROM order_events WHERE order_id=:oid AND actor_id=:uid
            AND event_type=:target AND facts->>'reason' IS NOT DISTINCT FROM CAST(:reason AS text) LIMIT 1""",
            oid=oid,
            uid=uid,
            target=target,
            reason=reason,
        )

    async def apply_transition(
        self, facts: Row, target: str, reason: str | None, cutoff: datetime | None
    ) -> Row | None:
        column = {
            "ACCEPTED": "accepted_at",
            "READY": "ready_at",
            "PICKED_UP": "picked_up_at",
            "CANCELLED": "cancelled_at",
            "DELIVERED": "delivered_at",
        }[target]
        row = await self.one(
            f"""WITH tick AS MATERIALIZED (SELECT clock_timestamp() at_time)
            UPDATE orders SET status=:target,{column}=tick.at_time,cancellation_reason=:reason,
            next_search_at=CASE WHEN :target='READY' THEN tick.at_time END
            FROM tick WHERE id=:oid AND (cast(:due as timestamptz) IS NULL OR tick.at_time<:due)
            RETURNING tick.at_time AS at""",
            oid=facts["id"],
            target=target,
            reason=reason,
            due=cutoff,
        )
        if row and target in ("CANCELLED", "DELIVERED", "PICKED_UP"):
            await self.execute(
                """UPDATE tracking SET current_eta=NULL,estimated_at=NULL,position_revision=NULL,
                assignment_offer_id=CASE WHEN :pickup THEN assignment_offer_id END,
                unavailable_reason=NULL WHERE order_id=:oid""",
                oid=facts["id"],
                pickup=target == "PICKED_UP",
            )
        return row
