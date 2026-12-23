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
| `OfferCloser` · `closeOffer(work, offer, reason)` | `OfferEffects` | Orders and Riders | Close an invitation without releasing capacity. |
| `AssignmentReleaser` · `release(work, assignment, reason)` | `OfferEffects` | Orders | End an assignment and return one occupied slot. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Verify the rider before listing offers or accepting one. |
| [Riders](riders.md#public-interfaces-exposed-to-other-modules) | `RiderAvailability` | Check online presence and capacity during search, wake-up and acceptance. |
| [Orders](orders.md#public-interfaces-exposed-to-other-modules) | `OrderChangeRecorder` | Record a prolonged wait while the search continues. |

## UML class diagram

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams)

```mermaid
---
config:
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 190
  flowchart:
    nodeSpacing: 24
    rankSpacing: 190
---
classDiagram
    direction TB
    namespace Http {
        class HttpRoutes {
            +dispatch()
            +stream()
        }
    }
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize()
        }
    }
    namespace Riders {
        class RiderAvailability {
            <<interface>>
            +isOnline()
            +hasSlot()
        }
    }
    namespace Jobs {
        class UnitOfWork {
            <<interface>>
            +schedule()
            +begin()
            +commit()
            +rollback()
        }
        class JobRunner {
            +runOnce()
            +recoverExpired()
        }
    }
    namespace Orders {
        class OrderChangeRecorder {
            <<interface>>
            +recordChange()
        }
    }
    namespace Dispatch {
        class ListOffersHandler {
            +handle()
        }
        class AcceptOfferHandler {
            +handle()
        }
        class OfferRules {
            +eligible()
            +decide()
        }
        class OfferCloser {
            <<interface>>
            +closeOffer()
        }
        class AssignmentReleaser {
            <<interface>>
            +release()
        }
        class OfferEffects {
            +closeOffer()
            +release()
        }
        class OfferReader {
            <<interface>>
            +currentOffers()
        }
        class DispatchSearchUnitOfWork {
            <<interface>>
            +rankNearby()
            +lockCandidate()
            +issue()
            +retryAt()
        }
        class SqlDispatchRepository
        class OfferAcceptanceUnitOfWork {
            <<interface>>
            +lockScope()
            +now()
            +acceptIfLive()
            +closeAndRetry()
            +schedule()
        }
        class SqlOfferAcceptanceUnitOfWork
        class FindRiderJobHandler {
            +run()
        }
        class WakeNearbyJobHandler {
            +run()
        }
        class ExpireOfferJobHandler {
            +run()
        }
        class CheckDispatchWaitJobHandler {
            +run()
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
    SqlOfferAcceptanceUnitOfWork ..|> OfferAcceptanceUnitOfWork
    OfferAcceptanceUnitOfWork --|> UnitOfWork
    SqlDispatchRepository ..|> OfferReader
    SqlDispatchRepository ..|> DispatchSearchUnitOfWork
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

    style ListOffersHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style AcceptOfferHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OfferRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OfferCloser fill:#dcfce7,stroke:#16803c,color:#113E25
    style AssignmentReleaser fill:#dcfce7,stroke:#16803c,color:#113E25
    style OfferEffects fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OfferReader fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DispatchSearchUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlDispatchRepository fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style OfferAcceptanceUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlOfferAcceptanceUnitOfWork fill:#e5e7eb,stroke:#64748b,color:#222D3D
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
    J->>F: run(claim)
    F->>W: begin()
    Note over F,W: Guard readiness, round, due time and absence of assignment or live offer
    break Search superseded
        Note over F,W: Commit guarded completion with no change
        F-->>J: Complete without an offer
    end
    F->>W: rankNearby(pickup, radius)
    W-->>F: Ordered candidates, empty or failed
    break Invalid pickup or failed lookup
        F->>W: rollback()
        F-->>J: Report failure, no shortage recorded
    end
    loop Candidates in rank order until a valid winner
        F->>R: eligible(facts, now)
        R->>A: isOnline(position, now)
        A-->>R: Presence
        R->>A: hasSlot(rider)
        A-->>R: Capacity
        R-->>F: Eligibility including range, round and cooldown
        opt Eligible
            F->>W: lockCandidate(orderId, riderId)
            W-->>F: Current order and candidate rank
            F->>R: eligible(facts, now)
            R-->>F: Rechecked decision
        end
    end
    break Winner or required lock set changed
        F->>W: rollback()
        F-->>J: Restart selection
    end
    alt Same eligible winner and order still waiting
        F->>W: issue(offer)
        W-->>F: Offer staged, no slot reserved
        F->>W: schedule(ExpireOffer)
    else Confirmed empty under order lock
        F->>W: retryAt(orderId, dueAt)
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
    H->>L: handle(principal, riderId)
    L->>A: authorize(principal, list, relation)
    A-->>L: Path matches rider or denied
    alt Denied
        L-->>H: No disclosure
    else Authorized read
        L->>W: currentOffers(riderId, now)
        W-->>L: Personal offers and current facts
        loop Each offer
            L->>R: eligible(facts, now)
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
    H->>C: handle(principal, command)
    C->>A: authorize(principal, accept, path)
    A-->>C: Path matches or denied
    break Rider mismatch
        C-->>H: No access
    end
    C->>W: begin()
    C->>W: lockScope(command)
    W-->>C: Rider, position, orders and offers
    C->>A: authorize(principal, accept, relation)
    A-->>C: Path and recipient decision
    break Wrong recipient or out of scope
        C->>W: rollback()
        C-->>H: No replay or cleanup
    end
    C->>W: now()
    W-->>C: Service time after lock wait
    C->>R: decide(facts, now)
    R-->>C: Replay, refusal or grant
    alt Previous success for this rider
        C->>W: rollback()
        C-->>H: Original receipt even after closure
    else Closed or superseded ID
        C->>W: rollback()
        C-->>H: Conflict, leave replacement untouched
    else Expired or ineligible open offer
        C->>W: closeAndRetry(facts, reason)
        W-->>C: Closure and any required search staged
        C->>W: commit()
        C-->>H: 409 after cleanup
    else Candidate for grant
        C->>W: acceptIfLive(facts, grant)
        W-->>C: Assignment staged or deadline crossed
        alt Still live at write
            Note over C,W: Consume one slot. If full, withdraw and requeue competing offers.
            C->>W: schedule(RefreshEta)
            C->>W: schedule(CheckFreshness at both thresholds)
            C->>W: commit()
            C-->>H: Assignment receipt, order still READY
        else Cutoff crossed
            C->>W: closeAndRetry(facts, reason)
            C->>W: commit()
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
        P->>O: closeOffer(work, offer, reason)
        O-->>P: Withdrawal and any needed search staged
    else Rider went offline
        C->>O: closeOffer(work, offer, reason)
        O-->>C: Withdrawal and any needed search staged
    else Order closed
        E->>O: closeOffer(work, offer, reason)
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
    E->>A: release(work, assignment, reason)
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
    J->>X: run(claim)
    X->>W: begin()
    Note over X,W: Recheck the locked offer ID, status and expiry
    alt Already closed or replaced
        Note over X,W: Leave any new offer untouched
    else Early
        X->>W: schedule(ExpireOffer at original expiry)
    else Still open at cutoff
        X->>E: closeOffer(work, offer, reason)
        E-->>X: Expiry staged
        opt Order still READY and unassigned
            X->>W: schedule(FindRider)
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
    J->>N: run(claim)
    N->>W: begin()
    Note over N,W: Recheck the rider and latest position
    N->>A: isOnline(position, now)
    A-->>N: Presence
    N->>A: hasSlot(rider)
    A-->>N: Spare capacity
    alt Eligible
        loop Nearby waiting orders in small batches, oldest first
            N->>W: retryAt(orderId, dueAt)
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
    J->>C: run(claim)
    C->>W: begin()
    Note over C,W: Check readiness time, assignment and prior alert under lock
    alt Still waiting at two minutes and no prior alert
        C->>O: recordChange(work, event)
        O-->>C: Alert and revision staged
        C->>W: schedule(AssessDelay)
    else Already assigned, closed or flagged
        Note over C,W: No duplicate alert
    end
    alt Live completion guard
        Note over C,W: Commit alert, successors and job completion together
        C-->>J: Completed
    else Lost claim
        C->>W: rollback()
        C-->>J: No visible alert
    end
```

</details>

## Testing in isolation

Use real `OfferRules` with a stub `RiderAvailability` that reports an online rider with a free slot. Inject that rule, an allowing `Authorizer` and a fake `OfferAcceptanceUnitOfWork` into `AcceptOfferHandler`. Set `now()` exactly to the expiry instant. Expect closure and retry for that offer, no assignment and no slot consumption. Repeat one instant earlier to exercise the grant. Verify the actual [last-slot race](../transactions.md#accepting-an-offer) separately with independent connections.
