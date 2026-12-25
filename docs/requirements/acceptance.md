# Walkthrough and acceptance tests

[Guide](../README.md) · [Order 101](#order-101) · [Boundary cases](#boundary-cases) · [Database scenarios](#database-scenarios) · [Correctness](#correctness) · [Load tests](#acceptance-runs) · [Recovery](#recovery)

The examples below specify acceptance criteria. See [measured results](../validation.md) for run conditions, failures and limits. M1–M7 identify features, C1–C8 identify correctness tests and P1–P9 identify latency targets.

## Order 101

Maya orders lunch from Olive Kitchen on 21 December 2026. All times are UTC. The [column examples](../low_level_design/database_design.md#columns-and-keys) and [stream event](../low_level_design/contracts.md#tracking-stream) show the order at 12:15.

| Time | Event | Status | Customer sees |
| --- | --- | --- | --- |
| 11:40 | Maya places the order for 1,250 minor units. | `PLACED` | Awaiting payment |
| 11:41 | Receipt 21 confirms payment. | `PLACED` | Waiting for restaurant acceptance |
| 11:43 | The restaurant accepts. | `ACCEPTED` | Preparing |
| 11:59:59 | The kitchen marks the food ready. | `READY` | Finding a rider |
| 12:00:00 | Sam receives offer 31. It expires at 12:00:30. | `READY` | Finding a rider, no rider details |
| 12:00:31 | Jo receives offer 32, valid until 12:01:01 exclusive. | `READY` | Finding a rider |
| 12:01 | Jo accepts and takes one slot. | `READY` | Rider assigned, first ETA 12:23 |
| 12:10 | Jo collects the food. | `PICKED_UP` | On the way, ETA 12:25 |
| 12:15 | The estimated remaining travel time increases. | `PICKED_UP` | On the way, ETA 12:30 |
| 12:31 | Jo confirms delivery and releases the slot. | `DELIVERED` | Delivered, live fields cleared |

### Rider selection

At 12:00, check eligibility before taking the nearest candidate. These distances illustrate a single search. Jo's later ETA uses updated position data.

| Rider | Distance | Ping age | Load / capacity | Expected result |
| --- | ---: | ---: | ---: | --- |
| Nila | 0.3 km | 60 s | 0 / 2 | Offline exactly at cutoff |
| Dev | 0.6 km | 2 s | 2 / 2 | Full |
| Sam | 0.9 km | 4 s | 1 / 2 | First offer |
| Jo | 1.4 km | 1 s | 0 / 2 | Next if still eligible |
| Ari | 3.2 km | 2 s | 0 / 2 | Outside the radius |

### ETA and support

Use the [distance estimator](../low_level_design/modules/tracking.md#eta-calculation) and check the [support response](../low_level_design/contracts.md#support) against these facts.

| Observation | Calculation | Arrival |
| --- | --- | --- |
| 12:01 assignment | Adjusted legs of 1.5 and 4.5 km take 5 and 15 minutes. Add 2 minutes for pickup. | 12:23 |
| 12:08 still waiting | Expected pickup has passed with no revised wait. | Unavailable |
| 12:10 pickup | 4.5 km at 18 km/h takes 15 minutes. | 12:25 |
| 12:15 revised speed | 3 km at an illustrative 12 km/h takes 15 minutes instead of 10. | 12:30 |

At 12:26 the latest estimate is **7 minutes later** than the first. Maya is **3 minutes past** that first estimate. **4 minutes remain** only if the 12:30 estimate is still supported. Delivery at 12:31 is **8 minutes after** the first estimate. Test an earlier estimate, exactly zero elapsed time and cancellation separately.

**GPS gap variant.** Stop updates after 12:15. At 12:15:15 show the last position with its age and clear the ETA. At 12:16 clear the position too. A fresh ping at 12:17 with 2.6 adjusted km remaining at 12 km/h restores a 12:30 estimate. The first ETA stays 12:23.

## Boundary cases

Use separate variants of the walkthrough. A change in one row does not carry into the next.

| Change | Expected result |
| --- | --- |
| Leave the 11:40 order unpaid through 11:50. | Cancel for `PAYMENT_TIMEOUT`. No review until a matching late payment arrives. |
| Apply payment at 11:49:59. Run the original timer late. | Ignore the unpaid timer. If still waiting at 11:54:59, cancel for `RESTAURANT_TIMEOUT`, keep payment and open one refund review. |
| Race customer cancellation against restaurant acceptance. | First valid change wins. Neither action can reverse the other. |
| Race admin cancellation against assignment, then against pickup. | Assignment can still be cancelled and the slot returned once. Pickup first blocks cancellation. Cancellation first blocks both operations. |
| Sam's last ping was already 40 seconds old at offer time. | Withdraw 20 seconds later if silent. A malformed ping at second 59 cannot help. Reconnecting or firing an old timer cannot revive the offer. |
| Move Sam outside the radius or introduce a closer rider. | Withdraw for lost range. Keep a valid offer when only ranking changes. Test exactly 3 km and equal-distance ties. |
| Lose the location store or supply an invalid pickup. | Defer the search or flag the bad pickup for correction. Neither case establishes rider shortage. |
| Disconnect during pickup and reconnect after delivery. | Age the last point locally during the gap. Send only the current terminal view on reconnect. Old frames cannot restore location. |
| Route lookup fails, speed reaches zero or the stop order is unknown. | Keep valid status updates and withhold an unsupported ETA. A passed ETA cannot trigger delivery. |

## Database scenarios

These scenarios describe the expected behavior of the [database model](../low_level_design/database_design.md) with two orders and two riders. The nearer rider has one free slot. This example ends in cancellation and is independent of the [delivery walkthrough](#order-101).

<details>
<summary>Ten scenarios covering checkout, payment, dispatch and release</summary>

| Scenario | Expected result |
| --- | --- |
| A customer account is used to create a rider profile. | Reject the profile because the account has the wrong role. |
| The same customer reuses a checkout key on another order, or adds an item from another restaurant. | Reject each change. Keep the original orders and valid lines. |
| A payment arrives again, then a different success is reported for the same paid order. | Reject the reused event ID. Keep the distinct receipt as extra. Reject attempts to apply it as a second payment or open a second review for that receipt. |
| The kitchen marks both orders ready and queues searches, then undoes that work. | Both orders return to accepted and neither search remains queued. Readiness and queueing can be retried together. |
| Two pending searches share a work key in the same queue, or a job starts without a claim. | Reject the duplicate pending entry and the incomplete claim. |
| Both orders offer work to the nearer rider. Another offer targets an order that already has an open offer. | Offers for different orders use no capacity. Reject the second open offer for the same order. |
| The rider accepts exactly at expiry, an assignment precedes acceptance, or the wrong rider claims an accepted offer. | Reject each attempt. A matching acceptance before expiry can take the free slot. |
| The now-full rider tries to take the other order. A different rider tries to take the already assigned order. | Reject both assignments. Undo the disputed changes and withdraw the full rider's remaining offer. |
| The second order still needs a rider. Both riders are recently active and within range. | Skip the nearer full rider and select the next eligible rider. |
| An admin cancels before pickup and the assignment is closed twice. | The first closure returns one slot. Reject the second closure. Both riders finish with zero active orders. |

</details>

The cancellation scenario checks capacity release. Verify the remaining [cancellation effects](../low_level_design/transactions.md#transaction-boundaries) separately. The [concurrent cases](#correctness) below need independent connections.

## Correctness

One violation fails the run. Check every committed change, including intermediate states. Use independent PostgreSQL connections and synchronized starts.

| ID | Test | Required result |
| --- | --- | --- |
| C1 | Submit 20 concurrent [checkout requests](../low_level_design/contracts.md#creating-an-order), reorder lines, lose a response and retry after restart. | One logical order. Changed contents conflict. Another customer's key is independent. |
| C2 | Test wrong role, wrong owner, unpaid acceptance, pickup without assignment and cancellation racing pickup. | Only authorized transitions succeed. The first valid change governs custody. |
| C3 | Race duplicate dispatch jobs, expiry and the next offer. | At most one live offer and one active assignment per order. |
| C4 | Race two orders for the last slot. Repeat acceptance, delivery and cancellation. | Load equals active assignments at every commit and stays within capacity. |
| C5 | Forge or replay webhooks. Race duplicate and distinct event IDs. Test mismatched amounts and late payments. | At most one applied receipt and one review per exceptional receipt. |
| C6 | Compare order reads, tracking and support at the same revision and time. Exercise missing tools and malicious questions. | Authorized facts only. Check actual tool calls, stale data, terminal cleanup and privacy. |
| C7 | Stop a worker after claim. Drop an acknowledgement. Resume the stale worker. | Each ready order has an assignment, search, offer, retry or explicit exception. No stale writes. |
| C8 | Pay one second before unpaid expiry. Replay the webhook and old timer. Race restaurant acceptance and expiry. | Only the current deadline can cancel. Paid expiry opens one review and ends tracking. |

Repeat C3 and C4 **100 times each** with capacities 1 and 2 and multiple workers. Check just before, at and after each cutoff with a controlled clock. Apply the [agreed boundary rules](../README.md#implementation-decisions).

### Authentication and replay

- For C1, change a menu price or disable an item after checkout. Lose the response and retry with the same key. Expect the original ID, frozen lines and total, even after restart. A new key must use the current menu. Verify that payment still checks the original total.
- For C1 and C2, try forged prices or totals, invalid quantities, unavailable items and mixed restaurants. Check that rejected baskets leave no order, items or timer. See the [pricing examples](../low_level_design/modules/orders.md#testing-in-isolation).
- For C2, try forged ownership fields, a different account, an expired token and a rider using someone else's offer ID. Denied requests cannot trigger cleanup or disclose order details.
- For C5, change one body byte, supply conflicting signature headers and test both clock directions at 300 and 301 seconds. Re-sign an old event after restart and change details under the same ID. Check each [receipt outcome](../low_level_design/contracts.md#payment-webhook).
- For C6, try an ambiguous order, a model request for someone else's data, invented claims, a missing tool, a stale assessment and an order closing mid-answer. Verify the tool audit and ensure the model cannot obtain exact GPS or change state.

## M14a support rate limiting

Use a fresh customer budget with the default policy. Send six valid requests simultaneously across two API instances. Five enter support, one receives `429 RATE_LIMITED` with a `Retry-After` header between 1 and 10 seconds, and the denied request produces no tool calls or model activity. Check that repeating a denial leaves the refill time intact. Retry after the indicated wait and expect success.

Changing orders, renewing the token and restarting the API must preserve the same budget. A different customer can still ask questions. Verify order reads and checkout during exhaustion. Check partial refill, full refill after idle time, a custom limit, the disabled switch and unchanged rejection of unauthenticated and wrong-role requests. Use the [public verifier](../deployment.md#verify-the-public-service) after rollout.

## Acceptance runs

| Run | Setup and pass criteria |
| --- | --- |
| A · Contract | Exercise [all ten routes](../low_level_design/contracts.md#route-map), JWT and ownership failures, exact test hooks, evaluation flag on and off, common errors and OpenAPI at `/docs`. Complete one delivery. |
| B · Cooperative dispatch | Run 100 ready orders with distinct nearest eligible riders five times. Require all assigned and P4/P6 met. Leave the first offer unanswered separately for P5. |
| C · Evaluator burst | Send 300 orders in two minutes. Keep 100 riders online, in range and cooperating at capacity two. Hold deliveries open. Within 30 s of final readiness expect 200 active and 100 waiting. Deliver 100. Within 30 s of final release expect 200 active, 100 delivered and zero waiting. |
| D · Contention | Synchronize readiness and pings. Add full and silent riders, ignored offers, stale timers and worker crashes. Check C1–C8. |
| E · Sustained load | Run for 30 minutes with deliveries releasing slots. Test 100 riders, then explore 200 and 500. Require queues to drain and resources to stabilize. |
| F · Customer experience | Test 300 streams, reconnects, GPS gaps and delivery. Compare [order 101](#order-101) with tool evidence and ETA changes. No invented status, time or cause. |

### Measurements

- **Workload.** 50,000 orders a day average about 0.58 per second. Run C averages 2.5 per second. G2's 200 orders and 100 moving riders form a separate optional simulation.
- **Riders.** At 100 riders expect 2,400 pings over 24 five-second intervals, averaging 20 writes per second. Test 100 simultaneous pings and 100 offer reads per second.
- **Tracking.** With 200 assigned orders and five-second updates, expect about 40 location deliveries per second before status changes, retries and extra devices.
- **Results.** Record the environment, request counts, p50/p95/p99, maxima, misses, queue age, lock waits, peak load, waiting orders by age and reason, stream lag, ETA availability and error. Include time waiting for supply and time after supply returns. Check logs for sensitive data.

## Recovery

| Fault | What to verify |
| --- | --- |
| Worker stops after readiness, claim or offer. | Reconcile each stranded order within 30 seconds of recovery. A late acceptance fails even during downtime. Roll back readiness if the original job cannot be saved. |
| API restarts during a write or loses the response. | Read after success and retry the same operation. All acknowledged writes survive without duplicate effects. |
| Authoritative data becomes unavailable. | Pause unsafe decisions, retain assignments and resume searches from current facts after recovery. |
| Stream fails or the customer reads slowly. | Verify P8 on reconnect. Confirm terminal cleanup and check the [latest-only buffer](../README.md#implementation-decisions). |
| Model or delay tool times out. | Finish within 8 seconds with verified facts or an unavailable response. Continue core operations. |

Before submission verify the [repository and deployment requirements](../problem_statement.md#required-contract), README, evaluation flags and live API docs. A short load test cannot establish monthly availability.
