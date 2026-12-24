"""Initial SQLAlchemy Core schema. Keep immutable for Alembic revision 0001."""

from __future__ import annotations

from typing import Any

from geoalchemy2 import Geography
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ColumnElement,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql.schema import SchemaItem
from sqlalchemy.sql.type_api import TypeEngine

metadata = MetaData()
time = DateTime(timezone=True)


def col(
    name: str,
    kind: type[TypeEngine[Any]] | TypeEngine[Any] = BigInteger,
    *,
    default: str | None = None,
    nullable: bool = False,
    pk: bool = False,
    ref: str | None = None,
) -> Column[Any]:
    return Column(
        name,
        kind,
        *([ForeignKey(ref)] if ref else []),
        primary_key=pk,
        nullable=nullable,
        server_default=text(default) if default else None,
    )


def identity() -> Column[Any]:
    return Column("id", BigInteger, Identity(), primary_key=True)


def point(name: str) -> Column[Any]:
    return col(name, Geography("POINT", 4326, spatial_index=False))


def fixed(name: str, value: str) -> Column[Any]:
    return Column(name, Text, Computed(f"'{value}'", persisted=True), nullable=False)


def table(name: str, *columns: SchemaItem, checks: tuple[str, ...] | list[str] = ()) -> Table:
    return Table(
        name,
        metadata,
        *columns,
        *(CheckConstraint(expr, name=f"{name}_check_{i}") for i, expr in enumerate(checks)),
    )


def revision() -> Column[Any]:
    return col("revision", default="1")


def optional_time(name: str) -> Column[Any]:
    return col(name, time, nullable=True)


