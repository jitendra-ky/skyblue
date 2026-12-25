import asyncio
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.config import Settings
from tomato.http.errors import install_errors
from tomato.http.routes import HttpRoutes
from tomato.shared.exceptions import Refusal


class ServiceTiming:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        received = time.time_ns()
        start = time.perf_counter()

        async def stamp(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"].append((b"x-received-ns", str(received).encode()))
                message["headers"].append(
                    (b"x-service-ms", f"{(time.perf_counter() - start) * 1000:.2f}".encode())
                )
            await send(message)

        await self.app(scope, receive, stamp)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.database_url, settings.pool_size)
    services = Application(settings, db)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        await db.preflight()
        hub = asyncio.create_task(services.hub.serve())
        try:
            yield
        finally:
            hub.cancel()
            with suppress(asyncio.CancelledError):
                await hub
            await db.close()
            if services.model is not None:
                await services.model.aclose()

    api = FastAPI(title="Tomato Live", version="0.1.0", lifespan=lifespan, redirect_slashes=False)
    if settings.environment == "benchmark":
        api.add_middleware(ServiceTiming)
    api.state.services = services
    api.state.db = db
    install_errors(api)
    HttpRoutes(services).register(api)

    @api.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        if not await db.health():
            raise Refusal(503, "STORAGE_UNAVAILABLE")
        return {"status": "ok"}

    return api


app = create_app()
