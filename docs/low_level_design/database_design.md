# Database design

**PostgreSQL + PostGIS · 17 tables · 129 columns · 24 foreign keys**

[Low-level design](README.md) · [Full ER diagram](#relationships) · [Table guide](#table-guide) · [Column reference](#columns-and-keys) · [Indexes](#indexes) · [Test scenarios](../requirements/acceptance.md#database-scenarios)

Start with [orders](#orders). Its items preserve the checkout price. Payment receipts record how the system handled each provider event. An offer becomes an assignment only when accepted. Tracking and support use that order's current revision and evidence.

## Relationships

The complete model is shown below. If your viewer does not display Mermaid, the [column reference](#columns-and-keys) includes every field and foreign key in plain Markdown.

Read from parent to child. A circle allows zero, a bar means one and a fork means many. Solid lines identify a parent key contributing to a child's primary key. The diagram includes history. [Conditional uniqueness](#conditional-uniqueness) limits active rows.

```mermaid
erDiagram
    direction LR
    actors ||--o| restaurants : operates
    actors ||--o| riders : identifies
    actors ||..o{ orders : places
    restaurants ||..o{ menu_items : lists
    restaurants ||..o{ orders : prepares
    orders ||--o{ order_items : contains
    menu_items ||--o{ order_items : supplies
    riders ||--o| rider_positions : reports
    orders |o..o{ payment_events : matches
    payment_events ||--o| payment_reviews : prompts
    actors |o..o{ payment_reviews : resolves
    orders ||..o{ offers : generates
    riders ||..o{ offers : receives
    offers ||--o| assignments : authorizes
    orders ||--o| tracking : has
    assignments |o..o| tracking : anchors
    orders ||..o{ order_events : records
    actors |o..o{ order_events : initiates
    orders ||--o{ delay_assessments : has
    actors ||..o{ support_tool_calls : requests
    actors ||--o{ rate_limit_buckets : uses
    orders ||..o{ support_tool_calls : scopes
    orders |o..o{ jobs : scopes
    riders |o..o{ jobs : scopes

    actors {
        bigint id PK "identity"
        text role
        boolean enabled "default true"
    }

    restaurants {
        bigint id PK,FK
        text role FK "= RESTAURANT"
        text name
        geography pickup "Point, 4326"
    }

    menu_items {
        bigint id PK "identity"
        bigint restaurant_id FK
        text name
        bigint price_minor
        boolean available "default true"
    }

    order_items {
        bigint order_id PK,FK
        bigint restaurant_id FK
        bigint menu_item_id PK,FK
        text item_name
        bigint unit_price_minor
        integer quantity
    }

    orders {
        bigint id PK "identity"
        bigint customer_id FK
        text customer_role FK "= CUSTOMER"
        bigint restaurant_id FK
        text idempotency_key
        text request_fingerprint
        bigint total_minor
        text currency
        geography pickup "Point, 4326"
        geography dropoff "Point, 4326"
        text status "default PLACED"
        timestamptz placed_at "default database clock"
        timestamptz accepted_at "optional"
        timestamptz ready_at "optional"
        timestamptz picked_up_at "optional"
        timestamptz delivered_at "optional"
        timestamptz cancelled_at "optional"
        text cancellation_reason "optional"
        integer search_round "default 1"
        timestamptz next_search_at "optional"
        bigint revision "default 1"
    }

    payment_reviews {
        bigint payment_event_id PK,FK
        text reason
        timestamptz opened_at
        timestamptz resolved_at "optional"
        bigint resolved_by FK "optional"
    }

    payment_events {
        bigint id PK "identity"
        text environment
        text provider
        text event_id
        text reported_order_id
        bigint order_id FK "optional"
        bigint amount_minor
        timestamptz signed_at
        timestamptz decided_at
        text outcome
    }

    order_events {
        bigint id PK "identity"
        bigint order_id FK
        bigint revision
        text event_type
        bigint actor_id FK "optional"
        timestamptz happened_at
        jsonb facts "default empty object"
    }

    support_tool_calls {
        uuid request_id PK
        integer call_no PK
        bigint actor_id FK
        bigint order_id FK
        bigint revision "optional"
        text tool
        text outcome
        timestamptz observed_at
    }

    rate_limit_buckets {
        text environment PK
        bigint actor_id PK,FK
        text operation PK
        timestamptz full_at
    }

    delay_assessments {
        bigint order_id PK,FK
        bigint revision PK
        timestamptz observed_at
        text stage
        integer eta_shift_seconds "optional"
        jsonb contributors "default empty array"
    }

    riders {
        bigint id PK,FK
        text role FK "= RIDER"
        integer capacity
        integer active_load "default 0"
    }

    offers {
        bigint id PK "identity"
        bigint order_id FK
        bigint rider_id FK
        bigint online_epoch
        integer search_round
        timestamptz issued_at
        timestamptz expires_at
        text state "default OPEN"
        timestamptz closed_at "optional"
        text close_reason "optional"
    }

    assignments {
        bigint offer_id PK,FK
        bigint order_id FK
        bigint rider_id FK
        text offer_state FK "= ACCEPTED"
        timestamptz assigned_at
        timestamptz ended_at "optional"
        text end_reason "optional"
    }

    tracking {
        bigint order_id PK,FK
        bigint assignment_offer_id FK "optional"
        timestamptz first_eta "optional"
        timestamptz current_eta "optional"
        timestamptz estimated_at "optional"
        timestamptz expected_pickup_at "optional"
        bigint position_revision "optional"
        text unavailable_reason "optional"
    }

    jobs {
        bigint id PK "identity"
        text queue
        text kind
        bigint order_id FK "optional"
        bigint rider_id FK "optional"
        text work_key
        jsonb inputs "default empty object"
        timestamptz due_at
        text state "default PENDING"
        integer attempts "default 0"
        uuid claim_token "optional"
        timestamptz lease_until "optional"
        text last_error_code "optional"
    }

    rider_positions {
        bigint rider_id PK,FK
        geography position "Point, 4326"
        timestamptz received_at
        timestamptz usable_at
        text source_session "optional"
        bigint source_sequence "optional"
        bigint online_epoch
        bigint revision
    }
```

## Table guide

| Owner | Tables |
| --- | --- |
| Identity | [actors](#actors) |
| Riders | [riders](#riders) · [rider_positions](#rider_positions) |
| Orders | [restaurants](#restaurants) · [menu_items](#menu_items) · [orders](#orders) · [order_items](#order_items) · [order_events](#order_events) |
| Payments | [payment_events](#payment_events) · [payment_reviews](#payment_reviews) |
| Dispatch | [offers](#offers) · [assignments](#assignments) |
| Tracking | [tracking](#tracking) |
| Support | [delay_assessments](#delay_assessments) · [support_tool_calls](#support_tool_calls) |
| API | [rate_limit_buckets](#rate_limit_buckets) |
| Shared worker infrastructure | [jobs](#jobs) |

[Order milestones](#order-milestones) · [Offer timing](#offer-timing) · [Job state](#job-state) · [Location search](#location-and-search) · [Assignment safety](#assignment-safety) · [Transaction boundaries](transactions.md#transaction-boundaries)

## Columns and keys

Examples follow [order 101](../requirements/acceptance.md#order-101) at **12:15 UTC on 21 December 2026**. Maya is actor 1, Olive Kitchen is 2, Sam is 3 and Jo is 4. Jo accepted offer 32. The example currency, IDs and revisions illustrate the design.

- `PK` marks a primary key. Multiple PK fields form one key. `FK` marks a foreign key. Each mapping below a table reads **child columns → parent table and columns**. The target tuple must be unique and match a single row when present. No relationship cascades deletion.
- Nullable fields may be absent. All other values are required in the stored row. Identity values are generated unless explicitly supplied. Fixed values are generated constants. Defaults apply when a field is omitted.
- `bigint` keeps money exact in minor units and accommodates large IDs and revisions. `integer` holds counts or durations in seconds. `timestamptz` represents an instant. `uuid` identifies requests and claims. Geographic points use longitude first. Workers and handlers validate the contents of JSON objects and arrays.

### actors

One role per account simplifies authorization. The unique ID and role pair also prevents a historical buyer from being changed into a rider. Multiple roles would require memberships.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK | `bigint` | Identity | `1` | Account ID, shared with any profile |
| `role` | `text` | Required | `CUSTOMER` | One of CUSTOMER, RESTAURANT, RIDER or ADMIN |
| `enabled` | `boolean` | Default `true` | `true` | Disable access while preserving history |

[Table guide](#table-guide)

### restaurants

Identity owns the account. Orders uses the same ID for the restaurant location and reads its pickup with the menu. Separate staff or branch memberships would need a different model.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK/FK | `bigint` | Required | `2` | Restaurant account and location ID |
| `role` FK | `text` | Fixed `RESTAURANT` | `RESTAURANT` | Restricts the profile to a restaurant |
| `name` | `text` | Required | `Olive Kitchen` | Display name |
| `pickup` | `geography(Point,4326)` | Required | `POINT(77 12)` | Current kitchen location |

- `(id, role)` → [`actors`](#actors) `(id, role)`

[Table guide](#table-guide)

### menu_items

Disabling a listing preserves its identity. [Orders pricing](modules/orders.md#pricing-and-snapshots) uses the current menu for new purchases. Saved lines preserve the purchased items and prices, without storing the entire historical menu.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK | `bigint` | Identity | `11` | Stable listing ID |
| `restaurant_id` FK | `bigint` | Required | `2` | Kitchen selling this item |
| `name` | `text` | Required | `Lunch` | Current menu name |
| `price_minor` | `bigint` | Required | `1250` | Current price, zero or more |
| `available` | `boolean` | Default `true` | `true` | May be ordered now |

- `(restaurant_id)` → [`restaurants`](#restaurants) `(id)`

[Table guide](#table-guide)

### riders

The counter speeds up nearby searches. Only the [assignment trigger](#assignment-safety) should change it. Reconcile it against active assignments.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK/FK | `bigint` | Required | `4` | Rider account ID |
| `role` FK | `text` | Fixed `RIDER` | `RIDER` | Restricts the profile to a rider |
| `capacity` | `integer` | Required | `2` | Positive number of slots |
| `active_load` | `integer` | Default `0` | `1` | Occupied slots, from zero through capacity |

- `(id, role)` → [`actors`](#actors) `(id, role)`

[Table guide](#table-guide)

### rider_positions

Replacing the latest point bounds storage. It cannot reconstruct a route. See [which clock governs a search](#location-and-search).

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `rider_id` PK/FK | `bigint` | Required | `4` | One current row per rider |
| `position` | `geography(Point,4326)` | Required | `POINT(77.0115 12)` | Last usable coordinates |
| `received_at` | `timestamptz` | Required | `12:15:00` | Service clock for online presence |
| `usable_at` | `timestamptz` | Required | `12:15:00` | Observation time, no later than receipt |
| `source_session` | `text` | Nullable | `phone-A` | Scope for device numbering |
| `source_sequence` | `bigint` | Nullable | `220` | Nonnegative sequence within a session |
| `online_epoch` | `bigint` | Required | `3` | Positive server-issued online period |
| `revision` | `bigint` | Required | `240` | Positive position version for ETA checks |

- `(rider_id)` → [`riders`](#riders) `(id)`

[Table guide](#table-guide)

### orders

The row answers current-state queries without replaying events. Dispatch owns the two search fields. Check [milestone consistency](#order-milestones) and [checkout retries](contracts.md#creating-an-order).

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK | `bigint` | Identity | `101` | Public order ID |
| `customer_id` FK | `bigint` | Required | `1` | Purchasing account |
| `customer_role` FK | `text` | Fixed `CUSTOMER` | `CUSTOMER` | Restricts ownership to a customer |
| `restaurant_id` FK | `bigint` | Required | `2` | Kitchen fulfilling the purchase |
| `idempotency_key` | `text` | Required | `lunch-42` | Unique per customer, nonempty after trimming spaces |
| `request_fingerprint` | `text` | Required | `fp-A` | Normalized content comparison, abbreviated here |
| `total_minor` | `bigint` | Required | `1250` | Positive frozen total exposed as `total` |
| `currency` | `text` | Required | `USD` | Three uppercase letters |
| `pickup` | `geography(Point,4326)` | Required | `POINT(77 12)` | Kitchen location frozen at checkout |
| `dropoff` | `geography(Point,4326)` | Required | `POINT(77.0344 12)` | Destination frozen at checkout |
| `status` | `text` | Default `PLACED` | `PICKED_UP` | Fulfillment stage |
| `placed_at` | `timestamptz` | Default database clock | `11:40:00` | Starts the unpaid window |
| `accepted_at` | `timestamptz` | Nullable | `11:43:00` | Restaurant commitment |
| `ready_at` | `timestamptz` | Nullable | `11:59:59` | Start of dispatch waiting time |
| `picked_up_at` | `timestamptz` | Nullable | `12:10:00` | Custody passes to the rider |
| `delivered_at` | `timestamptz` | Nullable | `NULL` | Actual handoff time |
| `cancelled_at` | `timestamptz` | Nullable | `NULL` | End of a cancelled order |
| `cancellation_reason` | `text` | Nullable | `NULL` | Nonblank reason for cancellation |
| `search_round` | `integer` | Default `1` | `1` | Positive dispatch attempt round |
| `next_search_at` | `timestamptz` | Nullable | `NULL` | Next search due, only while READY |
| `revision` | `bigint` | Default `1` | `358` | Positive order view version, independent of GPS revision |

- `(restaurant_id)` → [`restaurants`](#restaurants) `(id)`
- `(customer_id, customer_role)` → [`actors`](#actors) `(id, role)`

[Table guide](#table-guide)

### order_items

The shared restaurant key prevents cross-kitchen lines. Repeated items share one quantity. Later menu edits leave this snapshot intact.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `order_id` PK/FK | `bigint` | Required | `101` | Purchase containing this line |
| `restaurant_id` FK | `bigint` | Required | `2` | Must match both the order and menu item |
| `menu_item_id` PK/FK | `bigint` | Required | `11` | Listing selected at checkout |
| `item_name` | `text` | Required | `Lunch` | Name at checkout |
| `unit_price_minor` | `bigint` | Required | `1250` | Nonnegative price at checkout |
| `quantity` | `integer` | Required | `1` | Positive number of units |

- `(order_id, restaurant_id)` → [`orders`](#orders) `(id, restaurant_id)`
- `(restaurant_id, menu_item_id)` → [`menu_items`](#menu_items) `(restaurant_id, id)`

[Table guide](#table-guide)

### payment_events

Environment, provider and event ID together are unique. [Receipt decisions](contracts.md#payment-webhook) distinguish a retry from a second reported success.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK | `bigint` | Identity | `21` | Internal receipt ID |
| `environment` | `text` | Required | `eval` | Separates evaluation from other environments |
| `provider` | `text` | Required | `mock` | Source of the event |
| `event_id` | `text` | Required | `evt_101` | Provider event identity |
| `reported_order_id` | `text` | Required | `101` | Original order reference, even when unmatched |
| `order_id` FK | `bigint` | Nullable | `101` | Absent exactly for UNKNOWN_ORDER |
| `amount_minor` | `bigint` | Required | `1250` | Positive amount reported by the provider |
| `signed_at` | `timestamptz` | Required | `11:40:59` | Signature time used for freshness |
| `decided_at` | `timestamptz` | Required | `11:41:00` | Service decision time used for deadlines |
| `outcome` | `text` | Required | `APPLIED` | One of the five receipt outcomes |

- `(order_id)` → [`orders`](#orders) `(id)`

[Table guide](#table-guide)

### payment_reviews

**Separate example.** An extra success for order 101 creates receipt 22. It leaves receipt 21 applied. Resolution time and resolver appear together. The actor reference alone grants no permission to resolve a case.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `payment_event_id` PK/FK | `bigint` | Required | `22` | Receipt under investigation |
| `reason` | `text` | Required | `EXTRA` | Reason for manual review |
| `opened_at` | `timestamptz` | Required | `12:02:00` | Start of review |
| `resolved_at` | `timestamptz` | Nullable | `NULL` | Resolution time, no earlier than opening |
| `resolved_by` FK | `bigint` | Nullable | `NULL` | Actor who resolved the review |

- `(payment_event_id)` → [`payment_events`](#payment_events) `(id)`
- `(resolved_by)` → [`actors`](#actors) `(id)`

[Table guide](#table-guide)

### offers

Offer 32 follows Sam's expired offer 31. A stored deadline supports expiry scans. [Timing rules](#offer-timing) still apply when cleanup is late.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK | `bigint` | Identity | `32` | Invitation ID |
| `order_id` FK | `bigint` | Required | `101` | Order to collect |
| `rider_id` FK | `bigint` | Required | `4` | Only intended recipient |
| `online_epoch` | `bigint` | Required | `3` | Positive online period at issue |
| `search_round` | `integer` | Required | `1` | Positive search round at issue |
| `issued_at` | `timestamptz` | Required | `12:00:31` | Start of the acceptance window |
| `expires_at` | `timestamptz` | Required | `12:01:01` | Exclusive acceptance cutoff |
| `state` | `text` | Default `OPEN` | `ACCEPTED` | Invitation outcome |
| `closed_at` | `timestamptz` | Nullable | `12:01:00` | Closure time for a non-open offer |
| `close_reason` | `text` | Nullable | `NULL` | Optional explanation |

- `(order_id)` → [`orders`](#orders) `(id)`
- `(rider_id)` → [`riders`](#riders) `(id)`

[Table guide](#table-guide)

### assignments

The two end fields appear together. Keep closed assignments for replay. See [capacity and release](#assignment-safety).

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `offer_id` PK/FK | `bigint` | Required | `32` | Accepted invitation and assignment ID |
| `order_id` FK | `bigint` | Required | `101` | Order on that invitation |
| `rider_id` FK | `bigint` | Required | `4` | Recipient on that invitation |
| `offer_state` FK | `text` | Fixed `ACCEPTED` | `ACCEPTED` | Excludes unaccepted offers |
| `assigned_at` | `timestamptz` | Required | `12:01:00` | Time the rider took the slot |
| `ended_at` | `timestamptz` | Nullable | `NULL` | Release time, no earlier than assignment |
| `end_reason` | `text` | Nullable | `NULL` | DELIVERED or CANCELLED |

- `(offer_id, order_id, rider_id, offer_state)` → [`offers`](#offers) `(id, order_id, rider_id, state)`

[Table guide](#table-guide)

### tracking

A current ETA requires a first ETA, matching assignment, position version and calculation time. The GPS version survives replacement of the original point. [Worker checks](transactions.md#deadlines-and-derived-results) protect the first ETA and reject obsolete results.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `order_id` PK/FK | `bigint` | Required | `101` | Order whose ETA is shown |
| `assignment_offer_id` FK | `bigint` | Nullable | `32` | Assignment on this order |
| `first_eta` | `timestamptz` | Nullable | `12:23:00` | Original delivery estimate for comparisons |
| `current_eta` | `timestamptz` | Nullable | `12:30:00` | Latest supported arrival time |
| `estimated_at` | `timestamptz` | Nullable | `12:15:00` | When the latest estimate was calculated |
| `expected_pickup_at` | `timestamptz` | Nullable | `12:08:00` | Original pickup forecast for delay analysis |
| `position_revision` | `bigint` | Nullable | `240` | GPS input version used for this estimate |
| `unavailable_reason` | `text` | Nullable | `NULL` | Application-defined reason for withholding an ETA, such as `STALE_POSITION` |

- `(order_id)` → [`orders`](#orders) `(id)`
- `(order_id, assignment_offer_id)` → [`assignments`](#assignments) `(order_id, offer_id)`

[Table guide](#table-guide)

### order_events

Several events may share a revision. Validate each event's evidence. This example records the expected pickup time in shorthand.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK | `bigint` | Identity | `51` | Stable evidence reference |
| `order_id` FK | `bigint` | Required | `101` | Affected purchase |
| `revision` | `bigint` | Required | `230` | Positive order version, shared by related events |
| `event_type` | `text` | Required | `PICKED_UP` | Milestone or other material change |
| `actor_id` FK | `bigint` | Nullable | `4` | Actor responsible, empty for system events |
| `happened_at` | `timestamptz` | Required | `12:10:00` | Time of the change |
| `facts` | `jsonb` | Default `{}` | `{"expected":"12:08"}` | JSON object with event-specific evidence |

- `(order_id)` → [`orders`](#orders) `(id)`
- `(actor_id)` → [`actors`](#actors) `(id)`

[Table guide](#table-guide)

### delay_assessments

One assessment per order revision allows safe retries. Use a newer observation if time alone changes the result. Here the [two contributors](../requirements/acceptance.md#eta-and-support) are 120 seconds at pickup and 300 seconds of travel.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `order_id` PK/FK | `bigint` | Required | `101` | Order being assessed |
| `revision` PK | `bigint` | Required | `358` | Positive version of the assessed order |
| `observed_at` | `timestamptz` | Required | `12:15:00` | Time used to judge age and waits |
| `stage` | `text` | Required | `PICKED_UP` | Stage observed at that time |
| `eta_shift_seconds` | `integer` | Nullable | `420` | Signed change from first ETA, null if unknown |
| `contributors` | `jsonb` | Default `[]` | Two contributors | JSON array of supported reasons and evidence |

- `(order_id)` → [`orders`](#orders) `(id)`

[Table guide](#table-guide)

### support_tool_calls

Use only the [two authorized tools](contracts.md#support). Record restricted metadata after resolving the order. Keep pre-authorization failures in restricted request logs.

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `request_id` PK | `uuid` | Required | `00000000-0000-4000-8000-000000000101` | Groups calls for one question |
| `call_no` PK | `integer` | Required | `2` | Positive sequence within the request |
| `actor_id` FK | `bigint` | Required | `1` | Verified caller |
| `order_id` FK | `bigint` | Required | `101` | Authorized purchase |
| `revision` | `bigint` | Nullable | `358` | Consulted version, absent if lookup failed |
| `tool` | `text` | Required | `get_delay_assessment` | Authorized read tool |
| `outcome` | `text` | Required | `OK` | Result code, excluding answer text |
| `observed_at` | `timestamptz` | Required | `12:15:00` | Observation time for the lookup |

- `(actor_id)` → [`actors`](#actors) `(id)`
- `(order_id)` → [`orders`](#orders) `(id)`

[Table guide](#table-guide)

### rate_limit_buckets

Alembic revision `0003` adds one row per environment, actor and limited operation. See the [support request contract](contracts.md#support).

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `environment` PK | `text` | Required | `local` | Isolates service environments |
| `actor_id` PK, FK | `bigint` | → `actors.id` | `1` | Authenticated account |
| `operation` PK | `text` | Required | `support.ask` | Shared across orders and tokens |
| `full_at` | `timestamptz` | Required | `12:15:50` | Time the bucket will be full if no further requests arrive |

The [PostgreSQL adapter](../../tomato/adapters/postgres/rate_limits.py) admits one request when `full_at <= now + (burst - 1) × refill_interval`. It advances `full_at` by one interval from the later of database time and the previous value. A guarded upsert serializes concurrent admissions for this key. A denial reads the still-locked row to calculate the wait without changing it. The authentication transaction finishes before support reads order facts or contacts a model.

### jobs

Both targets are optional. This example checks the age of position 240 for assignment 32. See [claim state](#job-state) and the [job registry](transactions.md#job-registry).

| Column | Type | Value rule | Example | Meaning |
| --- | --- | --- | --- | --- |
| `id` PK | `bigint` | Identity | `81` | Persistent job ID across retries |
| `queue` | `text` | Required | `DEADLINES` | Worker queue |
| `kind` | `text` | Required | `CheckFreshness` | Handler selection |
| `order_id` FK | `bigint` | Nullable | `101` | Optional order target |
| `rider_id` FK | `bigint` | Nullable | `4` | Optional rider target |
| `work_key` | `text` | Required | `fresh/101/32/240/15` | Groups equivalent pending requests |
| `inputs` | `jsonb` | Default `{}` | `{"offer_id":32,"position_revision":240,"age":15}` | JSON object with job-specific inputs |
| `due_at` | `timestamptz` | Required | `12:15:15` | Earliest eligible execution time |
| `state` | `text` | Default `PENDING` | `PENDING` | Current processing state |
| `attempts` | `integer` | Default `0` | `0` | Nonnegative claim count |
| `claim_token` | `uuid` | Nullable | `NULL` | Unique identifier for this claim |
| `lease_until` | `timestamptz` | Nullable | `NULL` | Claim expiry |
| `last_error_code` | `text` | Nullable | `NULL` | Safe diagnostic code |

- `(order_id)` → [`orders`](#orders) `(id)`
- `(rider_id)` → [`riders`](#riders) `(id)`

[Table guide](#table-guide)

## Order milestones

Every order has a placement time. Each forward stage requires its own timestamp and all earlier ones, in nondecreasing order. Later milestones must be empty. The only forward stages are `PLACED`, `ACCEPTED`, `READY`, `PICKED_UP` and `DELIVERED`.

- Only `CANCELLED` has a cancellation time and a reason, both required. The reason must remain nonempty after trimming spaces. Earlier milestones may remain, but readiness still requires acceptance. Cancellation cannot precede the last recorded stage. Pickup and delivery must be absent.
- A `READY` order can be searching, offered or already assigned. Only `READY` may have a next search time. Leave it empty while an offer or assignment is active.
- These checks describe a valid snapshot. Handlers must still enforce [legal transitions](modules/orders.md#change-status), verify payment, validate the line total and protect the frozen quote.

## Offer timing

Expiry is exactly 30 seconds after issuance. Only `OPEN` has no closure time. Every closure must be at or after issuance. `ACCEPTED` closes strictly before expiry, `EXPIRED` at or after expiry, and `WITHDRAWN` has no additional time restriction. A reason is optional. An overdue open row can still exist, so [acceptance](transactions.md#accepting-an-offer) checks the clock even when cleanup is late.

## Job state

The [job registry](transactions.md#job-registry) defines the four queues and permitted work for each. The database limits queue names to `DISPATCH`, `DEADLINES`, `ETA` and `OPERATIONS`. Handlers validate the kind, target and inputs.

A `RUNNING` job requires both a claim token and lease expiry. `PENDING`, `DONE` and `FAILED` require both to be absent. The worker checks whether the lease is still valid and [recovers abandoned claims](transactions.md#worker-recovery).

## Location and search

Store `geography(Point,4326)` in longitude, latitude order. `received_at` controls [presence](contracts.md#rider-location). `usable_at` controls [customer freshness](contracts.md#tracking-stream). A new online period invalidates offers from before the gap. A new position revision invalidates older calculations.

Use the GiST index and `ST_DWithin` with a 1 mm candidate margin to avoid rounding at the boundary. Apply the inclusive `ST_Distance <= 3000` metre cutoff and other eligibility filters before limiting, then order by `ST_Distance` and rider ID. This avoids scanning ping history.

## Assignment safety

The fixed offer state in the [ER diagram](#relationships) ties each assignment to an accepted offer for that order and rider. The foreign key cannot require every accepted offer to have an assignment. The [acceptance handler](transactions.md#accepting-an-offer) saves both changes together.

The `assignment_load` trigger maintains the counter within the same transaction. Only a successful insert consumes a slot. A new assignment must start active and fails if the rider is full. The only allowed update is the first closure, preserving the offer, order, rider and start time. It returns one slot. Deletion and repeated closure fail. Restrict direct counter writes and reconcile load against active assignments.

## Indexes

### Conditional uniqueness

| Index | Guarantee |
| --- | --- |
| `one_applied_payment` | At most one `APPLIED` receipt per order. Other receipt outcomes remain available for investigation. |
| `one_open_offer` | At most one `OPEN` offer per order. A rider may receive offers for different orders. |
| `one_active_assignment` | At most one assignment without an end time per order. Historical assignments remain accessible. |
| `pending_work` | At most one `PENDING` job per queue and work key. A running attempt can have a pending successor. |

### Lookup indexes

| Query | Index and ordering |
| --- | --- |
| Nearby or silent riders | `positions_near_pickup` on position using GiST, `positions_last_seen` by receipt time |
| Order lists | `customer_orders` by customer then newest placement, `restaurant_orders` by restaurant, status and placement |
| Timers and search | `awaiting_payment_or_acceptance` by placement for placed orders, `ready_to_search` by next search, readiness and ID for ready orders |
| Payment history and follow-up | `receipts_by_order` by order and decision time, `open_reviews` by opening time for unresolved cases |
| Job reconciliation | `job_history` by queue, work key and state, including completed timer versions |
| Offers | `rider_inbox` by rider and expiry and `overdue_offers` by expiry, both for open offers. `tried_riders` by order, rider and newest issuance |
| Active deliveries | `active_rider_orders` by rider and order for assignments without an end time |
| Support evidence | `order_timeline` by order, revision and event ID, `tool_calls_by_order` by order and observation time |
| Worker recovery | `due_jobs` by queue, due time and ID for pending jobs, `abandoned_jobs` by lease expiry for running jobs, `jobs_for_order` by order and state |

## Design review

See [database scenarios](../requirements/acceptance.md#database-scenarios) for expected outcomes and [concurrent tests](../requirements/acceptance.md#correctness) for races.
