# Dispatch

[Module overview](../README.md#seven-business-modules) · [Offer routes](../contracts.md#route-map) · [Class index](../README.md#class-ownership-index) · [Full UML](../class_diagram.mmd)

## Purpose and responsibilities

Dispatch connects ready orders to eligible riders. **An offer reserves no capacity. An accepted assignment consumes one slot.** Workers handle search and expiry. Riders list and accept offers over HTTP.

[Class diagram](#uml-class-diagram) · [Search](#find-a-rider) · [List](#list-offers) · [Accept](#accept-an-offer) · [Close or release](#close-an-offer-or-release-a-slot) · [Expiry](#expire-an-unanswered-offer) · [Wake-up](#wake-nearby-searches) · [Wait alert](#flag-a-dispatch-wait)

## Owned classes and interfaces

| Owned types | Responsibility |
| --- | --- |
| `FindRiderJobHandler`, `WakeNearbyJobHandler` | Search for a candidate and bring waiting searches forward when supply changes. |
| `ExpireOfferJobHandler`, `CheckDispatchWaitJobHandler` | Close an unanswered offer or record a prolonged dispatch wait. |
| `ListOffersHandler`, `AcceptOfferHandler` | List actionable personal offers and decide an acceptance request. |
| `OfferRules`, `OfferEffects` | Evaluate eligibility and acceptance, then coordinate closure or release. |
| `OfferReader`, `DispatchSearchUnitOfWork` | Read actionable offers, rank candidates and issue or retry a search. |
| `OfferAcceptanceUnitOfWork` | Protect the rider and order together during [acceptance](../transactions.md#accepting-an-offer). |
| `SqlDispatchRepository` | Implement both the offer reader and the search unit of work. |
| `SqlOfferAcceptanceUnitOfWork` | Persist an acceptance or its required cleanup. |
| `OfferCloser`, `AssignmentReleaser` | [Public interfaces](#public-interfaces-exposed-to-other-modules) used by other modules. |

## Public interfaces exposed to other modules

| Interface and operation | Implemented by | Used by | Purpose |
| --- | --- | --- | --- |
| `OfferCloser` · [`closeOffer`](#uml-class-diagram) | `OfferEffects` | Orders and Riders | Close an invitation without releasing capacity. |
| `AssignmentReleaser` · [`release`](#uml-class-diagram) | `OfferEffects` | Orders | End an assignment and return one occupied slot. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Verify the rider before listing offers or accepting one. |
| [Riders](riders.md#public-interfaces-exposed-to-other-modules) | `RiderAvailability` | Check online presence and capacity during search, wake-up and acceptance. |
| [Orders](orders.md#public-interfaces-exposed-to-other-modules) | `OrderChangeRecorder` | Record a prolonged wait while the search continues. |

## UML class diagram

An `Implemented by: Module.ClassName` note replaces a class box when this view only uses the interface.

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams) · [Signature types](../README.md#method-signatures)

```mermaid
---
config:
  htmlLabels: false
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 86
  flowchart:
    wrappingWidth: 480
    nodeSpacing: 24
    rankSpacing: 86
---
classDiagram
    direction LR
    namespace Http {
        class HttpRoutes {
            +dispatch(request: HttpRequest) HttpResponse
            +stream(request: HttpRequest) EventStream
        }
    }
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize(principal: Principal, action: Action, relation: Relation) Boolean
        }
    }
    namespace Riders {
        class RiderAvailability {
            <<interface>>
            +isOnline(position: Position?, now: Instant) Boolean
            +hasSlot(rider: Rider) Boolean
        }
    }
    namespace Jobs {
        class UnitOfWork {
            <<interface>>
            +schedule(job: Job) None
            +begin() None
            +commit() None
            +rollback() None
        }
        class JobRunner {
            +runOnce(queue: QueueName) None
            +recoverExpired(now: Instant) None
        }
    }
    namespace Orders {
        class OrderChangeRecorder {
            <<interface>>
            +recordChange(work: UnitOfWork, event: OrderEvent) None
        }
    }
    namespace Dispatch {
        class ListOffersHandler {
            +handle(principal: Principal, riderId: Int64) OfferSummary[]
        }
        class AcceptOfferHandler {
            +handle(principal: Principal, command: AcceptOfferCommand) AssignmentReceipt
        }
        class OfferRules {
            +eligible(facts: OfferFacts, now: Instant) Boolean
            +decide(facts: OfferFacts, now: Instant) OfferDecision
        }
        class OfferCloser {
            <<interface>>
            +closeOffer(work: UnitOfWork, offer: Offer, reason: OfferCloseReason?) None
        }
        class AssignmentReleaser {
            <<interface>>
            +release(work: UnitOfWork, assignment: Assignment, reason: ClosureReason) None
        }
        class OfferEffects {
            +closeOffer(work: UnitOfWork, offer: Offer, reason: OfferCloseReason?) None
            +release(work: UnitOfWork, assignment: Assignment, reason: ClosureReason) None
        }
        class OfferReader {
            <<interface>>
            +currentOffers(riderId: Int64, now: Instant) OfferFacts[]
        }
        class DispatchSearchUnitOfWork {
            <<interface>>
            +rankNearby(pickup: GeoPoint, radius: Distance) RankedCandidate[]
            +lockCandidate(orderId: Int64, riderId: Int64) OfferFacts
            +issue(offer: Offer) None
            +retryAt(orderId: Int64, dueAt: Instant) None
        }
        class OfferAcceptanceUnitOfWork {
            <<interface>>
            +lockScope(command: AcceptOfferCommand) OfferFacts
            +now() Instant
            +acceptIfLive(facts: OfferFacts, grant: OfferGrant) AcceptanceOutcome
            +closeAndRetry(facts: OfferFacts, reason: OfferCloseReason) None
            +schedule(job: Job) None
        }
        class FindRiderJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
        class WakeNearbyJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
        class ExpireOfferJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
        class CheckDispatchWaitJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
    }

    HttpRoutes ..> ListOffersHandler
    HttpRoutes ..> AcceptOfferHandler
    OfferEffects ..|> OfferCloser
    OfferEffects ..|> AssignmentReleaser
    ListOffersHandler --> OfferReader
    ListOffersHandler --> OfferRules
    ListOffersHandler --> Authorizer
    AcceptOfferHandler --> OfferAcceptanceUnitOfWork
    AcceptOfferHandler --> OfferRules
    AcceptOfferHandler --> Authorizer
    OfferRules --> RiderAvailability
    OfferAcceptanceUnitOfWork --|> UnitOfWork
    DispatchSearchUnitOfWork --|> UnitOfWork
    JobRunner ..> FindRiderJobHandler
    JobRunner ..> WakeNearbyJobHandler
    JobRunner ..> ExpireOfferJobHandler
    JobRunner ..> CheckDispatchWaitJobHandler
    FindRiderJobHandler --> DispatchSearchUnitOfWork
    FindRiderJobHandler --> OfferRules
    WakeNearbyJobHandler --> DispatchSearchUnitOfWork
    WakeNearbyJobHandler --> RiderAvailability
    ExpireOfferJobHandler --> OfferEffects
    ExpireOfferJobHandler --> DispatchSearchUnitOfWork
    CheckDispatchWaitJobHandler --> DispatchSearchUnitOfWork
    CheckDispatchWaitJobHandler --> OrderChangeRecorder

    note for Authorizer "Authorizer<br/>Implemented by: Identity.AccessRules"
    note for RiderAvailability "RiderAvailability<br/>Implemented by: Riders.RiderRules"
    note for OrderChangeRecorder "OrderChangeRecorder<br/>Implemented by: Orders.OrderEffects"
    note for OfferReader "OfferReader<br/>Implemented by: Dispatch.SqlDispatchRepository"
    note for DispatchSearchUnitOfWork "DispatchSearchUnitOfWork<br/>Implemented by: Dispatch.SqlDispatchRepository"
    note for OfferAcceptanceUnitOfWork "OfferAcceptanceUnitOfWork<br/>Implemented by: Dispatch.SqlOfferAcceptanceUnitOfWork"

    style ListOffersHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style AcceptOfferHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OfferRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OfferCloser fill:#dcfce7,stroke:#16803c,color:#113E25
    style AssignmentReleaser fill:#dcfce7,stroke:#16803c,color:#113E25
    style OfferEffects fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OfferReader fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DispatchSearchUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OfferAcceptanceUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style FindRiderJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style WakeNearbyJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style ExpireOfferJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style CheckDispatchWaitJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style Authorizer fill:#ffedd5,stroke:#c25b0c,color:#582902
    style RiderAvailability fill:#ffedd5,stroke:#c25b0c,color:#582902
    style UnitOfWork fill:#ffedd5,stroke:#c25b0c,color:#582902
    style JobRunner fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style OrderChangeRecorder fill:#ffedd5,stroke:#c25b0c,color:#582902
```

## Use-case walkthroughs

### Find a rider

[Orders](orders.md#change-status) queues `FindRider` on readiness. Search from the frozen pickup. [Rank eligible riders](../transactions.md#finding-a-rider) by distance and rider ID. A query failure cannot establish a shortage.

<details>
<summary>Sequence · Rank, recheck and issue an offer</summary>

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
    box rgb(219,234,254) Dispatch
        participant F as FindRiderJobHandler
        participant W as DispatchSearchUnitOfWork
        participant R as OfferRules
    end
    box rgb(255,237,213) Riders
        participant A as RiderAvailability
    end
    J->>F: run(claim: JobClaim) : JobOutcome
    F->>W: begin() : None
    Note over F,W: Guard readiness, round, due time and absence of assignment or live offer
    break Search superseded
        Note over F,W: Commit guarded completion with no change
        F-->>J: Complete without an offer
    end
    F->>W: rankNearby(pickup: GeoPoint, radius: Distance)<br/>: RankedCandidate[]
    W-->>F: Ordered candidates, empty or failed
    break Invalid pickup or failed lookup
        F->>W: rollback() : None
        F-->>J: Report failure, no shortage recorded
    end
    loop Candidates in rank order until a valid winner
        F->>R: eligible(facts: OfferFacts, now: Instant)<br/>: Boolean
        R->>A: isOnline(position: Position?, now: Instant)<br/>: Boolean
        A-->>R: Whether online
        R->>A: hasSlot(rider: Rider) : Boolean
        A-->>R: Whether a slot is free
        R-->>F: Eligibility including range, round and cooldown
        opt Eligible
            F->>W: lockCandidate(orderId: Int64, riderId: Int64)<br/>: OfferFacts
            W-->>F: Current order and candidate rank
            F->>R: eligible(facts: OfferFacts, now: Instant)<br/>: Boolean
            R-->>F: Rechecked decision
        end
    end
    break Winner or required lock set changed
        F->>W: rollback() : None
        F-->>J: Restart selection
    end
    alt Same eligible winner and order still waiting
        F->>W: issue(offer: Offer) : None
        W-->>F: Offer staged, no slot reserved
        F->>W: schedule(job: Job) : None<br/>job = ExpireOffer
    else Confirmed empty under order lock
        F->>W: retryAt(orderId: Int64, dueAt: Instant) : None
        Note over F,W: New round in five seconds unless supply returns sooner
    else Another worker issued an offer
        Note over F,W: No duplicate
    end
    Note over F,W: Commit result and job completion together
    F-->>J: Search outcome
```

</details>

### List offers

The rider sees only the offer and order IDs. Polling cannot reserve a slot, reset the deadline or reveal pickup and drop-off details.

<details>
<summary>Sequence · Read actionable personal offers</summary>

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
        participant L as ListOffersHandler
        participant W as OfferReader
        participant R as OfferRules
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    H->>L: handle(principal: Principal, riderId: Int64)<br/>: OfferSummary[]
    L->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = list
    A-->>L: Path matches rider or denied
    alt Denied
        L-->>H: No disclosure
    else Authorized read
        L->>W: currentOffers(riderId: Int64, now: Instant)<br/>: OfferFacts[]
        W-->>L: Personal offers and current facts
        loop Each offer
            L->>R: eligible(facts: OfferFacts, now: Instant)<br/>: Boolean
            R-->>L: Still actionable or exclude
        end
        L-->>H: Offer and order ID pairs, possibly empty
    end
```

</details>

### Accept an offer

For [order 101](../../requirements/acceptance.md#order-101), Sam's offer 31 expires. Jo accepts offer 32 at 12:01:00, a second before its cutoff. [Competing acceptances](../transactions.md#accepting-an-offer) serialize on the rider.

<details>
<summary>Sequence · Grant, replay or refuse an acceptance</summary>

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
        participant C as AcceptOfferHandler
        participant W as OfferAcceptanceUnitOfWork
        participant R as OfferRules
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    H->>C: handle(principal: Principal,<br/>command: AcceptOfferCommand)<br/>: AssignmentReceipt
    C->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = accept, relation = path
    A-->>C: Path matches or denied
    break Rider mismatch
        C-->>H: No access
    end
    C->>W: begin() : None
    C->>W: lockScope(command: AcceptOfferCommand)<br/>: OfferFacts
    W-->>C: Rider, position, orders and offers
    C->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = accept
    A-->>C: Path and recipient decision
    break Wrong recipient or out of scope
        C->>W: rollback() : None
        C-->>H: No replay or cleanup
    end
    C->>W: now() : Instant
    W-->>C: Service time after lock wait
    C->>R: decide(facts: OfferFacts, now: Instant)<br/>: OfferDecision
    R-->>C: Replay, refusal or grant
    alt Previous success for this rider
        C->>W: rollback() : None
        C-->>H: Original receipt even after closure
    else Closed or superseded ID
        C->>W: rollback() : None
        C-->>H: Conflict, leave replacement untouched
    else Expired or ineligible open offer
        C->>W: closeAndRetry(facts: OfferFacts,<br/>reason: OfferCloseReason) : None
        W-->>C: Closure and any required search staged
        C->>W: commit() : None
        C-->>H: 409 after cleanup
    else Candidate for grant
        C->>W: acceptIfLive(facts: OfferFacts,<br/>grant: OfferGrant) : AcceptanceOutcome
        W-->>C: Assignment staged or deadline crossed
        alt Still live at write
            Note over C,W: Consume one slot. If full, withdraw and requeue competing offers.
            C->>W: schedule(job: Job) : None<br/>job = RefreshEta
            C->>W: schedule(job: Job) : None<br/>job = CheckFreshness at both thresholds
            C->>W: commit() : None
            C-->>H: Assignment receipt, order still READY
        else Cutoff crossed
            C->>W: closeAndRetry(facts: OfferFacts,<br/>reason: OfferCloseReason) : None
            C->>W: commit() : None
            C-->>H: 409, no assignment
        end
    end
```

</details>

[Tracking](tracking.md#refresh-the-eta) applies already-crossed freshness thresholds immediately. A failed transaction grants no capacity and publishes no jobs.

### Close an offer or release a slot

These two operations share the [caller's transaction](../transactions.md#shared-transaction). Only an active assignment consumes capacity. The existing design leaves the [persistence binding](../README.md#uml-details-to-confirm) open.

<details>
<summary>Sequence · Withdraw an invitation</summary>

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
    box rgb(255,237,213) Riders
        participant P as ReportPositionHandler
        participant C as CheckPresenceJobHandler
    end
    box rgb(255,237,213) Orders
        participant E as OrderEffects
    end
    box rgb(220,252,231) Dispatch
        participant O as OfferCloser
    end
    Note over P,O: Existing transaction, same work throughout
    alt Lost range or new online period
        P->>O: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None
        O-->>P: Withdrawal and any needed search staged
    else Rider went offline
        C->>O: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None
        O-->>C: Withdrawal and any needed search staged
    else Order closed
        E->>O: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None<br/>reason = order closed
        O-->>E: Closed without requeue
    end
    Note over P,O: OfferEffects touches only this open offer. No slot change.
    Note over P,O: Failure rolls back the caller's changes too
```

</details>

<details>
<summary>Sequence · End an assignment and return its slot</summary>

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
    box rgb(255,237,213) Orders
        participant E as OrderEffects
    end
    box rgb(220,252,231) Dispatch
        participant A as AssignmentReleaser
    end
    Note over E,A: Inside delivery or pre-pickup cancellation
    E->>A: release(work: UnitOfWork,<br/>assignment: Assignment, reason: ClosureReason)<br/>: None<br/>reason = DELIVERED or CANCELLED
    alt Active assignment
        Note over A: OfferEffects ends assignment. Load trigger returns one slot.
        Note over A: Stage WakeNearby with the release
        A-->>E: Release staged
    else Already ended
        A-->>E: No second decrement
    end
    Note over E,A: Caller commits or rolls back the entire closure
```

</details>

### Expire an unanswered offer

The 30-second expiry belongs to the exact offer ID. After expiry the same rider must wait at least another 30 seconds for this order. A different eligible rider can receive an offer immediately.

<details>
<summary>Sequence · Expire only the claimed offer</summary>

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
    box rgb(219,234,254) Dispatch
        participant X as ExpireOfferJobHandler
        participant W as DispatchSearchUnitOfWork
        participant E as OfferEffects
    end
    J->>X: run(claim: JobClaim) : JobOutcome
    X->>W: begin() : None
    Note over X,W: Recheck the locked offer ID, status and expiry
    alt Already closed or replaced
        Note over X,W: Leave any new offer untouched
    else Early
        X->>W: schedule(job: Job) : None<br/>job = ExpireOffer at original expiry
    else Still open at cutoff
        X->>E: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None
        E-->>X: Expiry staged
        opt Order still READY and unassigned
            X->>W: schedule(job: Job) : None<br/>job = FindRider
        end
    end
    Note over X,W: Commit with job completion or roll back on failure
    X-->>J: Expiry outcome
```

</details>

### Wake nearby searches

A new eligible rider or freed slot can bring the [next search](#find-a-rider) forward. Selection still rechecks eligibility.

<details>
<summary>Sequence · Respond to new rider availability</summary>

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
    box rgb(219,234,254) Dispatch
        participant N as WakeNearbyJobHandler
        participant W as DispatchSearchUnitOfWork
    end
    box rgb(255,237,213) Riders
        participant A as RiderAvailability
    end
    J->>N: run(claim: JobClaim) : JobOutcome
    N->>W: begin() : None
    Note over N,W: Recheck the rider and latest position
    N->>A: isOnline(position: Position?, now: Instant)<br/>: Boolean
    A-->>N: Whether online
    N->>A: hasSlot(rider: Rider) : Boolean
    A-->>N: Whether a slot is free
    alt Eligible
        loop Nearby waiting orders in small batches, oldest first
            N->>W: retryAt(orderId: Int64, dueAt: Instant) : None
            W-->>N: Earlier search staged or already due
        end
    else Unavailable or full
        Note over N,W: No acceleration
    end
    Note over N,W: Commit with completion. Failed lookup rolls back for retry.
    N-->>J: Wake-up outcome
```

</details>

### Flag a dispatch wait

At two minutes, record one alert for a continuing wait. The alert never stops the search.

<details>
<summary>Sequence · Record a prolonged wait</summary>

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
    box rgb(219,234,254) Dispatch
        participant C as CheckDispatchWaitJobHandler
        participant W as DispatchSearchUnitOfWork
    end
    box rgb(255,237,213) Orders
        participant O as OrderChangeRecorder
    end
    J->>C: run(claim: JobClaim) : JobOutcome
    C->>W: begin() : None
    Note over C,W: Check readiness time, assignment and prior alert under lock
    alt Still waiting at two minutes and no prior alert
        C->>O: recordChange(work: UnitOfWork,<br/>event: OrderEvent) : None
        O-->>C: Alert and revision staged
        C->>W: schedule(job: Job) : None<br/>job = AssessDelay
    else Already assigned, closed or flagged
        Note over C,W: No duplicate alert
    end
    alt Live completion guard
        Note over C,W: Commit alert, successors and job completion together
        C-->>J: Completed
    else Lost claim
        C->>W: rollback() : None
        C-->>J: No visible alert
    end
```

</details>

## Testing in isolation

Use real `OfferRules` with a stub `RiderAvailability` that reports an online rider with a free slot. Inject that rule, an allowing `Authorizer` and a fake `OfferAcceptanceUnitOfWork` into `AcceptOfferHandler`. Set `now()` exactly to the expiry instant. Expect closure and retry for that offer, no assignment and no slot consumption. Repeat one instant earlier to exercise the grant. Verify the actual [last-slot race](../transactions.md#accepting-an-offer) separately with independent connections.
