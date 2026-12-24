from __future__ import annotations

import asyncio
import sys
from collections.abc import Coroutine
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def run[T](main: Coroutine[Any, Any, T]) -> T:
    # Psycopg on Windows requires a selector.
    if sys.platform == "win32":
        import winloop

        return asyncio.run(main, loop_factory=winloop.new_event_loop)
    return asyncio.run(main)


class Database:
    def __init__(self, url: str, size: int = 24) -> None:
        self.size = size
        self.engine = create_async_engine(
            make_url(url).set(drivername="postgresql+psycopg"),
            pool_size=size,
            max_overflow=0,
            pool_timeout=3,
            pool_recycle=240,
            isolation_level="READ COMMITTED",
            hide_parameters=True,
            connect_args={
                "connect_timeout": 8,
                "prepare_threshold": 5
                if make_url(url).host in {"localhost", "127.0.0.1"}
                else None,
            },
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        # Each read is a single statement. The engines share one connection pool.
        self.reads = async_sessionmaker(self.engine.execution_options(isolation_level="AUTOCOMMIT"))

    async def health(self) -> bool:
        async with self.sessions() as session:
            return bool(
                await session.scalar(
                    text(
                        "SELECT ST_DWithin('POINT(0 0)'::geography, 'POINT(0.001 0)'::geography, 3000)"
                    )
                )
            )

    async def preflight(self) -> None:
        """Verify spatial queries and initialize a bounded set of connections."""
        async with asyncio.TaskGroup() as checks:
            requests = [checks.create_task(self.health()) for _ in range(min(self.size, 5))]
        if not all(c.result() for c in requests):
            raise RuntimeError("PostGIS health check failed")

    async def close(self) -> None:
        await self.engine.dispose()
