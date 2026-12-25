# API contracts

[Guide](../README.md) · [Request boundary](#request-boundary) · [Original contract](../problem_statement.md#required-contract)

See the [live OpenAPI schema](https://3.132.22.75/openapi.json) and [HTTP contract tests](../../tests/contract/test_http.py). Examples use decimal strings for IDs and UTC for timestamps.

## Manual walkthrough

Start with [test logins](../../README.md#test-logins). Use the returned IDs in place of the examples below.

1. **Customer** — [Create an order](#creating-an-order) with an `Idempotency-Key`. For restaurant ID R, lunch is item 10 × R + 1 at 1,250 cents and tea is 10 × R + 2 at 250 cents. The currency is USD.
2. **Mock provider** — Sign the [payment event](#payment-webhook) with the [published test key](../problem_statement.md#3-payment-webhook). Use the order's returned `id` and `total`. The [live verifier](../../scripts/verify_deployment.py) shows the exact signing steps.
3. **Restaurant** — Mark the order `ACCEPTED`, then `READY`.
4. **Rider** — Ping near the restaurant every five seconds, poll for offers and accept within 30 seconds. Report `PICKED_UP`, move toward the drop-off and report `DELIVERED`.
5. **Customer** — During delivery, follow [the SSE stream](#tracking-stream) or [ask about progress](#support).

## Route map

| Route | Handler | Result |
| --- | --- | --- |
| `POST /api/orders` | [`PlaceOrderHandler`](modules/orders.md#place-an-order) | [Create or replay](#creating-an-order) |
| `POST /api/orders/:id/status` | [`ChangeStatusHandler`](modules/orders.md#change-status) | `200` transition receipt, e.g. after `{"status":"READY"}` |
| `GET /api/orders/:id` | [`GetOrderHandler`](modules/orders.md#read-an-order) | `200` with `id`, `status` and `total` plus authorized fields |
| `POST /api/riders/:id/location` | [`ReportPositionHandler`](modules/riders.md#accept-a-position) | `200` with `accepted` and [position revision](#rider-location) |
| `GET /api/riders/:id/offers` | [`ListOffersHandler`](modules/dispatch.md#list-offers) | `200` with personal actionable offers, e.g. `{"offers":[{"offer_id":"32","order_id":"101"}]}` |
| `POST /api/riders/:id/offers/:offerId/accept` | [`AcceptOfferHandler`](modules/dispatch.md#accept-an-offer) | `200` with `offer_id`, `order_id` and original `assigned_at` |
| `GET /api/orders/:id/track` | [`TrackOrderHandler`](modules/tracking.md#follow-an-order) | `200` with [SSE](#tracking-stream) |
| `POST /api/payments/webhook` | [`ReceivePaymentHandler`](modules/payments.md#apply-a-payment) | [Receipt outcome](#payment-webhook) |
| `POST /api/support/ask` | [`AskSupportHandler`](modules/support.md#answer-a-question) | `200` with [grounded answer](#support) or `429` with `Retry-After` |
| `POST /api/eval/actors` | [`CreateEvalActorsHandler`](modules/identity.md#create-evaluation-actors) | `200` with the [exact actor arrays](../problem_statement.md#required-contract) when enabled |

Expose `/docs` and `/openapi.json`. FastAPI uses `{id}` for the brief's `:id`. Hide the evaluation route and its OpenAPI entry when disabled. When enabled, create matching profiles and a deterministic menu. Provision admins separately.

## Request boundary

`JwtAuth` verifies the token and loads the enabled account. Build the caller identity from that result. Protected handlers use the injected [Authorizer](modules/identity.md#uml-class-diagram) to check the action against the current relationship. Reject any attempt to set ownership, capacity, assignment, price or payment through an unrelated payload. Recheck changing relationships under lock before cleanup, replay or a new write.

Protect restaurant operations by matching the restaurant to the paid order. Check the authenticated rider against the path and offer recipient. Only an active assignee sees pickup and drop-off details. An offer contains only the two IDs in the [route map](#route-map). Return `{"offers":[]}` when none are actionable. A rider can simply ignore an offer.

## Creating an order

For [order 101](../requirements/acceptance.md#order-101), send `Idempotency-Key: lunch-42`.

```json
{
  "restaurant_id": "2",
  "items": [{"menu_item_id": "21", "quantity": 1}],
  "dropoff": {"lat": 12, "lng": 77.0344}
}
```

- Validate a nonblank key, a valid drop-off and a nonempty list of items.
- Use [Orders pricing rules](modules/orders.md#place-an-order) to validate and normalize quantities. Fingerprint the restaurant, normalized lines and equivalent numeric coordinates, excluding time and current prices.
- Check the key before reading current prices. For a new key, the server validates and prices the entire basket from a single menu snapshot. See [concurrent retries](transactions.md#transaction-boundaries).
- A new purchase returns `201` and `{"id":"101","status":"PLACED","total":1250}`. The public `total` is `orders.total_minor`.
- Same customer, key and fingerprint returns `200` with the original ID, frozen total and current status. Different contents return `409`. Keep keys throughout the order and for at least 24 hours after closure.

## Rider location

Match the authenticated rider to the path. Require finite `lat` in [−90, 90] and `lng` in [−180, 180]. Zero is valid. Optional `captured_at`, `source_session` and `source_sequence` identify old data. Under the rider lock compare sequences within a session. Ignore known duplicates, older samples and stale backlogs without renewing presence. Reject untrustworthy future times. Coordinates alone cannot distinguish retries from new stationary pings.

## Payment webhook

```json
{"id":"evt_101","type":"payment.succeeded","data":{"order_id":"101","amount":1250}}
```

The route passes the bounded HTTPS request body and its single unambiguous signature header to [WebhookVerifier](modules/payments.md#verify-a-delivery). Follow the [exact signature and evaluation secret](../problem_statement.md#3-payment-webhook). Verify `X-Signature` using HMAC-SHA256 over the supplied timestamp, a dot and unmodified body bytes. Use constant-time comparison before parsing. Absolute clock skew up to **300 seconds inclusive** passes the time check. Require unambiguous fields and a positive integer amount. Check the frozen total when deciding the receipt. If the verification secret or a reliable clock is unavailable, fail closed and alert operations.

| First applicable condition | HTTP | Durable outcome |
| --- | --- | --- |
| Missing, invalid or stale signature | `401` | No event consumed |
| Malformed body or fields | `400` | No payment change |
| Unsupported event type | `422` | No payment change |
| Event ID already processed for this environment and provider | `409` | Keep the original outcome, including on concurrent replay |
| Genuinely unknown order | `404` | `UNKNOWN_ORDER` with reported ID and no linked order. Retain for investigation. |
| Amount differs from frozen total | `422` | `AMOUNT_MISMATCH` and a review |
| Cancelled order, including unpaid expiry | `202` | `LATE` and a review. Keep cancelled. |
| Different event for an already paid, uncancelled order | `202` | `EXTRA` and a review. Preserve the applied receipt. |
| Unpaid `PLACED` order within its window | `200` | `APPLIED`, payment event, new order revision and restaurant timer. Fulfillment stays `PLACED`. |

Use the first matching row. Use service time for order eligibility. Preserve the original outcome across restarts and the full retry window, even if the provider signs the same event again. Flag changed details under the same ID. Return `503` for an uncertain write. Acknowledge only committed [payment decisions](transactions.md#transaction-boundaries). A failed lookup cannot establish `UNKNOWN_ORDER`.

## Tracking stream

Return `text/event-stream`. Check ownership and send a full snapshot on connection and reconnect. Catch up immediately from its revision. If already closed, send the cleared terminal snapshot and end the connection. Batch revision checks per instance every 500 ms. Release database connections between reads.

<details>
<summary>Example event at 12:15 UTC and ordering rules</summary>

```text
id: 101:358:0
event: order
data: {"id":"101","revision":358,"as_of":"2026-12-21T12:15:00Z","status":"PICKED_UP","progress":"PICKED_UP","position":{"lat":12,"lng":77.0115,"observed_at":"2026-12-21T12:15:00Z"},"freshness":"FRESH","eta":"2026-12-21T12:30:00Z","estimated_at":"2026-12-21T12:15:00Z","eta_unavailable_reason":null}

```

The event ID combines order ID, order revision and visibility phase. Compare revision and phase numerically. Advance the phase when time changes visibility without a write. Reset it only on a newer revision. Reject older frames. Position revision 240 identifies the separate GPS input.

</details>

Map `eta` and `eta_unavailable_reason` to the [tracking fields](database_design.md#tracking) `current_eta` and `unavailable_reason`. Recheck [position age](../requirements/acceptance.md#eta-and-support) at send time, even during silence. Nulls clear old fields. Heartbeats cannot renew GPS. Use a [latest-only buffer](../README.md#implementation-decisions) for slow readers. On closure, replace buffered updates with a final cleared view and end the feed. Stop on lost authorization. Browser clients sending bearer headers can use streaming fetch. Keep tokens out of URLs.

## Support

```json
{"order_id":"101","question":"Why did the arrival time change?"}
```

```json
{
  "order_id": "101",
  "status": "PICKED_UP",
  "as_of": "2026-12-21T12:15:00Z",
  "eta": "2026-12-21T12:30:00Z",
  "answer": "Your order was picked up at 12:10. Pickup took two minutes longer than estimated, and the estimated travel time increased by five minutes. The latest estimate is 12:30."
}
```

Require an explicit order reference and a nonempty question. Never pick the newest order on the user's behalf. Return `eta: null` when withheld. A missing delay explanation permits a factual status answer. If current order facts cannot be established, return `503`.

After request validation and customer authentication, consume one token from the [support budget](database_design.md#rate_limit_buckets) before looking up an order. The default capacity is five with one token restored every ten seconds. On exhaustion return `429` with code `RATE_LIMITED` and `Retry-After` rounded up to a positive whole number of seconds. A denied request cannot invoke tools or the model. Missing credentials, disabled accounts, invalid bodies and disallowed roles do not spend tokens.

### Tool calls

Bind the authorized actor and order on the server before contacting the model. Run required calls even when the model omits them. Treat questions and stored text as untrusted. Bound the call loop and keep model requests outside database transactions.

| Tool | Result |
| --- | --- |
| `get_order_snapshot` | Authorized status, revision, observation time, payment and review facts, assignment, freshness, ETA and terminal times. Exclude precise coordinates and unrelated deliveries. |
| `get_delay_assessment` | First ETA, current change or actual arrival, relevant milestones and supported reasons at the same revision and time. Recompute from matching evidence if the saved assessment is behind. |

See the [answer sequence](modules/support.md#answer-a-question), [snapshot tool](modules/support.md#read-the-scoped-snapshot) and [delay tool](modules/support.md#explain-a-changed-eta) for the call order and failure paths.

### Delay evidence

Keep the stage, timing, contributors and location quality separate. Show code-level evidence only to an authorized admin for the specified order.

| Code | Evidence required |
| --- | --- |
| `PAYMENT_PENDING`, `RESTAURANT_PENDING` | Unpaid or paid `PLACED` order within its corresponding window |
| `RESTAURANT_TIMEOUT`, `PREPARATION_OVERRUN` | Recorded timeout or a missed, documented readiness target |
| `NO_ELIGIBLE_RIDER`, `OFFER_EXPIRED` | Successful empty search or actual offer expiry |
| `PICKUP_WAIT`, `TRAVEL_ESTIMATE_INCREASED` | Missed expected pickup or comparable route estimates showing extra travel |
| `TRACKING_STALE`, `RIDER_OFFLINE` | Position age or confirmed silence. Neither establishes the cause of a delay. |
| `UNKNOWN` | An observed delay without enough evidence to explain it |

Keep an empty list for ordinary progress. Compare travel estimates after accounting for elapsed time, progress and known stops. Avoid double-counting intervals, guessing traffic or promising refunds. Record restricted tool metadata without prompts, precise GPS, addresses or tokens.

## Errors

Use one envelope for validation and application errors.

```json
{"error":{"code":"OFFER_EXPIRED","message":"This offer has expired.","request_id":"req_42"}}
```

`400` malformed request or missing key · `401` failed authentication · `403` disallowed role · `404` missing or out-of-scope resource · `409` conflict · `422` invalid value · `429` support budget exhausted · `503` required dependency unavailable.

Once streaming begins, close failed connections and reauthorize on reconnect.
