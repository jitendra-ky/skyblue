"""Expiry and customer experience scenarios for the HTTP simulator."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

import aiohttp

from tomato.shared.types import Row

if TYPE_CHECKING:
    from scripts.simulator import Simulation


async def expiry(sim: Simulation) -> None:
    """Ignore one invitation until the timer creates a visible replacement."""
    oid = await sim.place(0)

    async def invitation(after: int) -> Row:
        async with asyncio.timeout(40):
            while True:
                row = await (
                    await sim.db.execute(
                        "SELECT id, rider_id, expires_at FROM offers WHERE order_id=%s AND state='OPEN' AND id>%s",
                        (int(oid), after),
                    )
                ).fetchone()
                if row:
                    return row
                await asyncio.sleep(0.04)

    async def visible(invite: Row) -> tuple[str, Row]:
        rider = next(
            x["riders"] for x in sim.people if x["riders"]["id"] == str(invite["rider_id"])
        )
        path = f"riders/{rider['id']}/offers"
        entries = await sim.request("P1.offers", path, rider)
        if entries["offers"] != [dict(offer_id=str(invite["id"]), order_id=oid)]:
            raise RuntimeError("Not visible to the intended rider")
        return path + "/" + str(invite["id"]) + "/accept", rider

    first = await invitation(0)
    path, actor = await visible(first)
    await asyncio.sleep(max(0, first["expires_at"].timestamp() - time.time()))
    second = await invitation(first["id"])
    if second["rider_id"] == first["rider_id"]:
        raise RuntimeError("Cooldown violation")
    new_path, replacement = await visible(second)
    sim.samples["P5"].append((time.time() - first["expires_at"].timestamp()) * 1000)
    await sim.request("late", path, actor, {}, allowed=(409,))
    await sim.request("P2.accept", new_path, replacement, {})
    sim.active[oid] = next(i for i, p in enumerate(sim.people) if p["riders"] == replacement)
    await sim.deliver(oid)
    await sim.checkpoint(0, 1, 0)


@dataclass
class StreamProbe:
    sim: Simulation
    snapshots: dict[str, Row] = field(default_factory=dict)
    changes: dict[tuple[str, str], float] = field(default_factory=dict)
    finished: set[str] = field(default_factory=set)
    updated: asyncio.Event = field(default_factory=asyncio.Event)

    async def wait_for(self, status: str, orders: list[str]) -> None:
        async with asyncio.timeout(15):
            while not all(self.snapshots.get(k, {}).get("status") == status for k in orders):
                self.updated.clear()
                await self.updated.wait()

    async def gap(self, oid: str) -> None:
        """Withhold one rider's GPS updates until both expiry transitions arrive."""
        rider = self.sim.active[oid]
        self.sim.silent.add(rider)
        try:
            for state in ("LAST_KNOWN", "UNAVAILABLE", "FRESH"):
                if state == "FRESH":
                    self.sim.silent.remove(rider)
                async with asyncio.timeout(65):
                    while self.snapshots.get(oid, {}).get("freshness") != state:
                        self.updated.clear()
                        await self.updated.wait()
                view = self.snapshots[oid]
                if state != "FRESH" and view["eta"] is not None:
                    raise RuntimeError("ETA exposed during GPS gap")
                if bool(view["position"]) != (state != "UNAVAILABLE"):
                    raise RuntimeError("Wrong GPS visibility")
                self.sim.codes["gps." + state] += 1
        finally:
            self.sim.silent.discard(rider)

    async def watch(self, client: aiohttp.ClientSession, oid: str, reconnect: bool) -> None:
        sim = self.sim
        actor = sim.people[sim.orders[oid]]["customers"]
        headers = {"Authorization": "Bearer " + actor["token"]}
        begin = time.perf_counter()
        last = (-1, -1)
        opened = time.time()
        async with client.get(
            next(sim.servers) + "/api/orders/" + oid + "/track", headers=headers
        ) as response:
            if response.status != 200 or response.content_type != "text/event-stream":
                raise RuntimeError(f"Could not open SSE ({response.status})")
            async for line in response.content:
                if line.startswith(b"id: "):
                    order, revision, phase = line[4:].decode().strip().split(":")
                    current = (int(revision), int(phase))
                    if order != oid or current <= last:
                        raise RuntimeError("SSE cursor regressed")
                if not line.startswith(b"data: "):
                    continue
                view = json.loads(line[6:])
                now = time.time()
                if view["id"] != oid or view["revision"] != current[0]:
                    raise RuntimeError("SSE data outside stream")
                if last == (-1, -1):
                    sim.samples["P8.reconnect" if reconnect else "P8.open"].append(
                        (time.perf_counter() - begin) * 1000
                    )
                    if reconnect and view["status"] not in ("CANCELLED", "DELIVERED"):
                        raise RuntimeError("Terminal reconnect returned stale order")
                last = current
                old = self.snapshots.get(oid, {})
                if view["status"] != old.get("status"):
                    self.changes[oid, view["status"]] = now
                position = view["position"]
                if position:
                    observed = position["observed_at"]
                    if observed != (old.get("position") or {}).get("observed_at"):
                        ts = datetime.fromisoformat(observed).timestamp()
                        if ts >= opened and old.get("position"):
                            sim.samples["P7.position"].append((now - ts) * 1000)
                if view["status"] in ("CANCELLED", "DELIVERED"):
                    if position or view["eta"] or view["estimated_at"] or view["freshness"]:
                        raise RuntimeError("Live data survived closure")
                    self.finished.add(oid)
                self.snapshots[oid] = view
                self.updated.set()
                sim.codes["frames"] += 1
            if oid not in self.finished or last == (-1, -1):
                raise RuntimeError("Premature EOF")
            sim.codes["SSE.EOF"] += 1

    async def exercise(self) -> None:
        sim = self.sim
        orders = []
        for i in range(0, 300, 5):
            orders.extend(await asyncio.gather(*(sim.place(j, False) for j in range(i, i + 5))))
        moving = orders[:200]
        async with (
            aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(limit=310),
                timeout=aiohttp.ClientTimeout(total=420, sock_read=25),
            ) as stream_client,
            asyncio.TaskGroup() as watchers,
        ):
            for i in range(0, 300, 10):
                for oid in orders[i : i + 10]:
                    watchers.create_task(self.watch(stream_client, oid, False))
                await asyncio.sleep(0.15)
            await self.wait_for("ACCEPTED", orders)
            sim.checkpoints.append({"streams": len(self.snapshots)})
            for offset in range(0, 200, 4):
                await asyncio.gather(*(sim.ready_order(k) for k in moving[offset : offset + 4]))
                await asyncio.sleep(0.5)
            await sim.checkpoint(200, 0, 0)
            await self.wait_for("READY", moving)
            await self.gap(moving[0])
            for status, keys in [
                ("PICKED_UP", moving),
                ("DELIVERED", moving),
                ("CANCELLED", orders[200:]),
            ]:
                for i in range(0, len(keys), 5):
                    await asyncio.gather(
                        *(
                            sim.status(
                                k,
                                sim.people[sim.orders[k]]["restaurants"]
                                if status == "CANCELLED"
                                else sim.people[sim.active[k]]["riders"],
                                status,
                            )
                            for k in keys[i : i + 5]
                        )
                    )
                    if status == "DELIVERED":
                        for k in keys[i : i + 5]:
                            sim.delivered.add(k)
                            del sim.active[k]
                    await asyncio.sleep(0.1)
                await self.wait_for(status, keys)
        if len(self.finished) != 300:
            raise RuntimeError("Not all streams reached terminal state")
        async with aiohttp.ClientSession() as client:
            for i in range(0, 300, 10):
                await asyncio.gather(*(self.watch(client, k, True) for k in orders[i : i + 10]))
        events = await (
            await sim.db.execute("""SELECT order_id,event_type,happened_at FROM order_events
            WHERE event_type IN ('READY','PICKED_UP','DELIVERED','CANCELLED')""")
        ).fetchall()
        for event in events:
            key = (str(event["order_id"]), event["event_type"])
            sim.samples["P7.status"].append(
                1000 * (self.changes[key] - event["happened_at"].timestamp())
            )
        if len(events) != 700 or not sim.samples["P7.position"]:
            raise RuntimeError("Missing stream measurements")
        await sim.checkpoint(0, 200, 0)
