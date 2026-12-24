FROM ghcr.io/astral-sh/uv:0.9 AS uv
FROM python:3.12-slim
COPY --from=uv /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1
COPY tomato ./tomato
COPY migrations ./migrations
COPY alembic.ini .
USER 10001
CMD ["uvicorn", "tomato.api:app", "--host", "0.0.0.0", "--port", "8000"]
