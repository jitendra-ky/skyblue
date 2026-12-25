# Implementation Milestones

Each milestone has its own feature branch, test record and merge into local `main`. See the [implementation record](#implementation-record) and [M12 validation report](validation.md) for results, earlier failed runs and outstanding external checks. See the [deployment runbook](deployment.md) for the public evaluator and M14a rollout.

### M1 — Project Foundation
- Set up directory structure, dependencies, configuration, Docker, linting and testing framework.
- **Success criteria:** Application starts, PostgreSQL connects, health check passes, and test runner works.

### M2 — Database Foundation
- Implement all 16 database models, migrations, relationships, constraints, indexes and triggers.
- **Success criteria:** Migrations succeed on an empty database, and database integrity tests pass.

### M3 — Shared Infrastructure
- Implement transaction management, dependency injection, job queue, worker execution, retries and recovery.
- **Success criteria:** Transactions commit and roll back correctly. Workers execute scheduled jobs and recover abandoned jobs.

### M4 — Identity Module
- Implement actor management, JWT authentication and authorization rules.
- **Success criteria:** All four roles work correctly. Invalid credentials and unauthorized actions are rejected.

### M5 — Orders Module
- Implement pricing, order placement, idempotency, lifecycle and cancellation rules.
- **Success criteria:** Valid orders succeed, illegal transitions fail, and 20 concurrent identical requests create exactly one order.

### M6 — Payments Module
- Implement webhook verification, payment processing, duplicate prevention and payment reviews.
- **Success criteria:** Valid payments succeed once. Forged, duplicate and mismatched payments cannot incorrectly mark an order paid.

### M7 — Riders Module
- Implement location ingestion, availability, capacity checks and geospatial searches.
- **Success criteria:** Nearest eligible riders are identified correctly, and riders become offline after 60 seconds of inactivity.

### M8 — Dispatch Module
- Implement asynchronous rider selection, offers, expiration, assignment and capacity management.
- **Success criteria:** Expired offers are rejected, reassignment works, and 100 repeated concurrency tests produce zero double assignments or capacity violations.

### M9 — Tracking Module
- Implement order snapshots, ETA calculations, location visibility and subscription management.
- **Success criteria:** ETA updates correctly, stale locations are handled, and delivery clears live tracking data.

### M10 — AI Support Module
- Implement AI tool integration, order queries, delay classification and fallback handling.
- **Success criteria:** Responses are grounded in actual order data, unauthorized access fails, and model failures have safe fallbacks.

### M11 — API Layer
- Implement FastAPI routes, validation, authentication integration, error handling, SSE and OpenAPI.
- **Success criteria:** All 10 required endpoints pass contract tests, SSE delivers live updates, and `/docs` is accessible.

### M12 — System Validation
- Implement simulator, end-to-end workflows, load testing and failure recovery tests.
- **Success criteria:** Complete the documented acceptance tests, including 300 orders and 100 riders in two minutes, with zero correctness violations.

### M13 — Deployment
- Configure hosting, environment variables, database migrations, monitoring and documentation.
- **Success criteria:** The deployed system passes an end-to-end order lifecycle test and all required evaluation hooks work.

### M14 — Bonus Features *(Optional)*
- M14a implements [support rate limiting](requirements/acceptance.md#m14a-support-rate-limiting) with a PostgreSQL budget shared across API instances.
- Surge-aware assignment and two-order route batching are outside the submission scope.
- **Success criteria:** Each implemented feature passes its acceptance tests without breaking existing functionality.

---

## Definition of Done

Every milestone must satisfy the following checklist before being marked complete.

- [x] Implementation follows the LLD with the [agreed decisions](README.md#implementation-decisions).
- [x] Relevant unit tests pass.
- [x] Relevant integration tests pass on real PostgreSQL and PostGIS.
- [x] Edge cases and failure scenarios are covered.
- [x] Previous milestone tests still pass.
- [x] Linting, formatting and type checks pass.
- [x] Documentation reflects implementation changes.
- [ ] All verification is complete. [Docker CI and M14a public verification](deployment.md#m14a-support-rate-limiting) passed. The separate P9 model latency check remains unverified after Bedrock throttling.

**Development strategy:** Complete business modules using direct handler-level tests before introducing the API layer. Use test doubles for unfinished dependencies and real PostgreSQL for database and concurrency verification.

## directory structure
- just a rough idea not exact needed

skyblue/
├── docs/
│   ├── requirements/
│   ├── high_level_design/
│   ├── low_level_design/
│   ├── implementation_guide.md
│   └── problem_statement.md
│
├── tomato/
│   ├── __init__.py
│   ├── api.py
│   ├── worker.py
│   ├── bootstrap.py
│   ├── config.py
│   │
│   ├── http/
│   │   ├── routes/
│   │   ├── schemas/
│   │   ├── middleware/
│   │   ├── auth.py
│   │   └── errors.py
│   │
│   ├── runner/
│   │   ├── runner.py
│   │   ├── registry.py
│   │   ├── queue.py
│   │   └── recovery.py
│   │
│   ├── identity/
│   ├── orders/
│   ├── payments/
│   ├── riders/
│   ├── dispatch/
│   ├── tracking/
│   ├── support/
│   │
│   ├── shared/
│   │   ├── exceptions.py
│   │   ├── unit_of_work.py
│   │   └── types.py
│   │
│   └── adapters/
│       ├── postgres/
│       │   ├── database.py
│       │   ├── models/
│       │   ├── repositories/
│       │   ├── readers/
│       │   ├── unit_of_work/
│       │   └── job_queue.py
│       ├── payment_provider.py
│       └── ai_model.py
│
├── migrations/
│   ├── versions/
│   └── env.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── contract/
│   ├── concurrency/
│   ├── recovery/
│   ├── architecture/
│   └── conftest.py
│
├── scripts/
│   ├── seed.py
│   └── simulator.py
│
├── .github/workflows/
├── .env.example
├── .gitignore
├── alembic.ini
├── compose.yaml
├── Dockerfile
├── pyproject.toml
├── uv.lock
└── README.md

orders/
├── __init__.py
├── contracts.py       # Public cross-module interfaces
├── handlers.py        # API use-case handlers
├── job_handlers.py    # Background job handlers
├── rules.py           # OrderRules, PricingRules
├── effects.py         # OrderEffects
├── ports.py           # Persistence interfaces
├── types.py           # Commands, results and data types
└── exceptions.py      # Module-specific exceptions

The structure above is illustrative. The implementation keeps HTTP adapters in `tomato/http`, SQL repositories in `tomato/adapters/postgres`, and the application composition root in `tomato/bootstrap.py`.

## Implementation record

Counts are milestone pytest runs on Windows x64 with Python 3.12.8, PostgreSQL 17.12 and PostGIS 3.7. Each row includes a successful Ruff check and format check unless noted. Tests use isolated local databases. Neon checks are listed separately. The repository reserves Docker checks for GitHub Actions.

| Stage | Verification and decisions |
| --- | --- |
| M1 | 2 passed in 1.64 s. ASGI startup, live database health and evaluation disabled by default. Docker workflow added, local Docker prohibited. Migrations and worker follow in M2 and M3. |
| M2 | 4 passed in 5.98 s. Verified 125 columns, 23 foreign keys, rollback, uniqueness, deadlines and capacity. Local upgrade → downgrade → upgrade and fresh Neon 18.7 / PostGIS 3.6 upgrade both succeeded. Use pooled app connections and direct migrations. Guarded DB time after locking decides writes. Slow SSE readers receive the latest snapshot, with terminal cleanup. |
| M3 | 7 passed in 4.48 s. Two concurrent claimers, stale worker, abandoned lease, successor merge, malformed work and final-guard rollback tested. The transaction owner commits or rolls back, and lost leases raise LostClaim. Each business job is bound in its owning milestone. |
| M4 | 9 passed in 4.77 s. Checked all roles, wrong issuer, audience, environment, role, expiry, signature, disabled account and resource ownership. Admin CLI is separate. Menu IDs are restaurant ID × 10 plus 1 or 2, in USD minor units. First valid ping establishes presence. |
| M5 | 14 passed in 6.00 s. C1 synchronized 20 checkouts produced one purchase and one unpaid timer. Replayed after restart and menu disablement. Tested pricing bounds, unpaid rejection, ownership, cancellation and cutoff equality. Transaction advisory lock serializes key misses before menu lookup. Cross-module cleanup and reads are exercised as their providers land. |
| M6 | 17 passed in 9.36 s. ±300 s accepted and ±301 s rejected. Covered byte changes, duplicate fields and signatures, concurrent duplicate and distinct payments, exceptional receipts, review uniqueness and restaurant expiry. Conflicting replays flag the original receipt for review. |
| M7 | 19 passed in 8.12 s. Tested first ping, stationary refresh, duplicates, range, ties, silence at exactly 60 seconds, resumed epochs and invalid samples. Capture times over five seconds ahead fail. Samples aged at least 60 seconds are ignored. Unsequenced stationary pings are new evidence. |
| M8 | 23 passed in 30.78 s. C3 and C4 each ran 100 synchronized races at capacity 1 and another 100 at capacity 2, with independent sessions and two handler instances. Zero duplicate grants, over-capacity commits or load drift. Full-slot withdrawal, expiry, wake-up, wait alarm, cancellation and delivery replay passed. The first run exposed independent clock reads in test setup, corrected to one timestamp. |
| M9 | 27 passed in 36.11 s. Worked route, stale thresholds, reassigned scope, slow-reader cleanup, replay of the terminal snapshot and disabled account checked. Unknown multi-stop order withholds ETA. Batch query separator fixed after the first stream failed. The remote pooled app health and migration version also passed. |
| M10 | 29 passed in 37.31 s. Order 101, malicious proposals, denial, audit, fallback and refresh during pickup checked. User selected LangChain / Bedrock. The adapter initialized, but real Nova Lite and Nova 2 Lite calls returned daily token throttling. P9 requires a serving model and remains unverified. No private wording or GPS goes to the model. |
| M11 | 32 passed in 51.89 s plus 2 architecture checks in 1.60 s. Live Uvicorn SSE delivered movement, pickup, cleared delivery and EOF. All ten routes, /docs, OpenAPI and both evaluation settings verified. Typed-domain pass added Ruff annotations and mypy to CI. Mypy passed across 100 files. |
| M12 | 49 passed in 51.12 s with no skips. Ruff, formatting (133 files), mypy (113 files), lockfile and upgrade → downgrade → upgrade through 0002 passed. All 300 orders ready in 118.575 s with 100 riders. Held 200 active and 100 waiting, then restored 200 active with 100 delivered and none waiting 2.236 s after release. Zero duplicate grants, overloads, load drift or failed jobs. Also verified 500 cooperative orders, 300 live streams and reconnects, 1,042 deliveries over 30 minutes, 200 and 500 rider explorations and the 200-order demo. Neon passed 20 concurrent checkouts and delivery in isolation. See [validation and limitations](validation.md) for P1–P9, retries, the Bedrock daily quota and pending Docker CI. |
| M13 | [Lightsail and Neon](deployment.md) deployed in Ohio with verified TLS, IP certificate auto-renewal, separate systemd services and monitoring. Resolved libpq home and CA lookup failures. Two public deliveries passed all ten routes, SSE closure and reconnect. Observed offers in 1.203 s and 1.172 s. Neon confirmed applied payments, closed assignments and released capacity. Renewal simulation passed. Local regression 53 passed in 81.11 s, Ruff, formatting (136 files), mypy (116 files) and lockfile checks passed. Bedrock throttled the live probe. Grounded support remained available. [Deployed burst](lightsail_burst.md) with 100 riders reached 300 ready orders in 118.672 s. Both capacity checkpoints passed with zero duplicate grants, overloads or failed jobs. Initial GPS wave p95 521.25 ms exceeded the 500 ms target. All 300 orders delivered after cleanup. Follow-up regression 53 passed in 55.76 s, Ruff, formatting (138 files), mypy (117 files) and lockfile passed. Docker CI pending. |
| M14a | [Support rate limiting](../README.md#feature-status) deployed and [verified on Lightsail and Neon](deployment.md#m14a-support-rate-limiting). All 58 tests passed locally in 54.24 s and in [Docker CI](https://github.com/jitendra-ky/skyblue/actions/runs/51780370905) in 17.21 s. Ruff, formatting (143 files), mypy (121 files) and lockfile checks passed. Tested 0002 → 0003 → 0002 → 0003 and fresh migration with restricted runtime grants. |

### M14a local validation

- **Support** — Two local Uvicorn processes shared a PostgreSQL 17.12 / PostGIS 3.7.0 budget using the evaluator grants. Five concurrent questions succeeded and one received `429 RATE_LIMITED` with a ten-second wait. The second process reported eight seconds remaining two seconds later. The order read and retry after refill succeeded. Model calls were disabled for this HTTP check. Contract tests separately counted calls to a model double and verified that denials skipped support work.
- **Burst** — Four API processes and two workers reached 300 ready orders with 100 riders in 119.605 s. The run held 200 assigned and 100 waiting, then reached 200 assigned, 100 delivered and zero waiting 3.378 s after the last release. GPS p95 was 241.26 ms overall. The first wave reached 534.97 ms against the 500 ms target.
- **Tracking** — 300 streams and 300 terminal reconnects passed, including GPS loss and recovery. Position, status and reconnect p95 were 529.77, 625.03 and 317.70 ms respectively. The initial GPS wave (1,030.66 ms) and cancellations (740.91 ms) exceeded the 500 ms target. Stream setup overlapped the end of the burst on the same host with separate databases.
- Neither workload requested support. Both recorded zero unexpected 429s, duplicate grants, overloads, load drift, stranded orders or failed jobs. These runs check other routes and do not establish the cause of latency changes.
