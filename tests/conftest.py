from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import AsyncGenerator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

from tomato.adapters.postgres.database import Database
from tomato.bootstrap import Application
from tomato.config import Settings
from tomato.identity.contracts import Principal
from tomato.shared.types import Role, Row


@pytest.fixture(scope="session")
def anyio_backend() -> tuple[str, Row]:
    return (
        "asyncio",
        {"loop_factory": asyncio.SelectorEventLoop} if sys.platform == "win32" else {},
    )


@pytest.fixture(scope="session")
def settings() -> Settings:
    url = os.environ.get(
        "TEST_DATABASE_URL", "postgresql+psycopg://tomato:local@127.0.0.1:5432/tomato_test"
    )
    if not (make_url(url).database or "").endswith("_test"):
        raise ValueError("TEST_DATABASE_URL must name an isolated *_test database")
    config = Config("alembic.ini")
    config.attributes["url"] = url
    command.upgrade(config, "head")
    return Settings(
        _env_file=None,
        database_url=url,
        eval_enabled=True,
        environment="test",
        jwt_secret="test-only-" * 5,
        webhook_secret="test-webhook",
        aws_bearer_token_bedrock=None,
    )


@pytest.fixture
async def db(settings: Settings) -> AsyncGenerator[Database, None]:
    database = Database(settings.database_url)
    try:
        from sqlalchemy import text

        async with database.sessions.begin() as session:
            await session.execute(text("TRUNCATE actors RESTART IDENTITY CASCADE"))
        yield database
    finally:
        await database.close()


@pytest.fixture
def app(db: Database, settings: Settings) -> Application:
    from tomato.bootstrap import Application

    return Application(settings, db)


@pytest.fixture
async def profiles(app: Application) -> Row:
    return await app.call(
        lambda h: h.eval.handle(
            dict(customers=2, riders=2, restaurants=2, rider_capacity=2, near=dict(lat=12, lng=77))
        )
    )


@pytest.fixture
def people(profiles: Row) -> list[Principal]:
    from tomato.identity.contracts import Principal

    return [
        Principal(int(profiles[group][i]["id"]), Role(group[:-1].upper()))
        for group, i in (("customers", 0), ("restaurants", 0), ("riders", 0), ("riders", 1))
    ]


@pytest.fixture
def basket(people: list[Principal]) -> Row:
    kitchen = people[1].id
    return dict(
        restaurant_id=kitchen,
        items=[dict(menu_item_id=kitchen * 10 + i, quantity=1) for i in (1, 2)],
        key="lunch",
        dropoff=dict(lat=12, lng=77.0344),
    )
