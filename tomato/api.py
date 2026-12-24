from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from tomato.adapters.postgres.database import Database
from tomato.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    db = Database(settings.database_url, settings.pool_size)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        try:
            yield
        finally:
            await db.close()

    api = FastAPI(title="Tomato Live", version="0.1.0", lifespan=lifespan)
    api.state.db = db

    @api.get("/health", include_in_schema=False, response_model=None)
    async def health() -> dict[str, str] | JSONResponse:
        try:
            if await db.health():
                return {"status": "ok"}
        except SQLAlchemyError:
            pass
        return JSONResponse({"status": "unavailable"}, 503)

    return api


app = create_app()
