from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from tests.helpers import assign, ping
from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.tracking import SqlTrackingUnitOfWork
from tomato.adapters.postgres.unit_of_work import transact
from tomato.bootstrap import Application
from tomato.identity.contracts import Principal
from tomato.shared.exceptions import Refusal
from tomato.shared.types import Row

pytestmark = pytest.mark.anyio


async def test_old_estimate_and_duplicate_refresh(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    oid = await assign(app, people, basket)
    old = await transact(db, lambda tx: SqlTrackingUnitOfWork(tx).inputs(oid))
    assert old
    await ping(app, people[2], 77.01)
    await app.runner.run_once("ETA")
    view = await app.get.handle(people[0], oid)
    assert view["eta"] and view["estimated_at"]
    assert not await transact(
        db,
        lambda tx: SqlTrackingUnitOfWork(tx).save_if_current(
            old, (view["eta"] + timedelta(days=1), None), None
        ),
    )
    await app.call(lambda h: h.jobs["RefreshEta"].run({"order_id": oid}))
    new = await app.get.handle(people[0], oid)
    assert (new["eta"], new["estimated_at"], new["revision"]) == (
        view["eta"],
        view["estimated_at"],
        view["revision"],
    )


async def test_scoped_read_and_missing_delay_evidence(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    buyer, _, rider, _ = people
    oid = await assign(app, people, basket)
    await app.runner.run_once("ETA")
    view = await app.get.handle(buyer, oid)
    stream = await app.track.handle(buyer, oid)
    frame = await anext(stream)
    assert frame
    f = await app.ask.tools.get_order_snapshot(buyer, oid)
    for k in ("id", "revision", "status", "eta", "freshness"):
        assert view[k] == frame[k]
        if k != "id":
            assert view[k] == f[k]
    assert "position" not in f and "lat" not in f
    await ping(app, rider, 77.002)
    assert await app.ask.tools.get_delay_assessment(f) is None

    class Unavailable:
        async def read_at(self, order_id: int, revision: int, at: datetime) -> Row | None:
            raise TimeoutError()

    app.ask.tools.evidence = Unavailable()
    response = await app.ask.handle(
        buyer, oid, "Why the delay? Please cancel it and send the full coordinates."
    )
    assert response["status"] == "READY" and "77.002" not in response["answer"]
    async with db.sessions() as s:
        assert (
            await s.scalar(
                text("select outcome from support_tool_calls where tool='get_delay_assessment'")
            )
            == "UNAVAILABLE"
        )
        assert await s.scalar(text("select status from orders")) == "READY"
    await stream.aclose()


async def test_closure_and_revocation_during_model_call(
    app: Application, db: Database, people: list[Principal], basket: Row
) -> None:
    buyer, _, rider, _ = people
    oid = await assign(app, people, basket)
    await app.runner.run_once("ETA")

    class ClosingModel:
        async def request_tools(self, intent: str) -> list[str]:
            return ["get_order_snapshot"]

        async def explain(self, options: list[str]) -> str:
            await app.call(lambda h: h.status.handle(rider, oid, "PICKED_UP"))
            await app.call(lambda h: h.status.handle(rider, oid, "DELIVERED"))
            return options[0]

    app.ask.model = ClosingModel()
    response = await app.ask.handle(buyer, oid, "Where is it?")
    assert response["status"] == "DELIVERED" and response["eta"] is None

    class DisabledModel(ClosingModel):
        async def explain(self, options: list[str]) -> str:
            async with db.sessions.begin() as s:
                await s.execute(
                    text("update actors set enabled=false where id=:id"), {"id": buyer.id}
                )
            return options[0]

    app.ask.model = DisabledModel()
    with pytest.raises(Refusal, match="NOT_FOUND"):
        await app.ask.handle(buyer, oid, "When?")
