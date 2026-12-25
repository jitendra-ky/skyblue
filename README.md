# Tomato Live

Tomato Live runs a FastAPI service and separate asynchronous workers over PostgreSQL with PostGIS. The API takes orders, confirms mock payments, dispatches riders and serves tracking and support requests. All durable state lives in PostgreSQL.

[Design and UML](docs/README.md) · [HTTP contract](docs/low_level_design/contracts.md) · [Milestones](docs/implementation_guide.md#implementation-record) · [Validation report](docs/validation.md)

## Live evaluator

[Swagger UI](https://3.132.22.75/docs) · [OpenAPI](https://3.132.22.75/openapi.json) · [Health](https://3.132.22.75/health) · [Deployment and verification](docs/deployment.md) · [100-rider comparison](docs/lightsail_burst.md)

Use **synthetic data only**. This public Lightsail instance uses Neon PostGIS, open test actor creation and the published mock payment key. Start with the [evaluation walkthrough](#evaluation-walkthrough). The command below creates a real test order, completes its delivery and checks tracking through the public proxy.

```sh
uv run --locked python -m scripts.verify_deployment https://3.132.22.75
```

## Run locally

Use uv, Python 3.12 and a PostgreSQL database where PostGIS is available. The migration role needs permission to install the extension or it must already exist. Use a dedicated database for this project.

1. Run `uv sync --locked --python 3.12`.
2. Copy `.env.example` to `.env` if needed. Set `DATABASE_URL`, a JWT secret of at least 32 random bytes and an independent webhook secret. Run `uv run python -c "import secrets; print(secrets.token_hex(32))"` separately for each secret. Never commit credentials.
3. Run `uv run alembic upgrade head`. On Neon, the migration command uses the direct endpoint corresponding to the app's pooled URL. Preserve the TLS query parameters.
4. In separate terminals start the API with `uv run python -m scripts.serve` and a worker with `uv run python -m tomato.worker`. On Linux, `uv run uvicorn tomato.api:app` also works. The Windows entry points use Winloop for Psycopg.
5. Check [database health](http://127.0.0.1:8000/health) and [interactive OpenAPI](http://127.0.0.1:8000/docs). Restart both processes after changing configuration.

For an isolated Compose stack, populate the secrets in `.env` and run `docker compose up --build`. Compose supplies its own local database URL, runs migrations and exposes the API on loopback. Stop with `docker compose down`. The [CI workflow](.github/workflows/test.yml) builds and exercises this setup. Do not enable evaluation outside isolated testing.

### Evaluation walkthrough

Set `EVAL_ENABLED=true` to register the tenth route. Set `WEBHOOK_SECRET` to the [published test value](docs/problem_statement.md#3-payment-webhook) only for the evaluator. Use fresh secrets in any other environment.

- Call `POST /api/eval/actors` with `{"customers":1,"riders":1,"restaurants":1,"rider_capacity":2,"near":{"lat":12,"lng":77}}`. The response contains separate actors and JWTs. Use `Authorization: Bearer <token>` for each actor's operations. The admin CLI `uv run python -m scripts.seed` creates an operations account and prints its token to the caller.
- IDs are decimal strings in JSON responses. For restaurant ID R, lunch is item 10×R+1 at 1,250 USD minor units and tea is 10×R+2 at 250. The server calculates the total. Send an `Idempotency-Key` when creating an order. A changed basket needs a new key.
- Submit the signed payment event using the exact body bytes. The [simulator](scripts/simulator.py) shows how to sign and send it. The restaurant marks paid orders `ACCEPTED` and then `READY`.
- The restaurant pickup comes from `near`. Riders must send a first location and keep reporting. Observations over five seconds in the future are invalid. Samples aged 60 seconds or more and known duplicates do not renew presence.
- Poll the rider's offers, accept one before expiry, then report `PICKED_UP` and `DELIVERED`. Customers can stream `GET /api/orders/{id}/track` with a bearer header and an unbuffered HTTP client. Reconnect to obtain the current view. Closure clears live fields and ends the stream.

### Support

Set `AWS_BEARER_TOKEN_BEDROCK`, `AWS_REGION` and `SUPPORT_MODEL` for a tool-capable Bedrock Converse model through LangChain. Disable model calls with `ENABLE_MODEL=false`. Without an available model the server still reads authorized order facts, checks delay evidence when relevant and uses verified wording. The default is Amazon Nova Lite in us-east-1. Set `KITCHEN_MINUTES` only if an actual preparation target is available.

### Support rate limit

`POST /api/support/ask` allows a burst of **five requests per customer** and restores one request every **ten seconds**. A sixth immediate request returns HTTP `429` with error code `RATE_LIMITED`. Wait the number of seconds in the `Retry-After` header before retrying. A rejected request leaves the next refill time unchanged.

The budget is shared across the customer's orders, tokens and API processes in one environment. PostgreSQL keeps it across restarts. A valid customer request spends one token before order lookup, even if the order is inaccessible or the model is unavailable. The other routes have no such limit.

Apply Alembic revision `0003` and the [runtime grants](deploy/lightsail/grants.sql) before upgrading a restricted deployment. Set `SUPPORT_RATE_LIMIT_BURST` and `SUPPORT_RATE_LIMIT_REFILL_SECONDS` consistently on each API instance. Set `SUPPORT_RATE_LIMIT_ENABLED=false` to bypass the limit. Restart the API after changes. See the [deployment check](docs/deployment.md#verify-the-public-service) for the optional burst and refill probe.

## Verify the implementation

Export `TEST_DATABASE_URL` in the test process environment. Use an isolated database with a name ending in `_test`. Pytest automatically upgrades it and **truncates its application data** between tests.

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -q
```

The benchmark launcher needs a **fresh, empty local** database ending in `_test` for each run. Use a different database from pytest. Export `DATABASE_URL` in the shell, for example `$env:DATABASE_URL="postgresql+psycopg://tomato:local@127.0.0.1:5432/tomato_burst_test"` in PowerShell. Run the following from the repository root.

```sh
uv run python -m scripts.benchmark burst --output .local/burst.json
```

The launcher migrates the database and starts local Uvicorn processes on consecutive ports starting at 8310, workers and an HTTP simulator. It uses disposable credentials, disables external model calls, closes the child processes and keeps the database for inspection. SQL is used to verify state and collect measurements. The simulator performs business operations over HTTP.

| Scenario | Exercise |
| --- | --- |
| `smoke` | Short end-to-end run |
| `demo` | 100 moving riders and 200 orders |
| `cooperative` | Five rounds of 100 nearest-rider assignments |
| `contention` | Synchronize 100 readiness transitions with 100 rider pings |
| `expiry --riders 2` | Unanswered offer, replacement and late rejection |
| `burst` | 300 orders in 120 seconds, saturation and release of 100 slots |
| `sustain` | 30 minutes at 50,000 orders per day, with continual release |
| `streams` | 300 simultaneous streams, GPS silence, closure and reconnection |

Use `--apis`, `--workers`, `--port`, `--riders` and `--duration` where applicable. Allow 5 database connections per benchmark API, 8 per worker and spare connections for the observer and migrations. For an existing isolated service, export its database URL and webhook secret and run `uv run python -m scripts.simulator demo --base http://127.0.0.1:8000` against a fresh dataset with evaluation enabled.

## How dispatch stays consistent

A transaction locks the rider before affected orders and offers. A guarded write checks time after locking. Equality at expiry closes the invitation. A late rider cannot acquire the slot. The worker schedules another search, and an unanswered rider enters cooldown. Partial unique indexes prevent multiple active offers or assignments per order. Database triggers maintain the rider's load from assignments and reject over-capacity grants.

Location writes replace one indexed PostGIS point per rider. The rider lock serializes updates with assignment decisions. Workers recheck the latest position, online epoch and available capacity. Superseded timers cannot revive an old invitation. Each API process batches revision checks across its local subscribers. Slow readers receive the latest snapshot, including terminal cleanup.
