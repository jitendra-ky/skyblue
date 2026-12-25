# Tomato Live — Software Requirements Specification

## Scope

The system must support food delivery in one city, from order placement and payment confirmation through restaurant preparation, rider dispatch, live tracking, delivery and customer support. The backend must work without a frontend.

## Functional requirements

### M1 Permissions

Authenticate people with JWTs. Verify the signature, allowed algorithm, issuer, audience, expiry, enabled account and role. Authorize each operation against the specific resource and its current state, including retries, stream reconnects and support tool calls. Deny all other access.

| Actor | Permitted actions |
| --- | --- |
| Customer | Place orders for themselves. Read, track and ask about their own orders. Cancel while `PLACED`. |
| Restaurant | Read its own paid orders. Accept or decline a paid `PLACED` order. Mark an `ACCEPTED` order ready or cancel it if unable to fulfill it. |
| Rider | Report their own location, list personal offers and accept offers addressed to them. Only the active assignee may read delivery details and confirm pickup and delivery. End that access on closure. |
| Admin | Inspect one order's history, payment, dispatch and delay evidence. Cancel before pickup with a recorded reason. No payment or arbitrary status overrides. |

Reject unauthorized requests without disclosing another actor's resources. Validate inputs and use one error format. Keep provider authentication and evaluation access separate from personal access.

### M2 Order lifecycle

- Require a nonblank idempotency key, a valid destination and a nonempty order from one restaurant. All items must be available. Combine duplicate items with positive integer quantities. Calculate a positive total in integer minor units. Preserve pickup, destination, item names, quantities, unit prices and currency at checkout.
- For the same customer and key, equivalent contents must return the original order ID, frozen total and current status even after a menu change. Reject different contents under the same key. Keep the key for the order's lifetime and at least 24 hours after closure.
- Allow only `PLACED → ACCEPTED → READY → PICKED_UP → DELIVERED` and the cancellations permitted by M1 and the deadlines below. Require confirmed payment before restaurant acceptance and an active assignment before pickup. Payment and rider acceptance do not advance fulfillment status.
- Cancel a still-unpaid order 10 minutes after placement. Payment applied before that cutoff replaces the unpaid deadline with 5 minutes for restaurant acceptance. At either cutoff expiry wins. A retry or late timer cannot extend a window.
- On cancellation, record the reason, stop searches, close outstanding offers, end any assignment, notify affected parties and stop tracking. Keep any applied payment and open a refund review. Never reopen a cancelled or delivered order.
- When valid actions compete, recheck the resulting state after each success. Pickup ends ordinary cancellation. A failed handoff retains custody and the occupied slot until operations resolves it. Record each change with time and actor or system cause.

### M3 Rider location and availability

- Accept location updates every 5 seconds. Use the latest valid position. A credible stationary update counts. Invalid, known duplicate, out-of-order or stale samples cannot renew presence or replace newer data.
- A rider becomes online on the first accepted ping and offline after 60 seconds of silence by service receipt time. A new valid ping after that gap starts a new online period. Prior offers stay invalid.
- Withdraw pending offers on loss of presence. Preserve active assignments, flag affected deliveries and verify custody before intervening. GPS loss alone cannot reassign an order or block an otherwise valid delivery.
- If location data is unavailable, defer decisions that require it. An outage alone cannot establish rider inactivity.

### M4 Dispatch

1. Search asynchronously through a queue once an order is `READY`, unassigned and without a live offer. Dispatch must run outside the HTTP request.
2. From the frozen pickup, select the closest online rider with spare capacity within the initial 3 km inclusive radius. Exclude riders already tried this round and those in cooldown. Break distance ties by rider ID.
3. Permit one live offer per order and multiple offers per rider. Offers reserve no slots. Only the intended rider can accept, strictly before 30 seconds from issuance. Polling and later ranking changes do not alter the offer.
4. Recheck the order, recipient, offer, time, range, online period and capacity at acceptance. Allow at most one active assignment per order. Acceptance consumes one slot. Pickup consumes no extra slot. Delivery or pre-pickup cancellation releases it exactly once. Never exceed capacity, including during simultaneous acceptances.
5. Withdraw offers on loss of eligibility, including movement out of range or the last slot filling. After expiry or withdrawal, immediately try the next eligible rider. Ignore late responses to closed offers.
6. If no rider qualifies, keep the order ready and begin a new round after 5 seconds or sooner on an eligibility change. Wait at least 30 seconds after an unanswered offer expires before offering that order to the same rider again. Prefer older waiting orders when supply returns.
7. Flag an order still unassigned 2 minutes after readiness and continue searching. Distinguish a successful empty search from invalid pickup data or an unavailable location service.

