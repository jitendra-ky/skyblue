# M1–M12 verification

[Implementation record](implementation_guide.md#implementation-record) · [Acceptance criteria](requirements/acceptance.md) · [Run locally](../README.md) · [Run data](validation/)

## Environment and measurement

These are development measurements on Windows x64, AMD Ryzen 5 3500U, eight logical processors and approximately 6 GiB usable RAM. Python 3.12.8 ran Uvicorn, separate worker processes and the aiohttp driver with Winloop. PostgreSQL 17.12 and PostGIS 3.7 ran on the same machine. Each benchmark used a fresh migrated database, independent API processes on consecutive loopback ports, separate database sessions and real HTTP and SSE. The driver issues business commands through HTTP. A separate PostgreSQL observer verifies committed effects and location visibility. No model traffic is generated during load tests.

The supplied Neon project separately ran PostgreSQL 18.7 and PostGIS 3.6. Both migrations applied over a direct connection. The pooled application passed the spatial preflight, autocommit inbox lookup and migration-head checks. In a disposable schema, 20 simultaneous checkout attempts with reordered lines produced one logical purchase in 13.519 s. Payment, readiness, location, selection, assignment, pickup, delivery and cleared tracking finished with zero load in 46.496 s including checkout. The schema was removed after verification. Single remote database round trips of about 285–297 ms already exceeded the 250 ms read budget, so throughput and latency tests used local PostGIS. The load numbers do not estimate hosted Neon performance.

The JSON files retain nearest-rank p50, p95, p99, maximum, sample counts and threshold misses. Latencies use milliseconds unless marked otherwise. Per-request counts include expected refusals. Resource summaries sample database state roughly once a second. They include due queue depth, age of oldest overdue work, lock waiters, load drift and aggregate API and worker memory and CPU. Retained future timers are excluded from overdue work. Load checks also replay the committed assignment intervals and check the final histories. Monitoring samples may miss a short peak, so checkpoints query the database directly.

- P1 and P2 include both client timings and `service.*` measurements from ASGI entry through the confirmed response headers. P3 checks the stored position revision with an independent PostGIS radius search after acknowledgement. Later runs include the interval from API receipt to the successful search on the same clock. The client timings include socket scheduling and queueing. The first 100 simultaneous pings are broken out separately.
- P4 and P6 in the later runs count from the PostgreSQL guarded `ready_at` timestamp to a successful rider poll and acceptance response. The timestamp precedes the commit, making this slightly conservative. The earlier sustained test used the start of the readiness request. The `supply.*` series separately measures database write times. Orders with recorded shortage have distinct waiting series.
- P7 uses the position observation or status event timestamp and the customer receive time. P8 starts just before opening the stream. The reconnect measurement includes authorization. P9 requires a live model. Template fallback and offline transport testing do not establish P9.

## Correctness and recovery

The full regression run passed 49 tests in 51.12 s with no skips. Ruff passed, all 133 checked files were formatted, mypy passed on 113 source files and `uv lock --check --offline` resolved 84 packages. A fresh PostGIS database upgraded through `0002`, downgraded to base and upgraded to head again. The migration adds a queue, work-key and state index so reconciliation can find historical jobs efficiently. An AST audit found parameter and return annotations on all 436 Python functions, excluding implicit instance and class parameters. SQL result rows and heterogeneous event payloads still use the shared `Row` mapping. A scan of the project files and 28 local logs found no configured secrets.

The [200-order demo](validation/demo.json) ran with 100 moving riders, four API processes and two workers. All orders were paid, assigned and delivered with zero threshold misses, failures, duplicate grants or overloads. The due queue drained in 225 ms.

| Case | Verification |
| --- | --- |
| A | All ten HTTP routes, JWT and ownership failures, evaluation off and on, raw webhook authentication, OpenAPI and a complete delivery. Live Uvicorn exercised SSE. |
| C1 | 20 synchronized requests using the same customer and key, replay after restarting the application and changing the menu, independent use by another customer, changed-body conflict and payment against the frozen quote. Neon also verified 20 concurrent submissions. |
| C2 | Wrong role, owner and custody, unpaid acceptance, cancellation racing restaurant acceptance, assignment and pickup. |
| C3 and C4 | 100 races each at capacity one and another 100 each at capacity two with independent sessions. Duplicate dispatch, expiry, replacement, competing final slots, repeated acceptance and repeated release. |
| C5 | Changed raw bytes, duplicate signatures and fields, signed timestamp tolerance in both directions, exceptional amounts, conflicting events, duplicate and distinct payments, review uniqueness. |
| C6 | Same-revision order, stream and tool facts, missing evidence, stale ETA, changed status, disabled account and malicious model proposals. Slow subscribers and terminal reconnects tested. |
| C7 | Failed scheduling rolls back readiness. Recovery recreates missing searches and expirations, reclaims abandoned leases, ignores stale workers and repeated acknowledgements, and rolls back on a lost final guard. Faults are injected at transaction boundaries. |
| C8 | Payment one second before cutoff, duplicate payment, superseded unpaid timer and competing restaurant acceptance and expiry. Only the active deadline can cancel. |

## Dispatch and saturation

See the [deployed Lightsail and Neon comparison](lightsail_burst.md) for the subsequent test using the same 100 riders, capacity and injection schedule.

The [final burst](validation/acceptance-spatial.json) used four API processes, two workers and 100 riders at capacity two. All stayed online. The driver targeted 119 seconds to leave room for the last payment and status change inside the two-minute limit. First placement to last placement took 118.532 s. First placement to last readiness took **118.575 s**. The client measured 118.672 s for the full injection phase.

| Checkpoint | Active | Delivered | Waiting | Stranded | Observed after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Last readiness | 200 | 0 | 100 | 0 | 0.019 s |
| Last release | 200 | 100 | 0 | 0 | 2.236 s |

The oldest waiting order was 39.28 s old. At the first checkpoint 99 waiting orders had recorded a shortage and one still had a scheduled search. All 100 subsequently recorded shortage. The p95 wait through assignment for these orders was 38.91 s including the hold. The interval from the start of releasing slots to full reallocation was 4.010 s. SQL confirmed 300 grants, five invitations withdrawn for full capacity, 100 riders at load two and no unassigned ready order. All five late competing attempts returned 409. There were zero duplicate assignments, overloads, failed jobs or sampled load mismatches. The maximum overdue backlog was 447 with a peak age of 2.69 s. It drained in 0.26 s after the workload.

| Measurement | p95 | Budget |
| --- | ---: | ---: |
| P1, 12,271 offer reads and 300 order reads, slower endpoint | 39 ms | 250 ms |
| P2, slower write endpoint including all 305 acceptance attempts | 165 ms | 500 ms |
| P3, all 2,534 pings through search visibility | 76 ms | 500 ms |
| P3, first 100 simultaneous pings alone | 494 ms | 500 ms |
| P4, 200 orders with available supply | 998 ms | 2,000 ms |
| P6, same 200 orders | 1,018 ms | 5,000 ms |

These are client timings. No timed request in these groups missed its threshold. The corresponding service-side p95 figures for offer polling, acceptance and location visibility were 38, 145 and 72 ms. The [preceding run](validation/acceptance-burst.json) had zero threshold misses before the exact radius correction. Earlier [burst](validation/burst.json), [repeat](validation/burst-repeat.json) and [preflight](validation/burst-final.json) measurements also passed both capacity checkpoints. They show earlier latency misses including startup pings and concurrent releases.

Reproduce from a fresh database using `uv run python -m scripts.benchmark burst --apis 4 --workers 2 --duration 119 --output .local/burst.json`. The cooperative test used four API processes and two workers. Contention used four API processes and one worker. The 300-stream run used three API processes and two workers.

Five [cooperative rounds](validation/cooperative-final.json) assigned and delivered 500 orders with distinct nearest riders. All 500 went to the expected rider. The p95 to the first successful poll was 1,619 ms and to confirmed acceptance 1,740 ms. No P4 or P6 misses occurred. The [unanswered invitation](validation/expiry.json) became a visible offer to another eligible rider 329 ms after the first expired. A late acceptance returned 409 and the replacement completed delivery. This is one P5 observation.

The [contention test](validation/contention-final.json) submitted 100 readiness changes and 100 location reports in one wave with four API processes and one worker. All 100 orders were assigned to their nearest rider and delivered. P95 from API receipt was 396 ms for readiness and 306 ms for the synchronized GPS wave through visibility. Client p95 was 534 ms for readiness, including 17 calls above 500 ms. Client p95 for simultaneous movement was 442 ms. Four offer polls exceeded two seconds. P4 p95 was 1,974 ms and P6 was 2,000 ms. The independent fault tests cover full and silent riders, stale timers and worker recovery.

## Endurance and streams

The [30-minute run](validation/sustain.json) delivered 1,042 of 1,042 paid orders with 100 riders, 36,004 successful pings and 180,004 successful offer polls. Three API processes and one worker ran for 1,801 s including shutdown of the rider tasks. No duplicate assignments, overload, drift, failed jobs or HTTP failures occurred. The due queue drained in 11 ms. Peak backlog was 96 with 2.47 s maximum observed lag. Peak combined process RSS was 378 MiB, ending at 124 MiB. Mean RSS in the last three five-minute windows was 150, 175 and 124 MiB. The run included competing local checks during the first few minutes and preceded the final inbox and scheduling optimizations. It establishes neither monthly availability nor a production capacity limit.

Read p95 was 12 ms for polls and 29 ms for orders. Write p95 ranged from 39 to 59 ms. Simultaneous first pings missed P3 at 997 ms p95. A rotating sample of moving pings reached spatial visibility in 62 ms p95. The later runs probe every ping. The exploratory one-minute runs delivered all 35 orders at both [200 riders](validation/scale-200.json) and [500 riders](validation/scale-500.json). At 500 riders, four API processes and one worker served 30,010 polls with 34 ms p95. Only the initial wave missed its latency budget in these successful explorations.

The [300-stream run](validation/streams.json) kept 300 distinct customer orders connected. Two hundred orders went through pickup and delivery, and the restaurant cancelled 100 before readiness. One silent rider moved from fresh to last known, then unavailable, then fresh again. All streams cleared live fields, closed and returned a single current terminal view on reconnect. There were 7,333 frames and 600 clean stream endings. P7 p95 was 637 ms for 3,857 observed position changes and 586 ms for 700 status changes. P8 p95 was 467 ms on connection and 62 ms on reconnect. No P7 or P8 misses occurred.

The [four-API repeat](validation/streams-final.json) delivered 5,641 frames, 3,363 measured movements, 700 status changes and 600 clean endings. P7 p95 was 517 ms for movement and 515 ms for status. P8 p95 was 49 ms on connection and 34 ms on reconnect. All 300 orders reached the expected terminal state with no threshold misses. The due queue drained in 450 ms.

The first stream workload produced first estimates for all 200 assigned orders. Mean absolute delivery deviation from first ETA was 770 seconds. The simulator accelerates pickup and delivery without waiting for geographic travel. The error measures this synthetic schedule. In the immediate-delivery endurance run only 52 orders had time to obtain a first ETA. The [worked route](requirements/acceptance.md#eta-and-support), elapsed time, GPS thresholds and withholding rules are also covered by deterministic tests.

## Failures and limits

- The PostGIS radius predicate alone excluded two of four points projected exactly 3,000 m away, even though the spheroid distance was 3,000 m. The indexed filter now has a 1 mm search margin and an explicit distance check enforces the inclusive 3,000 m limit. Tests project all four bearings at 2,999.999 m, 3,000 m and 3,000.0005 m.
- A single-process smoke test delivered 15 orders but exceeded latency targets. A second configuration returned an HTTP 503 waiting for a pooled connection. Winloop, multiple API processes and fewer round trips resolved the smoke failure. Unrestricted simultaneous checkout, payment and acceptance also caused a pool timeout in the first cooperative attempt. Cooperative setup and teardown now use groups of five. All 100 readiness requests still start together.
- Earlier cooperative P4 results were 3.11 and 2.16 s p95. Bounded per-queue concurrency, smaller database pools, SQL template reuse and combined reads improved dispatch. The [first passing retest](validation/cooperative.json) still exceeded read and write latency targets under synchronized load. The [first contention run](validation/contention.json), [repeat](validation/contention-repeat.json) and [instrumented run](validation/contention-timed.json) retain earlier timing misses. Avoiding history and deadline queries on legal forward transitions reduced write latency. The active deadline and replay checks remain in place.
- At 500 riders the initial attempt timed out reading offers. Two retries returned a pooled-connection 503. The final path groups account and empty-inbox lookups arriving within 20 ms. Each request still verifies its JWT, enabled account and ownership. No completed query is cached. The subsequent 500-rider exploration passed. These shorter runs do not establish 30-minute endurance with more than 100 riders.
- Bedrock returned daily token throttling on real Nova Lite, Nova 2 Lite and Nova Micro attempts. An offline Bedrock transport exercised LangChain serialization and tool selection. Live model latency and answer quality remain unverified. Tool failures use verified server wording or an unavailable response.
- The repository prohibits local Docker installation. Compose startup and the Linux workflow are configured in [GitHub Actions](../.github/workflows/test.yml). M12 did not run remote CI or deploy the application. See the subsequent [M13 deployment results](deployment.md#verification-record) for the live Lightsail and Neon checks.

## Run a benchmark

The benchmark launcher needs a **fresh, empty local** database ending in `_test` for each run. Use a different database from pytest. Export `DATABASE_URL` in the shell, for example `$env:DATABASE_URL="postgresql+psycopg://tomato:local@127.0.0.1:5432/tomato_burst_test"` in PowerShell. Run the following from the repository root.

```sh
uv run python -m scripts.benchmark demo --output .local/demo.json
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
