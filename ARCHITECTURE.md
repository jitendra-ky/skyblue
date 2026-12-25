# Tomato Live architecture

The [API](tomato/api.py) handles HTTP requests and live streams. A [separate worker](tomato/worker.py) runs dispatch, timers, ETA calculations and delay classification. Both use the same PostgreSQL database.

```mermaid
flowchart LR
    C["Customer"] -->|Orders and questions| A["FastAPI"]
    A -->|SSE tracking| C
    R["Restaurant and rider"] -->|Status, GPS, offers| A
    P["Mock provider"] -->|Signed payment| A
    A <--> D[("PostgreSQL + PostGIS")]
    W["Worker"] <-->|Claim jobs and commit results| D
    A <-->|Support only| M["Gemini 3.1 Flash-Lite"]
```

## From READY to delivery

1. The restaurant marks a paid, accepted order ready. The API commits `READY` and a dispatch job together.
2. The worker finds the nearest eligible rider within 3 km. A rider goes offline after 60 seconds of silence. An offer reserves no capacity.
3. [Acceptance](tomato/adapters/postgres/dispatch.py) locks the rider before the affected orders and offers. It rechecks capacity, location and the deadline. At 30 seconds the offer expires and dispatch tries another rider.
4. A unique index allows one active assignment per order. A [database trigger](migrations/versions/0001_schema.py) maintains rider load and rejects excess assignments. Delivery releases the slot and clears live tracking.

## Data model

| Records | Purpose |
| --- | --- |
| `actors`, `restaurants`, `riders`, `rider_positions` | Roles, pickup location, capacity and one indexed position per rider. |
| `orders`, `order_items`, `payment_events` | Frozen prices, one checkout per customer and key, one applied payment per order. |
| `jobs`, `offers`, `assignments` | Durable work, invitations and custody history. |
| `tracking`, `delay_assessments`, `support_tool_calls` | ETA, delay evidence and an audit of support reads. |

[Full ER diagram](docs/low_level_design/database_design.md#relationships) · [Transaction details](docs/low_level_design/transactions.md)

## Trade-offs

- **PostgreSQL queue and PostGIS** keep jobs and location checks consistent with orders. Frequent GPS writes and worker polling share database capacity.
- **SSE** fits one-way tracking. Each API process batches checks every 500 ms. Slow readers can skip intermediate positions. Reconnecting returns the current snapshot.
- **Grounded support** uses `get_order_snapshot` and, for delays, `get_delay_assessment`. Limiting the model to verified wording reduces flexibility and prevents invented status updates.