### M5 Live tracking and ETA

Provide the owning customer with status from placement. Distinguish awaiting payment, waiting for restaurant acceptance, preparation, finding a rider, assignment awaiting pickup, transit and closure. Only an active assignment may expose that rider's location or a delivery ETA. Never disclose candidates or another delivery.

| Age of the last trustworthy position while assigned | Customer visibility |
| --- | --- |
| Under 15 seconds | Current position and any supported ETA |
| 15 to under 60 seconds | Last known position with its age, no live ETA |
| 60 seconds or more, missing or unverifiable | Status only |

- Measure age from observation time, labelling receipt time when used as a fallback. Apply visibility limits during silence and disconnection. Resume live data only on valid evidence.
- Estimate arrival from remaining travel and known stops. Include travel to the restaurant and the pickup allowance once before pickup. Recalculate on assignment, new usable evidence, pickup, route changes and recovery. Withhold unreliable estimates. Identical evidence cannot move arrival later.
- Preserve the original expected pickup and the first valid delivery ETA. An ETA is an estimate. Neither proximity nor a countdown reaching zero establishes delivery.
- Start or resume a stream with the current authorized snapshot. Older updates cannot reverse progress. On delivery or cancellation clear live fields, send the terminal state and end the feed. Stop access on loss of authorization.

### M6 Payments

- Accept mock payment confirmations only through an authenticated `payment.succeeded` webhook. Verify the exact received body and reject ambiguous, forged or stale deliveries. Allow up to 300 seconds of absolute signature clock skew, inclusive. Use service decision time for order deadlines.
- Only a matching positive amount for an unpaid `PLACED` order within its window can establish `PAID`. Keep payment pending during that window if confirmation is missing. A customer claim cannot authorize payment. Missing confirmation alone cannot justify reporting a failed charge or requesting a second payment.
- Process each event ID once per environment and provider, across retries and restarts. Reject replays, preserve the first outcome and flag conflicting details. Apply at most one receipt per order.
- Retain unknown-order receipts for investigation without attaching them to a later order. Review mismatched amounts, late payments, additional successes and applied payments followed by cancellation. A distinct event alone cannot establish a second charge.
- Open at most one review per affected receipt. Refund execution is outside scope.

### M7 AI support

- Answer order status and delay questions only for an authorized, explicit order. Require a fresh read-only `get_order_snapshot` call. For a delay question also require `get_delay_assessment` for the same order, revision and observation time.
- Enforce scope even if a question, stored note or model response requests different access. Never allow support to change an order, payment or assignment. Verify facts before answering. If facts change, refresh once, then omit disputed details. Use verified facts if the model fails. Return unavailable if current order facts cannot be established.
- Compare forecasts and actual delivery with the first valid ETA, without a guaranteed deadline. Distinguish forecast change, elapsed time past the first estimate and remaining time. Before the first ETA report stage and measured wait. Stop elapsed time on cancellation.
- Classify delays for operations independently of questions. Distinguish payment and restaurant waits, restaurant timeout, preparation overrun, rider shortage, expired offers, pickup wait, increased travel estimates and tracking gaps. Require evidence for each cause. Separate location quality from delivery delay. Record unknown causes explicitly and avoid counting the same interval twice.
- Give customers plain-language explanations. Restrict detailed evidence to authorized operations staff. Never invent a status, cause, arrival time or refund promise.

## External interface requirements

Expose OpenAPI documentation at `/docs`. Order responses must include `id`, `status` and `total`. Support the following HTTP operations.

