import asyncio
import json
import socket

import pytest
import uvicorn
from httpx import AsyncClient

from tests.contract.test_http import bearer
from tests.helpers import assign, ping
from tomato.api import create_app
from tomato.bootstrap import Application
from tomato.config import Settings
from tomato.identity.contracts import Principal
from tomato.shared.types import Row


@pytest.mark.anyio
async def test_uvicorn_live_stream(
    settings: Settings, app: Application, people: list[Principal], profiles: Row, basket: Row
) -> None:
    oid = await assign(app, people, basket)
    rider = people[2]
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), log_level="warning", access_log=False)
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                    await asyncio.sleep(0.01)
                async with (
                    AsyncClient(base_url=f"http://127.0.0.1:{port}") as client,
                    client.stream(
                        "GET", f"/api/orders/{oid}/track", headers=bearer(profiles["customers"][0])
                    ) as response,
                ):
                    lines = response.aiter_lines()

                    async def frame() -> Row:
                        async for line in lines:
                            if line.startswith("data: "):
                                return json.loads(line[6:])
                        raise AssertionError("unexpected EOF")

                    assert (await frame())["status"] == "READY"
                    await ping(app, rider, lng=77.002)
                    assert (await frame())["position"]["lng"] == 77.002
                    await app.call(lambda h: h.status.handle(rider, oid, "PICKED_UP"))
                    assert (await frame())["status"] == "PICKED_UP"
                    await app.call(lambda h: h.status.handle(rider, oid, "DELIVERED"))
                    last = await frame()
                    assert last["status"] == "DELIVERED" and last["position"] is None
                    assert not any([line async for line in lines])
        finally:
            server.should_exit = True
            await task
