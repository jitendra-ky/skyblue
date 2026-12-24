"""Print a short-lived token for a new local operations account to the invoking terminal."""

from __future__ import annotations

from tomato.adapters.postgres.database import Database, run
from tomato.adapters.postgres.identity import SqlIdentityRepository
from tomato.adapters.postgres.unit_of_work import Transaction, transact
from tomato.config import Settings
from tomato.http.auth import JwtAuth


async def main() -> None:
    settings = Settings()
    db = Database(settings.database_url)

    async def provision(tx: Transaction) -> str:
        repo = SqlIdentityRepository(tx)
        admin = await repo.required("INSERT INTO actors(role) VALUES('ADMIN') RETURNING id")
        return JwtAuth(settings, repo).issue(admin["id"], "ADMIN")

    try:
        print(await transact(db, provision))
    finally:
        await db.close()


if __name__ == "__main__":
    run(main())
