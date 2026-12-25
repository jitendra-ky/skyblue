from datetime import timedelta

from .unit_of_work import SqlUnitOfWork


class SqlRateLimits(SqlUnitOfWork):
    async def consume(
        self, environment: str, actor_id: int, operation: str, burst: int, refill_seconds: int
    ) -> int:
        """Return zero on admission or the number of seconds until the next token."""
        # Store time until full instead of rounding a fractional token balance.
        # Each admission adds one interval. At most burst intervals may be owed.
        interval = timedelta(seconds=refill_seconds)
        key = dict(env=environment, actor=actor_id, operation=operation)
        tolerance = (burst - 1) * interval
        granted = await self.one(
            """
            INSERT INTO rate_limit_buckets AS b (environment, actor_id, operation, full_at)
            VALUES (:env, :actor, :operation, clock_timestamp() + :interval)
            ON CONFLICT (environment, actor_id, operation) DO UPDATE
            SET full_at = greatest(b.full_at, clock_timestamp()) + :interval
            WHERE b.full_at <= clock_timestamp() + :tolerance
            RETURNING full_at
            """,
            **key,
            interval=interval,
            tolerance=tolerance,
        )
        if granted:
            return 0

        # ON CONFLICT locks the row even when its WHERE guard refuses the update.
        # A new statement sees a concurrent first insert. Denials never extend the wait.
        row = await self.required(
            """
            SELECT greatest(1, ceil(extract(epoch FROM full_at - clock_timestamp() - :tolerance)))::int AS wait
            FROM rate_limit_buckets
            WHERE environment=:env AND actor_id=:actor AND operation=:operation
            """,
            **key,
            tolerance=tolerance,
        )
        return row["wait"]
