# Transactions and workers

[Guide](../README.md) · [Boundary cases](../requirements/acceptance.md#boundary-cases) · [Database constraints](database_design.md#table-guide) · [Job registry](#job-registry)

## Transaction boundaries

Save each row's changes together or roll them all back. Return success only after commit. On an uncertain result, retry with the original identity.

| Operation | What must commit together |
| --- | --- |
| Place order | Read one menu snapshot for a new purchase. Save the [server-priced order and frozen lines](modules/orders.md#pricing-and-snapshots), placement event and unpaid timer together. On a competing key, reread the winning fingerprint before returning a result or quote error. |
| Receive payment | [Receipt outcome](contracts.md#payment-webhook), due cancellation, review or payment event, revision and applicable timer. A duplicate rolls back all tentative effects. |
| Change status | Authorization, deadline and state checks, milestone, event, revision and required jobs. `READY` schedules search and a wait check. |
| Report position | Latest point, online period and position revision, affected order revisions, offer withdrawals, replacement searches, nearby wake-ups on eligibility changes, ETA and freshness jobs. |
| Issue offer | One open offer, online period, search round, expiry job and search completion. After a successful empty search, record the result, advance the round and schedule the retry. |
| Close order | Terminal status and reason where required, closed offers, cleared search and live fields, ended assignment, release wake-up, review if paid and cancelled, final event and revision. |
| Admit support request | Authenticate the enabled customer and consume one [support token](database_design.md#rate_limit_buckets) in the same transaction. Finish before order lookup or model work. An exhausted bucket stays unchanged. |

A status replay matches the same order, actor, transition and reason. Return only the original receipt. Never restore read access or repeat effects. A refusal can require committed cleanup, such as closing an expired offer before returning `409`.

## Shared transaction

The initiating command or job owns the transaction. A [cross-module operation](README.md#cross-module-interfaces) that changes state receives `work` for this same attempt. Only the owner begins, commits or rolls back. An effect cannot open an independent session, commit a partial result or publish work before commit.

Supply each effect with its own existing persistence interface bound to that same session. For example, `OrderEffects` records a change through `OrderUnitOfWork` and `PaymentEffects` opens a review through `PaymentUnitOfWork`. Each sees only its own operations. The shared `work` argument carries the current transaction and scheduling context. It never requires treating one module's unit of work as another's.

| Initiator | Operations sharing the transaction | Failure check |
| --- | --- | --- |
| Orders closes a paid, assigned order | Release the assignment, request the review, clear tracking and record the final change with any jobs. | If the review write fails, the attempted release and cancellation roll back too. |
| Payments receives a matching success at unpaid expiry | Expire the order and record the late receipt and review. | A duplicate receipt rolls back all effects of the losing attempt. |
| Riders withdraws an invalid offer | Save the accepted position, withdraw affected offers and schedule replacement searches. | If enqueue fails, the position and offer changes roll back together. |
| Dispatch records a wait alert | Record the order change, successors and job completion. | A lost claim at completion rolls back the alert as well. |

In an isolated test, use one recording transaction across all injected doubles. Check that each effect receives the same `work` and that rollback discards staged writes and jobs. Real sessions and independent connections are still required to verify the [database scenarios](../requirements/acceptance.md#database-scenarios).

## Lock order

Use PostgreSQL `READ COMMITTED` and a fresh SQLAlchemy `AsyncSession` per concurrent attempt. Share it only within that unit of work, including the queue writer. For job results, lock and verify the worker's claim first. Lock only the necessary business records, each group in ascending ID order.

**Riders → positions → orders → offers**

Discover affected assignments and offers again under the rider lock. Restart if an earlier lock is missing. In particular, a cancellation discovering a new assignment must restart. Recheck ownership, state and time after waiting. Sample `clock_timestamp()` at the guarded write for both the check and the recorded time. The [guarded write time](../README.md#implementation-decisions) decides restaurant acceptance.

Schedule jobs in stable key order. Retry deadlocks, serialization failures or changed lock sets up to twice with jitter and a new session. Keep route calculation, model calls and streaming outside write locks.

## Finding a rider

1. Check readiness, search round, due time and assignment. Resolve an overdue open offer by its own ID before issuing a replacement.
2. Use the [spatial query](database_design.md#location-and-search). Filter by presence, capacity, range, prior attempts this round and cooldown before limiting results. See the [selection example](../requirements/acceptance.md#rider-selection).
3. Recheck the order, round and candidate's rank after waiting for locks. Restart if the winner changed. Stop if another worker issued an offer. Later changes in ranking cannot displace a valid offer.
4. Confirm an empty result under the order lock. Keep the retry job and `next_search_at` in sync. Clear the field when issuing an offer. Retry a failed query without recording a rider shortage.

## Accepting an offer

1. Check the recipient before any replay or cleanup. Return a previous success for that rider even after closure. A closed or superseded ID cannot change a later offer.
2. If the deadline passed, expire the specific open offer. If the rider lost range, presence, online period or capacity, withdraw it. Resume search only for a ready, unassigned order.
3. For a valid win, mark the offer `ACCEPTED` before inserting the assignment. The [load trigger](database_design.md#assignment-safety) consumes one slot. Clear search timing and schedule tracking updates. If full, withdraw competing offers and requeue those orders.

**Last-slot test.** Sam has one of two slots occupied and accepts offers for orders 201 and 202 together. The first transaction locks Sam and both orders. If it commits, the other sees a withdrawn offer. If it rolls back, the other may still win before expiry.

<details>
<summary>Sequence · Two acceptances compete for Sam's last slot</summary>

```mermaid
---
config:
  theme: base
  themeVariables:
    actorBkg: "transparent"
    actorBorder: "#64748b"
    actorTextColor: "#172B40"
    signalColor: "#334155"
    signalTextColor: "#172B40"
  sequence:
    mirrorActors: false
---
sequenceDiagram
    box rgb(229,231,235) Http
        participant H as HttpRoutes
    end
    box rgb(219,234,254) Dispatch
        participant A as AcceptOfferHandler<br/>201
        participant B as AcceptOfferHandler<br/>202
        participant X as OfferAcceptanceUnitOfWork<br/>201
        participant Y as OfferAcceptanceUnitOfWork<br/>202
    end
    par Order 201 request
        H->>A: handle(principal: Principal,<br/>command: AcceptOfferCommand)<br/>: AssignmentReceipt<br/>command = command201
        A->>X: begin() : None
    and Order 202 request
        H->>B: handle(principal: Principal,<br/>command: AcceptOfferCommand)<br/>: AssignmentReceipt<br/>command = command202
        B->>Y: begin() : None
    end
    Note over A,Y: One possible lock order. The winner is not predetermined.
    A->>X: lockScope(command: AcceptOfferCommand)<br/>: OfferFacts<br/>command = command201
    X-->>A: Sam and both affected orders locked
    B->>Y: lockScope(command: AcceptOfferCommand)<br/>: OfferFacts<br/>command = command202
    Note over B,Y: Wait for the rider lock
    Note over A,X: Recipient and eligibility checks pass
    A->>X: acceptIfLive(facts: OfferFacts,<br/>grant: OfferGrant) : AcceptanceOutcome
    X-->>A: Last slot and withdrawal for order 202 staged
    alt First transaction commits with required jobs
        A->>X: commit() : None
        A-->>H: Receipt for order 201
        Y-->>B: Offer for order 202 withdrawn
        B->>Y: rollback() : None
        B-->>H: 409 after recipient check
    else First transaction fails
        A->>X: rollback() : None
        A-->>H: No committed assignment
        Y-->>B: Reloaded facts and available slot
        B->>Y: now() : Instant
        Y-->>B: Time after waiting
        Note over B,Y: Resume normal acceptance checks, including expiry
    end
```

</details>

Follow the individual steps from [readiness](modules/orders.md#change-status) through [search](modules/dispatch.md#find-a-rider), [polling](modules/dispatch.md#list-offers) and [acceptance](modules/dispatch.md#accept-an-offer).

## Deadlines and derived results

- Status, payment and timeout handlers use the same [deadline rule](modules/orders.md#deadlines). Under the order lock, check the current applied receipt. Ignore a superseded timer. Reschedule an early check for the original due time. A matching payment at unpaid expiry records cancellation, a late receipt and a review together.
- If restaurant acceptance waits for a lock until expiry, commit cancellation and review before returning a conflict. If two different valid payment events compete, the extra receipt cannot reset the restaurant timer.
- Write `first_eta` only once. Before saving a calculation, recheck order revision, assignment, stage, position revision, age and route. Discard stale work and requeue if needed. An ETA completion cannot schedule the same calculation again. Invalidate unsupported estimates on changed inputs, including another assignment affecting the route.
- Advance the order revision on committed visible changes. Check age again at send time. Keep material evidence without storing a full GPS trail. Assessments and tool traces cannot trigger another assessment or overwrite newer evidence.

## Job registry

Job kinds map to `<Kind>JobHandler.run(claim: JobClaim) : JobOutcome`. See the [signature key](README.md#method-signatures) and [open return types](README.md#signature-types-to-confirm). Keys identify equivalent pending work within a queue. For example, `fresh/101/32/240/15` checks order 101, offer 32, position revision 240 at age 15 seconds.

<details>
<summary>All 11 jobs, keys and guards</summary>

| Queue and kind | Work key | Handler | Trigger and guard |
| --- | --- | --- | --- |
| `DISPATCH / FindRider` | `search/{order}` | [`FindRiderJobHandler`](modules/dispatch.md#find-a-rider) | On readiness, withdrawal, expiry or retry. Verify ready, unassigned, due and without a live offer. |
| `DISPATCH / WakeNearby` | `available/{rider}` | [`WakeNearbyJobHandler`](modules/dispatch.md#wake-nearby-searches) | On meaningful eligibility change or release. Find nearby waiting orders, bring their search forward in small batches and recheck eligibility during selection. |
| `DEADLINES / CheckPayment` | `unpaid/{order}` | [`CheckPaymentJobHandler`](modules/orders.md#deadlines) | At placement plus ten minutes. Verify still unpaid and placed. |
| `DEADLINES / CheckRestaurant` | `accept/{receipt}` | [`CheckRestaurantJobHandler`](modules/orders.md#deadlines) | At payment plus five minutes. Verify the same applied receipt and pending acceptance. |
| `DEADLINES / ExpireOffer` | `expire-offer/{offer}` | [`ExpireOfferJobHandler`](modules/dispatch.md#expire-an-unanswered-offer) | At `expires_at`. Verify this exact open offer. Expiry is independent of poll time. |
| `DEADLINES / CheckPresence` | `presence/{rider}/{position_revision}` | [`CheckPresenceJobHandler`](modules/riders.md#lose-and-regain-contact) | At receipt plus 60 seconds. Check unchanged position and epoch. Withdraw pending offers, retain active assignments and flag affected deliveries. |
| `DEADLINES / CheckFreshness` | `fresh/{order}/{offer}/{position_revision}/{age}` | [`CheckFreshnessJobHandler`](modules/tracking.md#check-position-freshness) | At usable time plus 15 and 60 seconds. Recheck assignment and source revision before changing visibility. |
| `DEADLINES / CheckPickup` | `pickup/{offer}` | [`CheckPickupJobHandler`](modules/tracking.md#check-expected-pickup) | At expected pickup. Recheck active assignment and missing pickup. Hide an unsupported estimate and assess the wait. |
| `DEADLINES / CheckDispatchWait` | `waiting/{order}` | [`CheckDispatchWaitJobHandler`](modules/dispatch.md#flag-a-dispatch-wait) | At readiness plus two minutes. Verify continued wait and record one operational alert. |
| `ETA / RefreshEta` | `eta/{order}` | [`RefreshEtaJobHandler`](modules/tracking.md#refresh-the-eta) | On assignment, new position, pickup or route change. Merge refresh requests and use the newest valid inputs. |
| `OPERATIONS / AssessDelay` | `assess/{order}` | [`AssessDelayJobHandler`](modules/support.md#classify-for-operations) | On material milestone, search outcome, estimate change or time boundary. Recheck view and evidence. Save one assessment per order revision. |

Schedule freshness checks on assignment even when the position already exists. Apply any crossed thresholds immediately.

</details>

## Worker recovery

1. **Claim.** Poll small batches every 250 ms initially, with separate budgets per queue. Order due jobs by `due_at, id`. Use `FOR UPDATE SKIP LOCKED` only for claims. Record a [running claim](database_design.md#job-state) with a fresh token, increment attempts and commit.
2. **Complete.** Verify the live token and lease before writing and again at completion. Save business effects, successor jobs and `DONE` together. A failed final guard rolls everything back.
3. **Merge.** If a [pending successor](database_design.md#conditional-uniqueness) exists, keep the earliest due time and newest compatible inputs. Merge abandoned work into that successor atomically. Fixed deadlines never move.
4. **Recover.** Start with a 10-second lease, 5-second recovery scan and up to five attempts with capped backoff and jitter. Reclaim expired leases with new tokens. Mark malformed or exhausted work `FAILED` and alert operations.

<details>
<summary>Sequence · Claim, execute and complete a job</summary>

```mermaid
---
config:
  theme: base
  themeVariables:
    actorBkg: "transparent"
    actorBorder: "#64748b"
    actorTextColor: "#172B40"
    signalColor: "#334155"
    signalTextColor: "#172B40"
  sequence:
    mirrorActors: false
---
sequenceDiagram
    box rgb(229,231,235) Jobs
        participant J as JobRunner
    end
    box rgb(219,234,254) Jobs
        participant Q as JobQueue
    end
    box rgb(219,234,254) Dispatch
        participant F as FindRiderJobHandler
        participant W as DispatchSearchUnitOfWork
    end
    J->>J: runOnce(queue: QueueName) : None
    J->>Q: claimDue(queue: QueueName, now: Instant)<br/>: JobClaim[]
    Note over Q: Claim transaction records token and lease, then commits
    Q-->>J: Claimed jobs or empty batch
    loop Each claim, using FindRider as the example
        J->>F: run(claim: JobClaim) : JobOutcome
        F->>W: begin() : None
        Note over F,W: Verify live token before business locks and writes
        Note over F,W: Stage offer or retry and any successor jobs
        Note over Q,W: JobQueue.finish(work: UnitOfWork, claim: JobClaim) : ClaimCheckTBD<br/>Check the lease in this transaction
        alt Live token and lease
            F->>W: commit() : None
            W-->>F: Effects, successors and DONE committed
            F-->>J: Completed
        else Failed guard or write
            F->>W: rollback() : None
            F-->>J: No partial effects
        end
    end
```

</details>

<details>
<summary>Sequence · Reconcile work and recover expired leases</summary>

```mermaid
---
config:
  theme: base
  themeVariables:
    actorBkg: "transparent"
    actorBorder: "#64748b"
    actorTextColor: "#172B40"
    signalColor: "#334155"
    signalTextColor: "#172B40"
  sequence:
    mirrorActors: false
---
sequenceDiagram
    box rgb(229,231,235) Jobs
        participant J as JobRunner
    end
    box rgb(219,234,254) Jobs
        participant Q as JobQueue
    end
    J->>J: recoverExpired(now: Instant) : None
    J->>Q: reconcile(now: Instant) : None
    loop Each missing job or abandoned claim
        Note over Q: Recheck durable facts in a recovery transaction
        alt Valid pending successor
            Note over Q: Merge earliest due time and newest compatible inputs
        else Malformed or exhausted
            Note over Q: Mark FAILED and alert operations
        else Still needed
            Note over Q: Restore eligible work, preserving fixed deadlines
        end
    end
    alt Recovery commits
        Q-->>J: Reconciled work available for fresh claims
    else Storage failure
        Q-->>J: Roll back failed attempt and retry recovery
    end
```

</details>

At startup and during recovery, reconcile missing searches, stale positions, overdue timers, expired offers and missing ETA work against the [recovery scenarios](../requirements/acceptance.md#recovery). Alert on load drift and reconcile against the assignment history. Never repair it by independently resetting the counter.
