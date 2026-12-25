import ast
from pathlib import Path

import pytest

from tomato.adapters.postgres.database import Database
from tomato.adapters.postgres.unit_of_work import Transaction
from tomato.bootstrap import Application
from tomato.config import Settings
from tomato.runner.registry import SPECS


def test_business_dependencies() -> None:
    modules = {"identity", "orders", "payments", "riders", "dispatch", "tracking", "support"}
    for module in modules:
        for source in (Path("tomato") / module).glob("*.py"):
            for statement in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                if isinstance(statement, ast.ImportFrom) and not statement.level:
                    parts = (statement.module or "").split(".")
                    assert parts[0] not in {
                        "fastapi",
                        "sqlalchemy",
                        "psycopg",
                        "langchain_google_genai",
                    }, source
                    if parts[0] == "tomato":
                        assert parts[1] in modules | {"shared"}, source
                        if parts[1] not in {module, "shared"}:
                            assert parts[2:] == ["contracts"], source


@pytest.mark.anyio
async def test_registry(settings: Settings, db: Database) -> None:
    async with db.sessions() as session:
        app = Application(settings, db)
        assert set(app.bind(Transaction(session)).jobs) == set(SPECS)
