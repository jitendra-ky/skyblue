from __future__ import annotations

from tomato.adapters.postgres.database import Database, run
from tomato.bootstrap import Application
from tomato.config import Settings


async def main() -> None:
    settings = Settings(enable_model=False)
    db = Database(settings.database_url, settings.worker_pool_size)
    try:
        await db.preflight()
        await Application(settings, db).runner.serve()
    finally:
        await db.close()


if __name__ == "__main__":
    run(main())
