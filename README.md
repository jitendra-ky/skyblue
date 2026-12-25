# Tomato Live

A food delivery backend that takes orders, verifies mock payments, dispatches nearby riders and streams location and ETA updates to customers.

[Live API](https://3.132.22.75/) · [Health](https://3.132.22.75/health) · [Architecture](ARCHITECTURE.md) · [API examples](docs/low_level_design/contracts.md) · [Design and tests](docs/README.md)

## Evaluation walkthrough

Use **synthetic data only**. With uv and Python 3.12, run one live delivery from the repo root. This creates test accounts and checks all ten routes.

```sh
uv run --locked python -m scripts.verify_deployment https://3.132.22.75
```

### Test logins

In [Swagger](https://3.132.22.75/docs), run `POST /api/eval/actors` with this body.

```json
{"customers":1,"restaurants":1,"riders":1,"rider_capacity":2,"near":{"lat":12,"lng":77}}
```

Paste the customer, restaurant or rider `token` into **Authorize**. Switch tokens when changing roles. Tokens last two hours. For local admin access, run `uv run python -m scripts.seed` against your local database.

Follow the [manual walkthrough](docs/low_level_design/contracts.md#manual-walkthrough) for menu IDs and payment signing. For live tracking, stream `GET /api/orders/{id}/track` with `Authorization: Bearer <customer-token>`.

## Feature status

| Scope | Status |
| --- | --- |
| M1–M6 | Live. JWT roles, idempotent orders, PostGIS locations, queued dispatch, SSE tracking and signed payments. |
| M7 | Live. Gemini 3.1 Flash-Lite helps answer order questions. Verified replies still work if Gemini is unavailable. |
| G1 and G2 | [Dispatch races](tests/concurrency/) and a [200-order, 100-rider simulator](docs/validation.md#run-a-benchmark) are included. |
| Support rate limit | Live. Five requests per customer, refilling one every ten seconds. |

The [deployed burst test](docs/lightsail_burst.md) reached 300 ready orders in 118.7 seconds with 100 riders and zero double assignments. The first GPS wave exceeded the latency target.

## Run locally

1. Run `uv sync --locked --python 3.12`. Copy [.env.example](.env.example) to `.env`.
2. Set `JWT_SECRET` and `WEBHOOK_SECRET` separately using `uv run python -c "import secrets; print(secrets.token_hex(32))"`. For test logins set `EVAL_ENABLED=true`. In `.env`, set `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey) or use `ENABLE_MODEL=false` for verified replies alone.
3. Start the isolated stack with `docker compose up --build`, then open [local Swagger](http://127.0.0.1:8000/docs). Compose supplies PostGIS and runs migrations.

Without Docker, set `DATABASE_URL` to a dedicated PostgreSQL database with PostGIS available. Run `uv run alembic upgrade head`, then start `uv run python -m scripts.serve` and `uv run python -m tomato.worker` in separate terminals.

For tests, export `TEST_DATABASE_URL` pointing to a dedicated database ending in `_test`. **Pytest truncates application data there.** Run `uv run pytest -q`. See [CI](.github/workflows/test.yml) and [deployment settings](docs/deployment.md).

## AI usage log

- **Development** — OpenAI Codex helped design and implement the API, worker, tests and simulator. Concurrent PostGIS tests checked assignment and capacity rules.
- **Deployment** — Codex helped configure Gemini, troubleshoot database connections and test the public API.
- **Runtime** — LangChain sends Gemini 3.1 Flash-Lite a standard question and verified reply options. The server checks order facts and uses its own wording on timeouts, quota errors or unsupported answers.
