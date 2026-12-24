"""Tomato Live end-to-end simulator. Exercise business operations only through HTTP."""

import argparse
import asyncio
import hmac
import json
import math
import os
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import cycle
from pathlib import Path

import aiohttp
import psutil
import psycopg
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from scripts.experiments import StreamProbe, expiry
from scripts.scenarios import LIMIT_MS, Scenario
from tomato.adapters.postgres.database import run
from tomato.shared.types import Row


def stats(values: list[float]) -> Row:
    v = sorted(values)
    return (
        {
            k: round(v[math.ceil(len(v) * q) - 1], 2)
            for k, q in (("p50", 0.5), ("p95", 0.95), ("p99", 0.99), ("max", 1))
        }
        | {"n": len(v)}
        if v
        else {"n": 0}
    )


def token(person: Row) -> dict[str, str]:
    return {"Authorization": "Bearer " + person["token"]}


def point(i: int, n: int, step: int = 0) -> Row:
    # Distinct pickup points on a small circle, all mutually within range.
    theta = math.tau * i / n
    radius = 0.009 + 0.00005 * math.sin(step / 4)
    return dict(lat=12 + radius * math.sin(theta), lng=77 + radius * math.cos(theta))


async def until(when: float) -> None:
    await asyncio.sleep(max(0, when - time.perf_counter()))


@dataclass
class VisibilityProbe:
    label: str
    revision: int = 0
    sent: float = field(default_factory=time.perf_counter)
    received_ns: int | None = None


