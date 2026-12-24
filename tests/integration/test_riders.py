from __future__ import annotations

import pytest
from sqlalchemy import text

from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.riders import SqlRiderUnitOfWork
from tomato.adapters.postgres.unit_of_work import transact
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row


@pytest.mark.anyio
async def test_nearest(app: Application, db: Database, people: list[Principal]) -> None:
    _, _, r1, r2 = people

    async def ping(r: Principal, p: float, seq: int) -> Row:
        return await app.call(
            lambda h: h.report.handle(
                r, r.id, dict(lat=12, lng=p, source_session="a", source_sequence=seq)
            )
        )

    async def nearby() -> list[int]:
        rows = await transact(db, lambda tx: SqlRiderUnitOfWork(tx).nearby(12, 77))
        return [r["id"] for r in rows]

    assert await nearby() == []
    await ping(r2, 77, 1)
    await ping(r1, 77, 1)
    assert await nearby() == [r1.id, r2.id]
    assert not (await ping(r1, 79, 1))["accepted"]
    await ping(r1, 77.01, 2)
    assert await nearby() == [r2.id, r1.id]
    await ping(r1, 79, 3)
    assert await nearby() == [r2.id]
    with pytest.raises(Refusal):
        await app.call(lambda h: h.report.handle(r1, r2.id, dict(lat=0, lng=0)))
    async with db.sessions.begin() as s:
        await s.execute(
            text(
                "update rider_positions set received_at=now()-interval '60 s',usable_at=now()-interval '60 s'"
            )
        )
    assert await nearby() == []


@pytest.mark.anyio
async def test_inclusive_three_kilometres_in_all_directions(
    app: Application, db: Database, people: list[Principal]
) -> None:
    rider = people[2]
    await app.call(lambda h: h.report.handle(rider, rider.id, dict(lat=12, lng=77)))
    for metres in (2999.999, 3000.0, 3000.0005):
        for bearing in (0, 90, 180, 270):
            async with db.sessions.begin() as s:
                await s.execute(
                    text("""UPDATE rider_positions
                   SET position=ST_Project('POINT(77 12)'::geography,:metres,radians(:bearing))"""),
                    {"metres": metres, "bearing": bearing},
                )
            rows = await transact(db, lambda tx: SqlRiderUnitOfWork(tx).nearby(12, 77))
            assert [row["id"] for row in rows] == ([rider.id] if metres <= 3000 else []), (
                metres,
                bearing,
            )
