# Tomato Live

FastAPI and a separate job worker share a PostgreSQL database. See [design and contracts](docs/README.md) and [verification](docs/implementation_guide.md).

Use Python 3.12 with uv. Run `uv sync --locked`, copy `.env.example` to `.env`, set an independent random JWT secret (32 bytes or more) and webhook secret, and point DATABASE_URL to an empty PostGIS-capable database. Use a separate database named with a `_test` suffix for TEST_DATABASE_URL. Tests own that database.

Run `uv run alembic upgrade head`, then `uv run uvicorn tomato.api:app`. Check [health](http://localhost:8000/health) and [API docs](http://localhost:8000/docs). Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`.