actors = table(
    "actors",
    identity(),
    col("role", Text),
    col("enabled", Boolean, default="true"),
    UniqueConstraint("id", "role"),
    checks=["role IN ('CUSTOMER','RESTAURANT','RIDER','ADMIN')"],
)
restaurants = table(
    "restaurants",
    col("id", pk=True),
    fixed("role", "RESTAURANT"),
    col("name", Text),
    point("pickup"),
    ForeignKeyConstraint(["id", "role"], ["actors.id", "actors.role"]),
)
menu_items = table(
    "menu_items",
    identity(),
    col("restaurant_id", ref="restaurants.id"),
    col("name", Text),
    col("price_minor"),
    col("available", Boolean, default="true"),
    UniqueConstraint("restaurant_id", "id"),
    checks=["price_minor>=0"],
)
riders = table(
    "riders",
    col("id", pk=True),
    fixed("role", "RIDER"),
    col("capacity", Integer),
    col("active_load", Integer, default="0"),
    ForeignKeyConstraint(["id", "role"], ["actors.id", "actors.role"]),
    checks=["capacity>0", "active_load BETWEEN 0 AND capacity"],
)
positions = table(
    "rider_positions",
    col("rider_id", ref="riders.id", pk=True),
    point("position"),
    col("received_at", time),
    col("usable_at", time),
    col("source_session", Text, nullable=True),
    col("source_sequence", nullable=True),
    col("online_epoch"),
    revision(),
    checks=["usable_at<=received_at", "source_sequence>=0", "online_epoch>0", "revision>0"],
)
orders = table(
    "orders",
    identity(),
    col("customer_id"),
    fixed("customer_role", "CUSTOMER"),
    col("restaurant_id", ref="restaurants.id"),
    col("idempotency_key", Text),
    col("request_fingerprint", Text),
    col("total_minor"),
    col("currency", Text),
    point("pickup"),
    point("dropoff"),
    col("status", Text, default="'PLACED'"),
    col("placed_at", time, default="clock_timestamp()"),
    *(
        optional_time(f"{stage}_at")
        for stage in ("accepted", "ready", "picked_up", "delivered", "cancelled")
    ),
    col("cancellation_reason", Text, nullable=True),
    col("search_round", Integer, default="1"),
    optional_time("next_search_at"),
    revision(),
    ForeignKeyConstraint(["customer_id", "customer_role"], ["actors.id", "actors.role"]),
    UniqueConstraint("customer_id", "idempotency_key"),
    UniqueConstraint("id", "restaurant_id"),
    checks=[
        "btrim(idempotency_key)<>''",
        "total_minor>0",
        "currency ~ '^[A-Z]{3}$'",
        "search_round>0",
        "revision>0",
        "status in ('PLACED','ACCEPTED','READY','PICKED_UP','DELIVERED','CANCELLED')",
        "status='CANCELLED' OR (accepted_at IS NOT NULL)=(status<>'PLACED')",
        "status='CANCELLED' OR (ready_at IS NOT NULL)=(status IN ('READY','PICKED_UP','DELIVERED'))",
        "(picked_up_at IS NOT NULL)=(status IN ('PICKED_UP','DELIVERED'))",
        "(delivered_at IS NOT NULL)=(status='DELIVERED')",
        "(cancelled_at IS NOT NULL)=(status='CANCELLED')",
        "(cancellation_reason IS NOT NULL)=(status='CANCELLED')",
        "btrim(cancellation_reason)<>''",
        "accepted_at>=placed_at",
        "ready_at IS NULL OR (accepted_at IS NOT NULL AND ready_at>=accepted_at)",
        "picked_up_at>=ready_at",
        "delivered_at>=picked_up_at",
        "cancelled_at>=coalesce(ready_at,accepted_at,placed_at)",
        "next_search_at IS NULL OR status='READY'",
    ],
)
order_items = table(
    "order_items",
    col("order_id", pk=True),
    col("restaurant_id"),
    col("menu_item_id", pk=True),
    col("item_name", Text),
    col("unit_price_minor"),
    col("quantity", Integer),
    ForeignKeyConstraint(["order_id", "restaurant_id"], ["orders.id", "orders.restaurant_id"]),
    ForeignKeyConstraint(
        ["restaurant_id", "menu_item_id"], ["menu_items.restaurant_id", "menu_items.id"]
    ),
    checks=["unit_price_minor>=0", "quantity>0"],
)
payments = table(
    "payment_events",
    identity(),
    col("environment", Text),
    col("provider", Text),
    col("event_id", Text),
    col("reported_order_id", Text),
    col("order_id", ref="orders.id", nullable=True),
    col("amount_minor"),
    col("signed_at", time),
    col("decided_at", time),
    col("outcome", Text),
    UniqueConstraint("environment", "provider", "event_id"),
    checks=[
        "amount_minor>0",
        "(order_id IS NULL)=(outcome='UNKNOWN_ORDER')",
        "outcome IN ('UNKNOWN_ORDER','AMOUNT_MISMATCH','LATE','EXTRA','APPLIED')",
    ],
)
reviews = table(
    "payment_reviews",
    col("payment_event_id", ref="payment_events.id", pk=True),
    col("reason", Text),
    col("opened_at", time),
    optional_time("resolved_at"),
    col("resolved_by", ref="actors.id", nullable=True),
    checks=["(resolved_at IS NULL)=(resolved_by IS NULL)", "resolved_at>=opened_at"],
)
offers = table(
    "offers",
    identity(),
    col("order_id", ref="orders.id"),
    col("rider_id", ref="riders.id"),
    col("online_epoch"),
    col("search_round", Integer),
    col("issued_at", time),
    col("expires_at", time),
    col("state", Text, default="'OPEN'"),
    optional_time("closed_at"),
    col("close_reason", Text, nullable=True),
    UniqueConstraint("id", "order_id", "rider_id", "state"),
    checks=[
        "online_epoch>0",
        "search_round>0",
        "expires_at=issued_at+interval '30 seconds'",
        "state IN ('OPEN','ACCEPTED','EXPIRED','WITHDRAWN')",
        "(closed_at IS NULL)=(state='OPEN')",
        "closed_at>=issued_at",
        "state<>'ACCEPTED' OR closed_at<expires_at",
        "state<>'EXPIRED' OR closed_at>=expires_at",
    ],
)
assignments = table(
    "assignments",
    col("offer_id", pk=True),
    col("order_id"),
    col("rider_id"),
    fixed("offer_state", "ACCEPTED"),
    col("assigned_at", time),
    optional_time("ended_at"),
    col("end_reason", Text, nullable=True),
    ForeignKeyConstraint(
        ["offer_id", "order_id", "rider_id", "offer_state"],
        ["offers.id", "offers.order_id", "offers.rider_id", "offers.state"],
    ),
    UniqueConstraint("order_id", "offer_id"),
    checks=[
        "(ended_at IS NULL)=(end_reason IS NULL)",
        "ended_at>=assigned_at",
        "end_reason IN ('DELIVERED','CANCELLED')",
    ],
)
tracking = table(
    "tracking",
    col("order_id", ref="orders.id", pk=True),
    col("assignment_offer_id", nullable=True),
    *(optional_time(s) for s in ("first_eta", "current_eta", "estimated_at", "expected_pickup_at")),
    col("position_revision", nullable=True),
    col("unavailable_reason", Text, nullable=True),
    ForeignKeyConstraint(
        ["order_id", "assignment_offer_id"], ["assignments.order_id", "assignments.offer_id"]
    ),
    checks=[
        "position_revision>0",
        "current_eta IS NULL OR (first_eta IS NOT NULL AND assignment_offer_id IS NOT NULL AND position_revision IS NOT NULL AND estimated_at IS NOT NULL AND unavailable_reason IS NULL)",
    ],
)
events = table(
    "order_events",
    identity(),
    col("order_id", ref="orders.id"),
    revision(),
    col("event_type", Text),
    col("actor_id", ref="actors.id", nullable=True),
    col("happened_at", time),
    col("facts", JSONB, default="'{}'"),
    checks=["revision>0", "jsonb_typeof(facts)='object'"],
)
assessments = table(
    "delay_assessments",
    col("order_id", pk=True, ref="orders.id"),
    col("revision", pk=True),
    col("observed_at", time),
    col("stage", Text),
    col("eta_shift_seconds", Integer, nullable=True),
    col("contributors", JSONB, default="'[]'"),
    checks=["revision>0", "jsonb_typeof(contributors)='array'"],
)
calls = table(
    "support_tool_calls",
    col("request_id", Uuid, pk=True),
    col("call_no", Integer, pk=True),
    col("actor_id", ref="actors.id"),
    col("order_id", ref="orders.id"),
    col("revision", nullable=True),
    col("tool", Text),
    col("outcome", Text),
    col("observed_at", time),
    checks=["call_no>0", "revision>0", "tool IN ('get_order_snapshot','get_delay_assessment')"],
)
jobs = table(
    "jobs",
    identity(),
    col("queue", Text),
    col("kind", Text),
    col("order_id", ref="orders.id", nullable=True),
    col("rider_id", ref="riders.id", nullable=True),
    col("work_key", Text),
    col("inputs", JSONB, default="'{}'"),
    col("due_at", time),
    col("state", Text, default="'PENDING'"),
    col("attempts", Integer, default="0"),
    col("claim_token", Uuid, nullable=True),
    optional_time("lease_until"),
    col("last_error_code", Text, nullable=True),
    checks=[
        "queue IN ('DISPATCH','DEADLINES','ETA','OPERATIONS')",
        "state IN ('PENDING','RUNNING','DONE','FAILED')",
        "attempts>=0",
        "(claim_token IS NOT NULL)=(state='RUNNING')",
        "(lease_until IS NOT NULL)=(state='RUNNING')",
        "jsonb_typeof(inputs)='object'",
    ],
)


