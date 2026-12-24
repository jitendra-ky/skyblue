from __future__ import annotations

from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row

from .unit_of_work import SqlUnitOfWork


class SqlRiderUnitOfWork(SqlUnitOfWork):
    async def lock_rider(self, rid: int) -> tuple[Row, Row | None]:
        rider = await self.one(
            "SELECT id,capacity,active_load FROM riders WHERE id=:rid FOR UPDATE", rid=rid
        )
        if not rider:
            raise Refusal(404, "NOT_FOUND")
        p = await self.one(
            """SELECT received_at,usable_at,online_epoch,revision,source_session,source_sequence
            FROM rider_positions WHERE rider_id=:rid FOR UPDATE""",
            rid=rid,
        )
        return rider, p

    async def save_position(self, rid: int, sample: Row) -> bool:
        changed = await self.required(
            """
          WITH updated AS (
           INSERT INTO rider_positions(rider_id,position,received_at,usable_at,source_session,source_sequence,online_epoch,revision)
           VALUES(:rid,ST_SetSRID(ST_MakePoint(:lng,:lat),4326),:received_at,:usable_at,:source_session,:source_sequence,:online_epoch,:revision)
           ON CONFLICT(rider_id) DO UPDATE SET position=excluded.position,received_at=excluded.received_at,
             usable_at=excluded.usable_at,source_session=excluded.source_session,source_sequence=excluded.source_sequence,
             online_epoch=excluded.online_epoch,revision=excluded.revision RETURNING position)
          SELECT EXISTS (SELECT FROM orders o, updated u,rider_positions old
             WHERE old.rider_id=:rid AND o.status='READY' AND next_search_at IS NOT NULL
             AND ST_DWithin(o.pickup,u.position,3000) AND NOT ST_DWithin(o.pickup,old.position,3000)) improved
        """,
            rid=rid,
            **sample,
        )
        return changed["improved"]

    async def affected(self, rid: int) -> tuple[list[Row], list[Row]]:
        await self.execute(
            """SELECT id FROM orders WHERE id IN (
            SELECT order_id FROM assignments WHERE rider_id=:rid AND ended_at IS NULL UNION ALL
            SELECT order_id FROM offers WHERE rider_id=:rid AND state='OPEN')
            ORDER BY id FOR UPDATE""",
            rid=rid,
        )
        offers = await self.all(
            """SELECT i.id,i.order_id,i.online_epoch,ST_DWithin(p.position,o.pickup,3000) in_range
            FROM offers i JOIN orders o ON i.order_id=o.id LEFT JOIN rider_positions p ON p.rider_id=i.rider_id
            WHERE i.rider_id=:rid AND i.state='OPEN' ORDER BY i.id FOR UPDATE OF i""",
            rid=rid,
        )
        active = await self.all(
            "SELECT order_id,offer_id FROM assignments WHERE rider_id=:rid AND ended_at IS NULL ORDER BY order_id",
            rid=rid,
        )
        return offers, active

    async def nearby(self, lat: float, lng: float) -> list[Row]:
        return await self.all(
            """WITH origin AS (SELECT ST_SetSRID(ST_MakePoint(:lng,:lat),4326)::geography AS point)
            SELECT r.id,ST_Distance(p.position,origin.point) metres FROM rider_positions p
            JOIN riders r ON p.rider_id=r.id JOIN actors a ON a.id=r.id CROSS JOIN origin
            WHERE a.enabled AND r.active_load<r.capacity AND p.received_at>statement_timestamp()-interval '60 s'
            AND ST_DWithin(p.position,origin.point,3000) ORDER BY metres,r.id""",
            lat=lat,
            lng=lng,
        )