class Simulation:
    def __init__(
        self,
        args: argparse.Namespace,
        client: aiohttp.ClientSession,
        db: psycopg.AsyncConnection[Row],
    ) -> None:
        self.args = args
        self.client = client
        origin, port = args.base.rsplit(":", 1)
        self.servers = cycle([f"{origin}:{int(port) + i}" for i in range(args.apis)])
        self.db = db
        self.n = args.riders
        self.samples: dict[str, list[float]] = defaultdict(list)
        self.codes: Counter[str] = Counter()
        self.people: list[Row] = []
        self.probes: dict[int, VisibilityProbe] = {}
        self.probe_lock = asyncio.Lock()
        self.orders: dict[str, int] = {}
        self.ready: dict[str, float] = {}
        self.active: dict[str, int] = {}
        self.delivered: set[str] = set()
        self.offered_at: dict[str, float] = {}
        self.confirmed_at: dict[str, float] = {}
        self.stop = False
        self.silent: set[int] = set()
        self.changed = asyncio.Event()
        self.start = time.perf_counter()
        self.checkpoints: list[Row] = []
        self.errors: list[str] = []
        self.resources: list[Row] = []
        self.auto = args.scenario in {"sustain", "smoke", "demo"}

    async def request(
        self,
        label: str,
        path: str,
        actor: Row | None = None,
        body: Row | None = None,
        headers: dict[str, str] | None = None,
        raw: bytes | None = None,
        allowed: tuple[int, ...] = (200, 201),
        probe: VisibilityProbe | None = None,
    ) -> Row:
        begin = time.perf_counter()
        try:
            result = await self.client.request(
                "GET" if body is None and raw is None else "POST",
                next(self.servers) + "/api/" + path,
                json=body,
                headers=(token(actor) if actor else {}) | (headers or {}),
                data=raw,
            )
        except (aiohttp.ClientError, TimeoutError) as exc:
            self.errors.append(label + " " + type(exc).__name__)
            raise
        data = await result.json()
        if probe and "x-received-ns" in result.headers:
            probe.received_ns = int(result.headers["x-received-ns"])
        if "x-service-ms" in result.headers:
            self.samples["service." + label].append(float(result.headers["x-service-ms"]))
        self.samples[label].append((time.perf_counter() - begin) * 1000)
        self.codes[label + "." + str(result.status)] += 1
        if result.status not in allowed:
            self.errors.append(
                label + " " + str(result.status) + " " + data.get("error", {}).get("code", "")
            )
            raise RuntimeError(self.errors[-1])
        return data

    async def setup(self) -> None:
        async def create(i: int) -> Row:
            data = await self.request(
                "eval",
                "eval/actors",
                body=dict(
                    customers=1, restaurants=1, riders=1, rider_capacity=2, near=point(i, self.n)
                ),
            )
            return {k: arr[0] for k, arr in data.items()}

        await self.db.execute(
            "SELECT ST_DWithin('POINT(0 0)'::geography,'POINT(0.001 0)'::geography,3000)"
        )
        for offset in range(0, self.n, 100):
            self.people.extend(
                await asyncio.gather(*(create(i) for i in range(offset, min(offset + 100, self.n))))
            )
        for offset in range(0, self.n, 100):
            await asyncio.gather(
                *(self.ping(i, 0) for i in range(offset, min(offset + 100, self.n)))
            )
        # Do not start a timed round with initial supply discovery still pending.
        async with asyncio.timeout(30):
            while True:
                work = await (
                    await self.db.execute(
                        "SELECT count(*) n FROM jobs WHERE kind='WakeNearby' AND state IN ('PENDING','RUNNING')"
                    )
                ).fetchone()
                if work and not work["n"]:
                    break
                await asyncio.sleep(0.05)

    async def ping(self, i: int, step: int) -> None:
        rider = self.people[i]["riders"]
        label = "P3.initial" if step == 0 else "P3.moving"
        if self.args.scenario == Scenario.CONTENTION and step == 1:
            label = "P3.synchronized"
        probe = VisibilityProbe(label)
        result = await self.request(
            "ping",
            f"riders/{rider['id']}/location",
            rider,
            point(i, self.n, step) | dict(source_session="sim", source_sequence=step),
            probe=probe,
        )
        if not result["accepted"]:
            raise RuntimeError("unexpected rejected location")
        probe.revision = result["revision"]
        self.probes[int(rider["id"])] = probe
        async with self.probe_lock:
            if self.probes:
                batch, self.probes = self.probes, {}
                positions = await (
                    await self.db.execute(
                        """SELECT rider_id,revision FROM rider_positions WHERE rider_id=ANY(%s)
                    AND ST_DWithin(position,ST_SetSRID(ST_MakePoint(77,12),4326)::geography,3000)""",
                        (list(batch),),
                    )
                ).fetchall()
                visible = {row["rider_id"]: row["revision"] for row in positions}
                observed = time.perf_counter()
                observed_ns = time.time_ns()
                for rid, sample in batch.items():
                    if visible.get(rid, 0) < sample.revision:
                        raise RuntimeError("location invisible")
                    for name in (sample.label, "P3"):
                        self.samples[name].append((observed - sample.sent) * 1000)
                        if sample.received_ns is not None:
                            self.samples["service." + name].append(
                                (observed_ns - sample.received_ns) / 1e6
                            )

    async def status(self, oid: str, person: Row, status: str) -> Row:
        return await self.request(
            "P2." + status, f"orders/{oid}/status", person, dict(status=status)
        )

    async def place(self, index: int, ready: bool = True) -> str:
        i = index % self.n
        kitchen = self.people[i]["restaurants"]
        customer = self.people[i]["customers"]
        order = await self.request(
            "P2.create",
            "orders",
            customer,
            dict(
                restaurant_id=kitchen["id"],
                items=[dict(menu_item_id=kitchen["id"] + "1", quantity=1)],
                dropoff=dict(lat=12.02, lng=77.02),
            ),
            {"Idempotency-Key": f"basket-{index}"},
        )
        oid = order["id"]
        self.orders[oid] = i
        event = dict(
            id="payment-" + oid,
            type="payment.succeeded",
            data=dict(order_id=oid, amount=order["total"]),
        )
        raw = json.dumps(event).encode()
        ts = str(int(time.time()))
        digest = hmac.digest(
            os.environ["WEBHOOK_SECRET"].encode(), ts.encode() + b"." + raw, "sha256"
        ).hex()
        await self.request(
            "P2.webhook",
            "payments/webhook",
            raw=raw,
            headers={"X-Signature": f"t={ts},v1={digest}"},
        )
        await self.status(oid, kitchen, "ACCEPTED")
        if ready:
            await self.ready_order(oid)
        return oid

    async def ready_order(self, oid: str) -> None:
        self.ready[oid] = time.perf_counter()
        await self.status(oid, self.people[self.orders[oid]]["restaurants"], "READY")
        if self.args.scenario not in (Scenario.COOPERATIVE, Scenario.CONTENTION):
            await self.request(
                "P1.read", "orders/" + oid, self.people[self.orders[oid]]["customers"]
            )

    async def deliver(self, oid: str) -> None:
        rider = self.people[self.active[oid]]["riders"]
        await self.status(oid, rider, "PICKED_UP")
        await self.status(oid, rider, "DELIVERED")
        del self.active[oid]
        self.delivered.add(oid)
        self.changed.set()

    async def poll(self, i: int) -> None:
        rider = self.people[i]["riders"]
        path = f"riders/{rider['id']}/offers"
        data = await self.request("P1.offers", path, rider)
        for offer in data["offers"]:
            oid = offer["order_id"]
            if oid not in self.offered_at:
                self.offered_at[oid] = time.time()
                self.samples[
                    "client.ready_to_poll"
                    if len(self.offered_at) <= 2 * self.n or self.args.scenario != "burst"
                    else "waiting.offer"
                ].append((time.perf_counter() - self.ready[oid]) * 1000)
            result = await self.request(
                "P2.accept",
                path + "/" + offer["offer_id"] + "/accept",
                rider,
                {},
                allowed=(200, 409),
            )
            if "error" in result:
                continue
            if oid in self.active or oid in self.delivered:
                raise RuntimeError("duplicate assignment")
            self.active[oid] = i
            self.confirmed_at[oid] = time.time()
            self.changed.set()
            elapsed = time.perf_counter() - self.ready[oid]
            if (
                self.args.scenario == "burst"
                and len(self.active) + len(self.delivered) > 2 * self.n
            ):
                self.samples["waiting.assignment"].append(elapsed * 1000)
            else:
                self.samples["client.ready_to_accept"].append(elapsed * 1000)
            if self.auto:
                await self.deliver(oid)

    async def ride(self, i: int) -> None:
        epoch = self.ride_start + i / self.n
        tick = 0
        while not self.stop:
            await until(epoch + tick)
            if self.stop:
                break
            if tick and tick % 5 == i % 5 and i not in self.silent:
                await self.ping(i, (tick + 4) // 5 + int(self.args.scenario == Scenario.CONTENTION))
            if self.args.scenario != "expiry":
                await self.poll(i)
            tick += 1

    async def monitor(self) -> None:
        processes = [psutil.Process(int(pid)) for pid in self.args.pids.split(",") if pid]
        processes = [child for p in processes for child in [p, *p.children(recursive=True)]]
        while not self.stop:
            row = await (
                await self.db.execute("""
               WITH loads AS (SELECT r.id,r.active_load,r.capacity,count(a.offer_id) actual
                 FROM riders r LEFT JOIN assignments a ON a.rider_id=r.id AND a.ended_at IS NULL
                 GROUP BY r.id,r.active_load,r.capacity)
               SELECT count(*) FILTER (WHERE active_load<>actual OR actual>capacity) drift,
               max(actual) peak,sum(actual)::int active,
               (SELECT count(*) FROM rider_positions WHERE received_at>statement_timestamp()-interval '60 seconds') online,
               (SELECT count(*) FROM orders WHERE status='READY' AND next_search_at IS NOT NULL) searching,
               (SELECT count(*) FROM jobs WHERE state='FAILED') failed,
               (SELECT count(*) FROM jobs WHERE state='PENDING' AND due_at<=now()) backlog,
               (SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND wait_event_type='Lock') waits,
               (SELECT coalesce(max(extract(epoch FROM now()-due_at)),0)::float FROM jobs WHERE state='PENDING' AND due_at<=now()) lag
               FROM loads""")
            ).fetchone()
            if row:
                if self.args.scenario == "burst" and row["online"] != 100:
                    raise RuntimeError("A rider lost presence during the burst")
                if row["drift"] or row["failed"]:
                    raise RuntimeError(f"database invariant {row}")
                row.update(
                    cpu=[round(p.cpu_times().user + p.cpu_times().system, 2) for p in processes],
                    t=round(time.perf_counter() - self.start, 1),
                    rss=round(sum(p.memory_info().rss for p in processes) / 1048576, 1),
                )
                self.resources.append(row)
                if len(self.resources) % 10 == 1:
                    print(row, flush=True)
            await asyncio.sleep(1)

    async def checkpoint(
        self, active: int, delivered: int, waiting: int, budget: float = 30
    ) -> None:
        deadline = time.perf_counter() + budget
        try:
            async with asyncio.timeout(budget):
                while (len(self.active), len(self.delivered)) != (active, delivered):
                    self.changed.clear()
                    await self.changed.wait()
        except TimeoutError:
            pass
        row = await (
            await self.db.execute("""
            SELECT count(*) orders,count(a.offer_id) active,count(*) FILTER(WHERE o.status='DELIVERED') delivered,
            count(*) FILTER(WHERE o.status='READY' AND a.offer_id IS NULL) waiting,
            count(*) FILTER(WHERE o.status='READY' AND a.offer_id IS NULL AND o.next_search_at IS NULL
              AND NOT EXISTS (SELECT FROM offers i WHERE i.order_id=o.id AND i.state='OPEN')) stranded,
            count(*) FILTER(WHERE o.status='READY' AND a.offer_id IS NULL AND EXISTS
             (SELECT FROM order_events e WHERE e.order_id=o.id AND event_type='NO_ELIGIBLE_RIDER')) shortage,
            coalesce(max(extract(epoch FROM now()-ready_at)) FILTER(WHERE o.status='READY' AND a.offer_id IS NULL),0)::float oldest_s
            FROM orders o LEFT JOIN assignments a ON a.order_id=o.id AND a.ended_at IS NULL""")
        ).fetchone()
        assert row
        row["elapsed_s"] = round(budget + time.perf_counter() - deadline, 3)
        self.checkpoints.append(row)
        print("checkpoint", row, flush=True)
        if (row["active"], row["delivered"], row["waiting"], row["stranded"]) != (
            active,
            delivered,
            waiting,
            0,
        ) or row["elapsed_s"] > budget:
            raise RuntimeError("allocation checkpoint failed")

    async def prepare_round(self, iteration: int) -> list[str]:
        orders = []
        for offset in range(0, self.n, 5):
            orders.extend(
                await asyncio.gather(
                    *(
                        self.place(iteration * self.n + i, False)
                        for i in range(offset, min(offset + 5, self.n))
                    )
                )
            )
        return orders

    async def flow(self) -> None:
        scenario = self.args.scenario
        if scenario == "expiry":
            await expiry(self)
            return
        if scenario == "streams":
            await StreamProbe(self).exercise()
            return
        if scenario in (Scenario.COOPERATIVE, Scenario.CONTENTION):
            for iteration in range(5 if scenario == Scenario.COOPERATIVE else 1):
                orders = (
                    await self.prepare_round(iteration)
                    if scenario == Scenario.COOPERATIVE
                    else list(self.orders)
                )
                if scenario == Scenario.COOPERATIVE:
                    await asyncio.gather(*(self.ready_order(oid) for oid in orders))
                await self.checkpoint(self.n, self.n * iteration, 0)
                if any(self.orders[k] != v for k, v in self.active.items()):
                    raise RuntimeError("nearest rider mismatch")
                for offset in range(0, len(orders), 5):
                    await asyncio.gather(
                        *(self.deliver(oid) for oid in orders[offset : offset + 5])
                    )
            return
        duration = (
            self.args.duration or {"sustain": 1800, "smoke": 10, "demo": 80, "burst": 120}[scenario]
        )
        count = {
            "sustain": math.ceil(duration * 50000 / 86400),
            "smoke": 15,
            "demo": 200,
            "burst": 300,
        }[scenario]
        start = time.perf_counter()
        async with asyncio.TaskGroup() as jobs:
            for i in range(count):
                await until(start + duration * i / count)
                jobs.create_task(self.place(i))
        self.samples["workload_ms"].append((time.perf_counter() - start) * 1000)
        if scenario == "burst":
            await self.checkpoint(200, 0, 100)
            release = list({r: oid for oid, r in self.active.items()}.values())
            if len(release) != 100:
                raise RuntimeError("supply distribution")
            self.release = time.perf_counter()
            for offset in range(0, len(release), 10):
                await asyncio.gather(*(self.deliver(k) for k in release[offset : offset + 10]))
            await self.checkpoint(200, 100, 0)
            self.samples["supply_return_ms"].append((time.perf_counter() - self.release) * 1000)
        else:
            await until(start + duration)
            await self.checkpoint(0, count, 0)

    async def validate(self) -> None:
        await self.setup()
        orders = await self.prepare_round(0) if self.args.scenario == Scenario.CONTENTION else []
        self.start = time.perf_counter()
        async with asyncio.TaskGroup() as group:
            group.create_task(self.monitor())
            if orders:
                async with asyncio.TaskGroup() as wave:
                    for i, oid in enumerate(orders):
                        wave.create_task(self.ping(i, 1))
                        wave.create_task(self.ready_order(oid))
            self.ride_start = time.perf_counter()
            for i in range(self.n):
                group.create_task(self.ride(i))
            try:
                await self.flow()
            finally:
                self.stop = True
        drain = time.perf_counter()
        async with asyncio.timeout(30):
            while True:
                stuck = await (
                    await self.db.execute("""SELECT count(*) n FROM jobs WHERE
                   state='RUNNING' OR (state='PENDING' AND due_at<=now())""")
                ).fetchone()
                if stuck and not stuck["n"]:
                    break
                await asyncio.sleep(0.1)
        self.samples["drain_ms"].append((time.perf_counter() - drain) * 1000)
        summary = await (
            await self.db.execute("""
            WITH edges AS (
              SELECT rider_id,assigned_at ts,1 delta FROM assignments UNION ALL
              SELECT rider_id,ended_at,-1 FROM assignments WHERE ended_at IS NOT NULL),
            loads AS (SELECT rider_id,sum(delta) over(partition by rider_id order by ts,delta) n FROM edges)
            SELECT (SELECT count(*) FROM (SELECT order_id FROM assignments GROUP BY order_id HAVING count(*)>1) d) duplicate,
              (SELECT count(*) FROM loads JOIN riders ON riders.id=rider_id WHERE n>capacity OR n<0) overload,
              (SELECT count(*) FROM jobs WHERE state='FAILED') failed,
              (SELECT count(*) FROM orders) orders,(SELECT count(*) FROM assignments) grants,
              (SELECT count(*) FROM payment_events WHERE outcome='APPLIED') paid,
              (SELECT count(*) FROM tracking WHERE first_eta IS NOT NULL) eta_count,
              (SELECT avg(abs(extract(epoch FROM delivered_at-first_eta)))::float FROM tracking t JOIN orders o ON t.order_id=o.id) eta_error_s
        """)
        ).fetchone()
        assert summary
        rows = await (
            await self.db.execute("""SELECT
              extract(epoch from min(i.issued_at)-o.ready_at)::float * 1000 offer_ms,
              extract(epoch from min(a.assigned_at)-o.ready_at)::float * 1000 assignment_ms,
              o.id, o.ready_at, exists(select from order_events e WHERE e.order_id=o.id AND e.event_type='NO_ELIGIBLE_RIDER') shortage
              FROM orders o JOIN offers i ON i.order_id=o.id JOIN assignments a ON a.order_id=o.id
              GROUP BY o.id,o.ready_at""")
        ).fetchall()
        for r in rows:
            prefix = "shortage" if r["shortage"] else "supply"
            oid = str(r["id"])
            if oid in self.offered_at:
                ready = r["ready_at"].timestamp()
                key = "waiting." if r["shortage"] else ""
                self.samples[key + "P4"].append((self.offered_at[oid] - ready) * 1000)
                self.samples[key + "P6"].append((self.confirmed_at[oid] - ready) * 1000)
            for k in ("offer_ms", "assignment_ms"):
                self.samples[prefix + "." + k].append(r[k])
        self.summary = summary
        if self.args.scenario == "burst":
            times = await (
                await self.db.execute("""SELECT extract(epoch from max(placed_at)-min(placed_at))::float placements_s,
                extract(epoch from max(ready_at)-min(placed_at))::float ready_s FROM orders""")
            ).fetchone()
            assert times
            summary.update(times)
            if times["ready_s"] > 120 or summary["grants"] != 300:
                raise RuntimeError("Burst load or dispatch target missed")
        if (
            any(summary[k] for k in ("duplicate", "overload", "failed"))
            or summary["orders"] != summary["paid"]
            or self.errors
        ):
            raise RuntimeError("invariant failure")

    def report(self) -> Row:
        return dict(
            scenario=self.args.scenario,
            riders=self.n,
            apis=self.args.apis,
            workers=len(self.args.pids.split(",")) - self.args.apis if self.args.pids else None,
            elapsed_s=round(time.perf_counter() - self.start, 3),
            misses={
                k: sum(x > LIMIT_MS[k.removeprefix("service.")[:2]] for x in v)
                for k, v in self.samples.items()
                if k.removeprefix("service.")[:2] in LIMIT_MS
            },
            summary=getattr(self, "summary", None),
            requests=dict(self.codes),
            measurements={k: stats(v) for k, v in self.samples.items()},
            resources=self.resources,
            checkpoints=self.checkpoints,
            errors=self.errors,
        )


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "scenario", nargs="?", type=Scenario, choices=list(Scenario), default=Scenario.DEMO
    )
    parser.add_argument("--apis", type=int, default=1)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--riders", type=int, default=100)
    parser.add_argument("--duration", type=int)
    parser.add_argument("--pids", default="")
    parser.add_argument("--output", type=Path, default=Path("report.json"))
    args = parser.parse_args()
    url = (
        make_url(os.environ["DATABASE_URL"])
        .set(drivername="postgresql")
        .render_as_string(hide_password=False)
    )
    async with (
        await psycopg.AsyncConnection.connect(url, row_factory=dict_row, autocommit=True) as db,
        aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(
                limit=240 if args.scenario == Scenario.CONTENTION else 120
            ),
            timeout=aiohttp.ClientTimeout(total=20),
            trust_env=False,
        ) as client,
    ):
        sim = Simulation(args, client, db)
        try:
            await sim.validate()
        finally:
            report = sim.report()
            args.output.write_text(json.dumps(report, indent=2, default=str))
            print({k: v for k, v in report.items() if k != "resources"}, flush=True)


if __name__ == "__main__":
    run(main())
