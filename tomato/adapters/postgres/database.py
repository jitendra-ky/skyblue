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
    return asyncio.run(
        main, loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None
    )


class Database:
    def __init__(self, url: str, size: int = 24) -> None:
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
                "prepare_threshold": None,
            },
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def health(self) -> bool:
        async with self.sessions() as session:
            return await session.scalar(text("select 1")) == 1

    async def close(self) -> None:
        await self.engine.dispose()
