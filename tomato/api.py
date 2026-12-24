import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.config import Settings
from tomato.http.errors import install_errors
from tomato.http.routes import HttpRoutes


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.database_url, settings.pool_size)
    services = Application(settings, db)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        hub = asyncio.create_task(services.hub.serve())
        try:
            yield
        finally:
            hub.cancel()
            with suppress(asyncio.CancelledError):
                await hub
            await db.close()

    api = FastAPI(title="Tomato Live", version="0.1.0", lifespan=lifespan, redirect_slashes=False)
    api.state.services = services
    api.state.db = db
    install_errors(api)
    HttpRoutes(services).register(api)

    @api.get("/health", include_in_schema=False)
    async def health() -> dict[str, str]:
        await db.health()
        return {"status": "ok"}

    return api


app = create_app()
