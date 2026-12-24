# Implementation Milestones

Each milestone should have a **clear scope and independently verifiable completion criteria**.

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
- Implement batching, surge-aware assignment and rate limiting.
- **Success criteria:** Each implemented feature passes its acceptance tests without breaking existing functionality.

---

## Definition of Done

Every milestone must satisfy the following checklist before being marked complete.

- [ ] Implementation matches the agreed LLD.
- [ ] Relevant unit tests pass.
- [ ] Relevant integration tests pass.
- [ ] Edge cases and failure scenarios are covered.
- [ ] Previous milestone tests still pass.
- [ ] Linting and formatting checks pass.
- [ ] Documentation reflects implementation changes.
- [ ] Completion criteria are verified with recorded test results.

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

this is the directory structure that we should follow not strict, just an idea
## Implementation record

Counts are cumulative pytest results on Windows x64 with Python 3.12.8, PostgreSQL 17.12 and PostGIS 3.7. Each row includes a successful Ruff check and format check unless noted. The isolated databases are local. Docker runs in GitHub Actions only.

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
