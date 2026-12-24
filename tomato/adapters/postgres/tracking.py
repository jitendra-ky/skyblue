from __future__ import annotations

from datetime import datetime

from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.identity.contracts import Authorizer, Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row
from tomato.tracking.rules import TrackingRules

from .unit_of_work import SqlUnitOfWork

# A single statement provides a consistent revision for every projection.
FIELDS = """o.id,o.customer_id,o.restaurant_id,o.status,o.revision,o.total_minor,o.currency,
 o.placed_at,o.accepted_at,o.ready_at,o.picked_up_at,o.cancelled_at,o.delivered_at,o.cancellation_reason,
 pay.decided_at paid_at, a.offer_id,a.rider_id,a.assigned_at,r.active_load,
 p.usable_at,p.received_at,p.revision gps_revision,ST_Y(p.position::geometry) lat,ST_X(p.position::geometry) lng,
 t.assignment_offer_id,t.first_eta,t.current_eta,t.expected_pickup_at,t.estimated_at,t.position_revision,t.unavailable_reason,
 statement_timestamp() observed"""
JOINS = """ FROM orders o
 LEFT JOIN payment_events pay ON pay.order_id=o.id AND pay.outcome='APPLIED'
 LEFT JOIN assignments a ON a.order_id=o.id AND a.ended_at IS NULL
 LEFT JOIN riders r ON r.id=a.rider_id LEFT JOIN rider_positions p ON p.rider_id=a.rider_id
 LEFT JOIN tracking t ON t.order_id=o.id """
ROUTE = """,ST_Distance(p.position,o.pickup) to_kitchen,ST_Distance(o.pickup,o.dropoff) to_customer,
 ST_Distance(p.position,o.dropoff) direct """
DETAILS = """,ST_Y(o.pickup::geometry) pickup_lat,ST_X(o.pickup::geometry) pickup_lng,
 ST_Y(o.dropoff::geometry) drop_lat,ST_X(o.dropoff::geometry) drop_lng,
 EXISTS(SELECT FROM payment_reviews v JOIN payment_events x ON v.payment_event_id=x.id
       WHERE x.order_id=o.id AND v.resolved_at IS NULL) under_review """


class SqlOrderSnapshotReader:
    def __init__(self, db: Database, rules: TrackingRules, access: Authorizer) -> None:
        self.db = db
        self.rules = rules
        self.access = access

    async def read_snapshot(
        self, principal: Principal, order_id: int, as_of: datetime | None = None
    ) -> Row:
        async with self.db.sessions() as s:
            row = (
                (
                    await s.execute(
                        text(
                            "SELECT "
                            + FIELDS
                            + DETAILS
                            + JOINS
                            + """
                JOIN actors caller ON caller.id=:uid AND caller.enabled AND caller.role=:role
                WHERE o.id=:oid"""
                        ),
                        dict(oid=order_id, uid=principal.id, role=principal.role),
                    )
                )
                .mappings()
                .first()
            )
            if not row:
                raise Refusal(404, "NOT_FOUND")
            f = dict(row)
            self.access.require(principal, "read", f)
            at = as_of or f["observed"]
            if principal.expires and at.timestamp() >= principal.expires:
                raise Refusal(401, "INVALID_TOKEN")
            public = self.rules.project(f, at)
            public.update(currency=f["currency"], paid=f["paid_at"] is not None)
            if principal.role == "RESTAURANT":
                public = {
                    k: public[k] for k in ("id", "status", "total", "currency", "paid", "revision")
                }
            if principal.role in {"CUSTOMER", "RESTAURANT", "ADMIN"}:
                public["items"] = [
                    dict(r)
                    for r in (
                        await s.execute(
                            text("""
                    SELECT menu_item_id::text,item_name,quantity,unit_price_minor FROM order_items
                    WHERE order_id=:oid ORDER BY menu_item_id"""),
                            dict(oid=order_id),
                        )
                    ).mappings()
                ]
            if principal.role in {"RIDER", "ADMIN", "CUSTOMER"}:
                public.update(
                    pickup=dict(lat=f["pickup_lat"], lng=f["pickup_lng"]),
                    dropoff=dict(lat=f["drop_lat"], lng=f["drop_lng"]),
                )
            if principal.role == "ADMIN":
                for key, query in {
                    "history": "SELECT revision,event_type,actor_id,happened_at,facts FROM order_events WHERE order_id=:oid AND revision<=:rev ORDER BY revision,id",
                    "payments": "SELECT p.id,outcome,amount_minor,decided_at,v.reason,v.resolved_at FROM payment_events p LEFT JOIN payment_reviews v ON v.payment_event_id=p.id WHERE p.order_id=:oid ORDER BY p.id",
                    "dispatch": "SELECT i.id,i.rider_id,i.state,i.issued_at,i.closed_at,i.close_reason,a.assigned_at,a.ended_at FROM offers i LEFT JOIN assignments a ON i.id=a.offer_id WHERE i.order_id=:oid ORDER BY i.id",
                    "delays": "SELECT revision,observed_at,stage,contributors,eta_shift_seconds FROM delay_assessments WHERE order_id=:oid AND revision<=:rev ORDER BY revision",
                }.items():
                    public[key] = [
                        dict(r)
                        for r in (
                            await s.execute(text(query), dict(oid=order_id, rev=f["revision"]))
                        ).mappings()
                    ]
            return {"relation": f, "public": public}

    async def changed_views(self, cursors: dict[int, int]) -> dict[int, Row | None]:
        async with self.db.sessions() as s:
            versions = (
                await s.execute(
                    text("""SELECT o.id,o.revision FROM orders o
              JOIN actors c ON c.id=o.customer_id WHERE o.id=ANY(:ids) AND c.enabled AND c.role='CUSTOMER'"""),
                    {"ids": list(cursors)},
                )
            ).all()
            changed = [i for i, v in versions if v > cursors[i]]
            result: dict[int, Row | None] = {
                i: None for i in set(cursors) - {i for i, _ in versions}
            }
            if changed:
                rows = await s.execute(
                    text("SELECT " + FIELDS + JOINS + " WHERE o.id=ANY(:ids)"), dict(ids=changed)
                )
                result.update({r["id"]: dict(r) for r in rows.mappings()})
            return result


