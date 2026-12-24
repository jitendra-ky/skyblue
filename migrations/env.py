from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import Connection, make_url

from tomato.config import Settings

url = make_url(context.config.attributes.get("url") or Settings().database_url).set(
    drivername="postgresql+psycopg"
)


if url.host and url.host.endswith(".neon.tech"):
    url = url.set(host=url.host.replace("-pooler.", "."))


def migrate(connection: Connection | None = None) -> None:
    if connection is None:
        context.configure(url=url, literal_binds=True)
    else:
        context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    migrate()
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as conn:
        migrate(connection=conn)
    engine.dispose()
