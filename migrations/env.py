from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import make_url

from tomato.config import Settings

url = make_url(context.config.attributes.get("url") or Settings().database_url).set(
    drivername="postgresql+psycopg"
)


if url.host and url.host.endswith(".neon.tech"):
    url = url.set(host=url.host.replace("-pooler.", "."))


def migrate(**connection):
    context.configure(**connection)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    migrate(url=url, literal_binds=True)
else:
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as conn:
        migrate(connection=conn)
    engine.dispose()
