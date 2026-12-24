from __future__ import annotations

from tomato.riders.types import PositionUpdate
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row

from .spatial import within_radius
from .unit_of_work import SqlUnitOfWork


class SqlRiderUnitOfWork(SqlUnitOfWork):
    async def lock_rider(self, rid: int) -> tuple[Row, Row | None]:
        rider = await self.one(
            "SELECT id,capacity,active_load FROM riders WHERE id=:rid FOR UPDATE", rid=rid
        )
        if not rider:
            raise Refusal(404, "NOT_FOUND")
        # The separate statement observes the latest committed position after waiting
        # for the parent lock. The clock is sampled only once the lock is held.
        p = await self.required(
            """SELECT clock_timestamp() observed, p.* FROM (VALUES (1)) AS one(n)
            LEFT JOIN (SELECT received_at,usable_at,online_epoch,revision,source_session,source_sequence
            FROM rider_positions WHERE rider_id=:rid FOR UPDATE) p ON true""",
            rid=rid,
        )
        rider["observed"] = p.pop("observed")
        return rider, p if p["revision"] is not None else None

    async def save_position(self, rid: int, sample: Row) -> PositionUpdate:
        changed = await self.required(
            f"""
          WITH updated AS (
           INSERT INTO rider_positions(rider_id,position,received_at,usable_at,source_session,source_sequence,online_epoch,revision)
           VALUES(:rid,ST_SetSRID(ST_MakePoint(:lng,:lat),4326),:received_at,:usable_at,:source_session,:source_sequence,:online_epoch,:revision)
           ON CONFLICT(rider_id) DO UPDATE SET position=excluded.position,received_at=excluded.received_at,
             usable_at=excluded.usable_at,source_session=excluded.source_session,source_sequence=excluded.source_sequence,
             online_epoch=excluded.online_epoch,revision=excluded.revision RETURNING position)
          SELECT EXISTS (SELECT FROM orders o, updated u,rider_positions old
             WHERE old.rider_id=:rid AND o.status='READY' AND next_search_at IS NOT NULL
             AND {within_radius("o.pickup", "u.position")} AND NOT {within_radius("o.pickup", "old.position")}) improved,
             EXISTS(SELECT FROM offers WHERE rider_id=:rid AND state='OPEN')
             OR EXISTS(SELECT FROM assignments WHERE rider_id=:rid AND ended_at IS NULL) affected
        """,
            rid=rid,
            **sample,
        )
        return PositionUpdate(**changed)

    async def affected(self, rid: int) -> tuple[list[Row], list[Row]]:
        await self.execute(
            """SELECT id FROM orders WHERE id IN (
            SELECT order_id FROM assignments WHERE rider_id=:rid AND ended_at IS NULL UNION ALL
            SELECT order_id FROM offers WHERE rider_id=:rid AND state='OPEN')
            ORDER BY id FOR UPDATE""",
            rid=rid,
        )
        offers = await self.all(
            f"""SELECT i.id,i.order_id,i.online_epoch,{within_radius("p.position", "o.pickup")} in_range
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
            f"""WITH origin AS (SELECT ST_SetSRID(ST_MakePoint(:lng,:lat),4326)::geography AS point)
            SELECT r.id,ST_Distance(p.position,origin.point) metres FROM rider_positions p
            JOIN riders r ON p.rider_id=r.id JOIN actors a ON a.id=r.id CROSS JOIN origin
            WHERE a.enabled AND r.active_load<r.capacity AND p.received_at>statement_timestamp()-interval '60 s'
            AND {within_radius("p.position", "origin.point")} ORDER BY metres,r.id""",
            lat=lat,
            lng=lng,
        )
