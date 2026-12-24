# Architecture

[Guide](../README.md) · [Architecture diagram file](architecture.svg) · [Order walkthrough](../requirements/acceptance.md#order-101) · [Low-level design](../low_level_design/README.md)

**One Python application, two processes.** FastAPI serves requests and live connections. A worker handles queued jobs. They share code and one PostgreSQL database with PostGIS. Each process can scale independently.

The [seven business modules](../low_level_design/README.md#seven-business-modules) are Identity, Orders, Payments, Riders, Dispatch, Tracking and Support. Menu validation and pricing run inside Orders.

```mermaid
flowchart TB
    subgraph API["API process · FastAPI"]
        A["HTTP routes and SSE"]
        O["Orders · menu validation and pricing"]
        A <-->|Checkout| O
    end
    C["Customer"] -->|HTTPS| A
    U["Restaurant, rider and admin"] -->|HTTPS| A
    P["Mock payment provider"] -->|Signed webhook| A
    A -->|Order stream| C
    A <-->|Tool requests and approved facts| M["Support model"]
    A <-->|Read views, commit changes and jobs| D[("PostgreSQL + PostGIS · data and jobs")]
    O <-->|Read menu and save priced orders| D
    W["Worker · dispatch, timers, ETA and delay assessment"] <-->|Claim jobs and commit results| D
```

## How an order moves

1. **Checkout.** FastAPI authenticates the caller. For a new purchase, [Orders](../low_level_design/modules/orders.md#place-an-order) validates items against one menu snapshot and computes the total on the server. It commits the purchase, item prices and payment timer together before responding.
2. **Queue.** When the kitchen marks food ready, the API saves `READY` and the search job together. The HTTP request ends there. A worker finds a rider and saves an offer.
3. **Assignment.** Riders poll and accept through HTTP. The [acceptance transaction](../low_level_design/transactions.md#accepting-an-offer) protects the order and the rider's last slot.
4. **Live updates.** The worker computes ETA. Each API instance batches revision checks for its own subscribers and sends [SSE snapshots](../low_level_design/contracts.md#tracking-stream). Reconnecting clients can land on another instance.
5. **Support.** The model requests [read-only tools](../low_level_design/contracts.md#support). The API verifies the answer. Only support waits for the model.

## Technology choices

Python and FastAPI are agreed. Supporting tools and hosting below are the proposed starting point.

| Component | Choice and trade-off |
| --- | --- |
| API | FastAPI, Uvicorn and Pydantic v2 provide validation and OpenAPI. Keep blocking calls off the event loop. |
| Storage | SQLAlchemy 2, Psycopg 3 and Alembic. Use explicit SQL where locking, claims or spatial queries need close review. |
| Location | PostGIS and GeoAlchemy2 keep searches and acceptance checks in one store. Reconsider Redis GEO if index maintenance becomes a measured bottleneck. |
| Jobs | A PostgreSQL queue makes enqueue atomic with the order. We own [leases and recovery](../low_level_design/transactions.md#worker-recovery). An in-process task could vanish on restart. A separate broker would need a reliable handoff such as a transactional outbox. |
| Tracking | SSE suits a one-way feed. Revisit WebSockets if frequent two-way messages need one connection. |
| Authentication | PyJWT for people, standard Python HMAC for the provider. Isolate evaluation credentials and keep secrets outside the image. |
| Support | Amazon Bedrock Converse via LangChain and a replaceable adapter. The default model is Amazon Nova Lite. Python rules classify delay evidence. |

**Connection budget.** Start with one Uvicorn process per API instance. At 300 subscribed orders, individual 500 ms polls would require 600 queries per second. One batch per tick needs two revision queries per second plus reads for changed views. Share results for the same order locally. Measure pool wait and event-loop lag before adding processes. Notifications can wake readers if polling becomes expensive.

**Verification.** Use GitHub Actions and pytest with AnyIO and HTTPX for API checks. Exercise races on real PostGIS with independent connections and workers. Test stream buffering through Uvicorn and the public deployment. See the [acceptance runs](../requirements/acceptance.md#acceptance-runs).

<details>
<summary>Deployment and operating costs</summary>

The [M13 evaluator](../deployment.md) runs on one Ubuntu 24.04 Lightsail instance in Ohio. Nginx terminates HTTPS at the static IPv4 address, redirects HTTP and forwards unbuffered streams to loopback. Separate systemd services run the API and worker from the same locked Python release. A host failure affects both. Docker Compose remains available for local development and CI.

| Role | Command |
| --- | --- |
| Operator on a trusted machine, once per release | `uv run --locked alembic upgrade head` |
| API | `python -m uvicorn tomato.api:app --host 127.0.0.1 --port 8000` |
| Worker | `python -m tomato.worker` |
| Every minute | `python -m scripts.monitor` |

Neon hosts PostgreSQL and PostGIS in the same region. Runtime connections use the public pooled endpoint over verified TLS with bounded pools of 10 for the API and 12 for the worker. Alembic uses a separate owner connection to the direct endpoint. The host stores only the runtime database credential. The API alone receives token signing, mock payment and Bedrock credentials.

The [Lightsail plan](https://aws.amazon.com/lightsail/pricing/) costs $12 per month before taxes, overages, Neon and model usage. Polling keeps Neon active. On-host monitoring checks TLS, API health, worker status, delayed work and failed jobs. External alert delivery, failover and backup restoration remain unverified. See the [recovery plan](../requirements/acceptance.md#recovery).

</details>