class SqlTrackingUnitOfWork(SqlUnitOfWork):
    async def inputs(self, oid: int) -> Row | None:
        return await self.one("SELECT " + FIELDS + ROUTE + JOINS + " WHERE o.id=:oid", oid=oid)

    async def save_if_current(
        self, f: Row, estimate: tuple[datetime, datetime | None] | None, reason: str | None
    ) -> bool:
        oid = f["id"]
        row = await self.one(
            """SELECT id FROM orders WHERE id=:oid AND revision=:rev AND status=:stage
            FOR UPDATE""",
            oid=oid,
            rev=f["revision"],
            stage=f["status"],
        )
        if not row:
            return False
        eta, pickup = estimate or (None, None)
        # A replay of the same evidence must not silently advance estimated_at.
        if (
            f["assignment_offer_id"] == f["offer_id"]
            and f["position_revision"] == f["gps_revision"]
            and eta == f["current_eta"]
            and reason == f["unavailable_reason"]
        ):
            return True
        changed = await self.one(
            """WITH tick AS MATERIALIZED (SELECT clock_timestamp() ts)
            INSERT INTO tracking(order_id,assignment_offer_id,position_revision,first_eta,current_eta,
                estimated_at,expected_pickup_at,unavailable_reason)
            SELECT :oid,a.offer_id,p.revision,:eta,:eta,CASE WHEN cast(:eta as timestamptz) IS NOT NULL THEN ts END,
               :pickup,:reason FROM tick,assignments a JOIN riders r ON r.id=a.rider_id
               JOIN rider_positions p ON p.rider_id=r.id
            WHERE a.order_id=:oid AND a.ended_at IS NULL AND a.offer_id=:invite AND p.revision=:gps
              AND r.active_load=:load AND (cast(:eta as timestamptz) IS NULL OR
                (ts<p.usable_at+interval '15 s' AND ts<:eta AND
                 (cast(:expected AS timestamptz) IS NULL OR ts<:expected)))
            ON CONFLICT(order_id) DO UPDATE SET assignment_offer_id=excluded.assignment_offer_id,
               position_revision=excluded.position_revision,first_eta=coalesce(tracking.first_eta,excluded.first_eta),
               expected_pickup_at=coalesce(tracking.expected_pickup_at,excluded.expected_pickup_at),
               current_eta=excluded.current_eta,estimated_at=excluded.estimated_at,
               unavailable_reason=excluded.unavailable_reason RETURNING expected_pickup_at,estimated_at""",
            oid=oid,
            invite=f["offer_id"],
            gps=f["gps_revision"],
            load=f["active_load"],
            eta=eta,
            pickup=pickup,
            reason=reason,
            expected=f["expected_pickup_at"] if f["status"] == "READY" else None,
        )
        if not changed:
            return False
        if pickup and not f["expected_pickup_at"]:
            self.schedule("CheckPickup", oid, pickup, offer_id=f["offer_id"])
        if (
            eta != f["current_eta"]
            or reason != f["unavailable_reason"]
            or f["position_revision"] != f["gps_revision"]
        ):
            await self.change(
                oid,
                "ETA_UPDATED" if eta else "ETA_WITHHELD",
                changed["estimated_at"] or await self.now(),
                facts={
                    "eta": eta,
                    "reason": reason,
                    "stage": f["status"],
                    "offer_id": f["offer_id"],
                    "position_revision": f["gps_revision"],
                },
            )
        return True
