import json
from datetime import datetime
from uuid import UUID

from sqlalchemy import text

from tomato.shared.types import Row
from tomato.support.handlers import safe_snapshot
from tomato.tracking.rules import TrackingRules

from .database import Database
from .tracking import FIELDS, JOINS
from .unit_of_work import SqlUnitOfWork, Transaction

EVIDENCE = """
WITH history AS (
  SELECT id,event_type,actor_id,facts FROM order_events
  WHERE order_id=:oid AND revision<=:rev AND happened_at<=:at
), travel AS (
  SELECT id,cast(facts->>'eta' AS timestamptz) eta FROM history
  WHERE event_type='ETA_UPDATED' AND facts->>'stage'='PICKED_UP'
  AND facts->>'offer_id'=(SELECT offer_id::text FROM assignments WHERE order_id=:oid ORDER BY assigned_at DESC LIMIT 1)
)
SELECT (SELECT max(id) FROM history WHERE event_type='NO_ELIGIBLE_RIDER') "NO_ELIGIBLE_RIDER",
 (SELECT max(id) FROM history WHERE event_type='OFFER_EXPIRED') "OFFER_EXPIRED",
 EXISTS(SELECT FROM history WHERE event_type='CANCELLED' AND actor_id IS NULL AND facts->>'reason'='RESTAURANT_TIMEOUT') restaurant_timeout,
 round(extract(epoch FROM ((SELECT eta FROM travel ORDER BY id DESC LIMIT 1)-
    (SELECT eta FROM travel ORDER BY id LIMIT 1))))::int travel_shift
FROM orders WHERE id=:oid AND revision=:rev"""


class SqlSupportRepository(SqlUnitOfWork):
    def __init__(self, tx: Transaction, tracking: TrackingRules) -> None:
        super().__init__(tx)
        self.tracking = tracking

    async def snapshot(self, order_id: int) -> Row | None:
        facts = await self.one("SELECT " + FIELDS + JOINS + " WHERE o.id=:oid", oid=order_id)
        if not facts:
            return None
        return safe_snapshot(
            dict(relation=facts, public=self.tracking.project(facts, facts["observed"]))
        )

    async def read_at(self, order_id: int, revision: int, at: datetime) -> Row | None:
        return await self.one(EVIDENCE, oid=order_id, rev=revision, at=at)

    async def save_assessment_if_current(self, facts: Row, result: Row) -> None:
        await self.execute(
            """WITH current AS (SELECT id,revision FROM orders WHERE id=:oid AND revision=:rev FOR SHARE)
            INSERT INTO delay_assessments(order_id,revision,observed_at,stage,eta_shift_seconds,contributors)
            SELECT id,revision,:at,:stage,:shift,cast(:reasons as jsonb) FROM current
            ON CONFLICT(order_id,revision) DO UPDATE SET observed_at=excluded.observed_at,stage=excluded.stage,
              eta_shift_seconds=excluded.eta_shift_seconds,contributors=excluded.contributors
              WHERE excluded.observed_at>delay_assessments.observed_at""",
            oid=facts["id"],
            rev=facts["revision"],
            at=facts["as_of"],
            stage=result["stage"],
            shift=result["eta_shift_seconds"],
            reasons=json.dumps(result["contributors"]),
        )


class SqlSupportReader:
    def __init__(self, db: Database) -> None:
        self.db = db

    async def read_at(self, order_id: int, revision: int, at: datetime) -> Row | None:
        async with self.db.sessions() as s:
            row = (
                (await s.execute(text(EVIDENCE), dict(oid=order_id, rev=revision, at=at)))
                .mappings()
                .first()
            )
            return dict(row) if row else None

    async def record_call(
        self,
        request: UUID,
        number: int,
        actor: int,
        oid: int,
        revision: int | None,
        tool: str,
        outcome: str,
        at: datetime,
    ) -> None:
        async with self.db.sessions.begin() as s:
            await s.execute(
                text("""INSERT INTO support_tool_calls(request_id,call_no,actor_id,order_id,revision,tool,outcome,observed_at)
                VALUES(:request,:number,:actor,:oid,:revision,:tool,:outcome,:at)"""),
                dict(
                    request=request,
                    number=number,
                    actor=actor,
                    oid=oid,
                    revision=revision,
                    tool=tool,
                    outcome=outcome,
                    at=at,
                ),
            )