def index(
    name: str, *columns: ColumnElement[Any], where: str | None = None, unique: bool = False
) -> None:
    Index(name, *columns, unique=unique, postgresql_where=text(where) if where else None)


index("one_applied_payment", payments.c.order_id, unique=True, where="outcome='APPLIED'")
index("one_open_offer", offers.c.order_id, unique=True, where="state='OPEN'")
index("one_active_assignment", assignments.c.order_id, unique=True, where="ended_at IS NULL")
index("pending_work", jobs.c.queue, jobs.c.work_key, unique=True, where="state='PENDING'")
Index("positions_near_pickup", positions.c.position, postgresql_using="gist")
index("positions_last_seen", positions.c.received_at)
index("customer_orders", orders.c.customer_id, orders.c.placed_at.desc())
index("restaurant_orders", orders.c.restaurant_id, orders.c.status, orders.c.placed_at)
index("awaiting_payment_or_acceptance", orders.c.placed_at, where="status='PLACED'")
index(
    "ready_to_search",
    orders.c.next_search_at,
    orders.c.ready_at,
    orders.c.id,
    where="status='READY'",
)
index("receipts_by_order", payments.c.order_id, payments.c.decided_at)
index("open_reviews", reviews.c.opened_at, where="resolved_at IS NULL")
index("rider_inbox", offers.c.rider_id, offers.c.expires_at, where="state='OPEN'")
index("overdue_offers", offers.c.expires_at, where="state='OPEN'")
index("tried_riders", offers.c.order_id, offers.c.rider_id, offers.c.issued_at.desc())
index(
    "active_rider_orders", assignments.c.rider_id, assignments.c.order_id, where="ended_at IS NULL"
)
index("order_timeline", events.c.order_id, events.c.revision, events.c.id)
index("tool_calls_by_order", calls.c.order_id, calls.c.observed_at)
index("due_jobs", jobs.c.queue, jobs.c.due_at, jobs.c.id, where="state='PENDING'")
index("abandoned_jobs", jobs.c.lease_until, where="state='RUNNING'")
index("jobs_for_order", jobs.c.order_id, jobs.c.state)
