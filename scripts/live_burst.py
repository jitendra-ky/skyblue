"""Run acceptance C on an idle public evaluator, observing only this cohort's orders."""

import argparse
import asyncio
import json
import os
import time
from datetime import UTC, datetime
from ipaddress import IPv4Address
from pathlib import Path

import aiohttp
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from scripts.scenarios import Scenario
from scripts.simulator import Simulation
from scripts.verify_deployment import EVALUATION_KEY
from tomato.shared.types import Row


class LiveBurst(Simulation):
    async def setup(self) -> None:
        async with self.client.get(self.args.base + "/health") as response:
            response.raise_for_status()
            if await response.json() != {"status": "ok"}:
                raise RuntimeError("evaluator unavailable")
        busy = await (
            await self.db.execute("""
            SELECT EXISTS (SELECT FROM orders WHERE status NOT IN ('DELIVERED','CANCELLED'))
                OR EXISTS (SELECT FROM assignments WHERE ended_at IS NULL)
                OR EXISTS (SELECT FROM rider_positions WHERE received_at > now()-interval '60 seconds')
                OR EXISTS (SELECT FROM jobs WHERE state='FAILED') AS busy
        """)
        ).fetchone()
        if not busy or busy["busy"]:
            raise RuntimeError("Use an idle evaluation deployment")
        await super().setup()
        # These views disappear with this observer connection. Business writes still
        # use the deployed API. Queue failures and lock waits remain database-wide.
        for table, key, group in (
            ("orders", "customer_id", "customers"),
            ("riders", "id", "riders"),
            ("rider_positions", "rider_id", "riders"),
        ):
            ids = [int(p[group]["id"]) for p in self.people]
            await self.db.execute(
                sql.SQL(
                    "CREATE TEMP VIEW {0} AS SELECT * FROM public.{0} WHERE {1}=ANY({2}::bigint[])"
                ).format(sql.Identifier(table), sql.Identifier(key), sql.Literal(ids))
            )
        for table in ("assignments", "payment_events", "tracking"):
            await self.db.execute(
                sql.SQL("""CREATE TEMP VIEW {0} AS SELECT * FROM public.{0}
                    WHERE order_id IN (SELECT id FROM pg_temp.orders)""").format(
                    sql.Identifier(table)
                )
            )
        await self.db.execute("SET default_transaction_read_only = on")
        await self.db.execute("SET statement_timeout = '10s'")
        print("Cohort ready", flush=True)

    async def finish_deliveries(self) -> Row:
        # After capturing the M12 checkpoints, release the remaining slots so that
        # test riders and their orders do not interfere with the next evaluator.
        pending = list(self.active)
        for offset in range(0, len(pending), 10):
            await asyncio.gather(*(self.deliver(oid) for oid in pending[offset : offset + 10]))
        row = await (
            await self.db.execute("""
            SELECT count(*) FILTER (WHERE status='DELIVERED') delivered,
                   (SELECT count(*) FROM assignments WHERE ended_at IS NULL) active,
                   (SELECT sum(active_load) FROM riders) load,
                   (SELECT count(*) FROM offers i JOIN orders o ON i.order_id=o.id
                    WHERE i.state='OPEN') open_offers,
                   (SELECT count(*) FROM jobs WHERE state='FAILED') failed
            FROM orders
        """)
        ).fetchone()
        if not row:
            raise RuntimeError("missing cleanup results")
        return row


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pids", required=True, help="API and worker process IDs, comma separated")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Choose a new report path")
    args.scenario = Scenario.BURST
    args.apis, args.riders, args.duration = 1, 100, 119
    args.base = f"https://{IPv4Address(os.environ['PUBLIC_IP'])}:443"
    os.environ["WEBHOOK_SECRET"] = EVALUATION_KEY.decode()
    url = make_url(os.environ["DATABASE_URL"])
    if (
        not url.host
        or not url.host.endswith(".neon.tech")
        or url.query.get("sslmode") != "verify-full"
    ):
        raise ValueError("Use a verified Neon connection for the temporary observer views")
    url = url.set(drivername="postgresql", host=url.host.replace("-pooler.", "."))
    async with (
        await psycopg.AsyncConnection.connect(
            url.render_as_string(hide_password=False),
            row_factory=dict_row,
            autocommit=True,
            connect_timeout=8,
        ) as db,
        aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=120),
            timeout=aiohttp.ClientTimeout(total=20),
            trust_env=False,
        ) as client,
    ):
        sim = LiveBurst(args, client, db)
        start = datetime.now(UTC)
        try:
            await sim.validate()
        except Exception as exc:
            sim.errors.append(type(exc).__name__)
            raise
        finally:
            report = sim.report()
            report.update(started_at=start.isoformat(), finished_at=datetime.now(UTC).isoformat())
            args.output.write_text(json.dumps(report, indent=2, default=str))
            print("Measured", report["summary"], flush=True)
            if sim.active:
                cleanup_start = time.perf_counter()
                report["cleanup"] = await sim.finish_deliveries()
                report["cleanup_s"] = round(time.perf_counter() - cleanup_start, 3)
                args.output.write_text(json.dumps(report, indent=2, default=str))
                print("After delivery", report["cleanup"], flush=True)
        if report.get("cleanup") != dict(delivered=300, active=0, load=0, open_offers=0, failed=0):
            raise RuntimeError("synthetic delivery cleanup incomplete")


if __name__ == "__main__":
    asyncio.run(main())