| Method and path | Required behavior |
| --- | --- |
| `POST /api/orders` | Create or replay an order using `Idempotency-Key`. |
| `POST /api/orders/:id/status` | Request an authorized transition. |
| `GET /api/orders/:id` | Read the current authorized order. |
| `POST /api/riders/:id/location` | Accept the rider's position. |
| `GET /api/riders/:id/offers` | Return `offers` containing only `offer_id` and `order_id` for each actionable offer. |
| `POST /api/riders/:id/offers/:offerId/accept` | Accept the specified personal offer. |
| `GET /api/orders/:id/track` | Stream order updates using server-sent events. |
| `POST /api/payments/webhook` | Receive `id`, `type`, `data.order_id` and `data.amount`. Validate `X-Signature` with Unix timestamp `t` and hexadecimal `v1` HMAC-SHA256 over `t`, a dot and the raw body. |
| `POST /api/support/ask` | Answer a question about the specified order using authorized tools. |
| `POST /api/eval/actors` | When enabled, accept counts for `riders`, `restaurants` and `customers`, `near` with `lat` and `lng`, and `rider_capacity`. Return the three named arrays with `id` and `token` for each entry and `capacity` for riders. |

## Non-functional requirements

### Consistency and recovery

- A successful change must be durable and visible on the next authorized order read. A retry after a lost response, concurrent request or restart must never repeat a business effect. Preserve original deadlines and all acknowledged writes.
- Defer unsafe decisions when authoritative data is unavailable. Account for stranded work within 30 seconds of recovery. Resume from current facts without reviving expired offers, old locations or closed orders.
- Target 99.9% successful valid core API requests over a rolling 30 days. Count unexpected errors, wrong outcomes and timeouts as failures. Measure expected refusals, dispatch, streaming and support separately.
- Keep ordering, payment and dispatch available during support failures. Finish a degraded support request within 8 seconds using verified facts or an unavailable response.

### Capacity and latency

Support 50,000 orders per day in one city and a burst of 300 orders in 120 seconds with 100 moving riders. Preserve capacity and assignment guarantees under saturation. Support 300 simultaneous tracking connections.

| ID | Interval | Maximum p95 |
| --- | --- | ---: |
| P1 | Request arrival to response for order reads and rider offer reads | 250 ms |
| P2 | Request arrival to confirmed outcome for order creation, status changes, offer acceptance and payment webhooks | 500 ms |
| P3 | Valid location received to visibility in a nearby-rider search | 500 ms |
| P4 | Committed `READY` to first offer visible to the rider, with eligible supply | 2 s |
| P5 | Offer expiry or withdrawal to next visible offer when another eligible candidate exists | 2 s |
| P6 | Committed `READY` to confirmed assignment in the cooperative rider test | 5 s |
| P7 | Accepted location or committed status change to receipt by a healthy connected customer | 2 s |
| P8 | Authorized tracking connection or reconnect to a current snapshot | 1 s |
| P9 | Support request to grounded answer with tools and model available | 5 s |

P4–P6 assume eligible riders and spare capacity. P6 assumes one poll per second and immediate acceptance. Measure supply waits and actual rider response separately. Count timeouts, unexpected failures and missing outcomes as misses.

### Privacy and audit

Isolate evaluation credentials, personal access tokens and provider secrets. Restrict payment reviews, intervention records and support tool metadata. Exclude credentials, signatures, raw payment bodies, exact GPS, addresses and support conversations from routine logs. Do not send precise location or unrelated personal data to the model.

## Evaluation and optional scope

- Provide a public GitHub repository created after the brief unlocks and a deployed API. Enable the actor hook by environment flag and use the designated evaluation webhook secret only for evaluation. Hide the hook and its documentation when disabled. Never provision admins through it.
- **Optional G1 and G2** include dispatch race integration tests and a simulator for 200 orders and 100 moving riders.
- **M14a rate limiting** applies to authenticated customer support requests. Share each customer's budget across orders and API instances in one environment. Allow five immediate requests by default and refill one every ten seconds. Refuse excess requests with `429 RATE_LIMITED` and a positive `Retry-After` in seconds. Preserve the other routes and skip all support tools and model work on refusal.
- **Other bonus features** include two-order route batching and surge-aware assignment.
