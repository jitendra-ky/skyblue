# Riders

[Module overview](../README.md#seven-business-modules) · [Location contract](../contracts.md#rider-location) · [Class index](../README.md#class-ownership-index) · [Full UML](../class_diagram.mmd)

## Purpose and responsibilities

Riders keeps the latest trustworthy position and answers two separate questions. **Is the rider online? Is there a free slot?** A location update cannot change the rider’s load.

[Class diagram](#uml-class-diagram) · [Ping](#accept-a-position) · [Presence and reconnection](#lose-and-regain-contact)

## Owned classes and interfaces

| Owned types | Responsibility |
| --- | --- |
| `ReportPositionHandler` | Validate a personal ping and coordinate its side effects. |
| `CheckPresenceJobHandler` | Recheck a silence timer against the latest position and online period. |
| `RiderRules` | Accept or reject a sample, evaluate presence and check capacity. |
| `RiderUnitOfWork` | Lock the rider, save the [latest position](../database_design.md#rider_positions) and invalidate affected offers. |
| `SqlRiderUnitOfWork` | Persist these changes and jobs in the current transaction. |
| `RiderAvailability` | [Public interfaces](#public-interfaces-exposed-to-other-modules) used by other modules. |

## Public interfaces exposed to other modules

| Interface and operation | Implemented by | Used by | Purpose |
| --- | --- | --- | --- |
| `RiderAvailability` · [`isOnline`](#uml-class-diagram), [`hasSlot`](#uml-class-diagram) | `RiderRules` | Dispatch | Check presence and spare capacity. Sample validation stays local. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Match the authenticated rider to the path. |
| [Dispatch](dispatch.md#public-interfaces-exposed-to-other-modules) | `OfferCloser` | Withdraw an invalid offer and coordinate follow-up work. |

Riders can withdraw an invitation. Only [assignment changes](../database_design.md#assignment-safety) consume or release a slot.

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
    namespace Riders {
        class ReportPositionHandler {
            +handle(principal: Principal, ping: PositionPing) PositionReceipt
        }
        class RiderAvailability {
            <<interface>>
            +isOnline(position: Position?, now: Instant) Boolean
            +hasSlot(rider: Rider) Boolean
        }
        class RiderRules {
            +acceptSample(previous: Position?, ping: PositionPing, now: Instant) SampleDecision
            +isOnline(position: Position?, now: Instant) Boolean
            +hasSlot(rider: Rider) Boolean
        }
        class RiderUnitOfWork {
            <<interface>>
            +lockRider(id: Int64) RiderFacts
            +savePosition(position: Position) PositionVersion
            +invalidateOffers(ids: Int64[]) None
        }
        class CheckPresenceJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
    }
    namespace Dispatch {
        class OfferCloser {
            <<interface>>
            +closeOffer(work: UnitOfWork, offer: Offer, reason: OfferCloseReason?) None
        }
    }

    HttpRoutes ..> ReportPositionHandler
    RiderRules ..|> RiderAvailability
    ReportPositionHandler --> Authorizer
    ReportPositionHandler --> RiderRules
    ReportPositionHandler --> RiderUnitOfWork
    ReportPositionHandler --> OfferCloser
    RiderUnitOfWork --|> UnitOfWork
    JobRunner ..> CheckPresenceJobHandler
    CheckPresenceJobHandler --> RiderRules
    CheckPresenceJobHandler --> RiderUnitOfWork
    CheckPresenceJobHandler --> OfferCloser

    note for RiderUnitOfWork "RiderUnitOfWork<br/>Implemented by: Riders.SqlRiderUnitOfWork"
    note for Authorizer "Authorizer<br/>Implemented by: Identity.AccessRules"
    note for OfferCloser "OfferCloser<br/>Implemented by: Dispatch.OfferEffects"

    style ReportPositionHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style RiderAvailability fill:#dcfce7,stroke:#16803c,color:#113E25
    style RiderRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style RiderUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style CheckPresenceJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style Authorizer fill:#ffedd5,stroke:#c25b0c,color:#582902
    style OfferCloser fill:#ffedd5,stroke:#c25b0c,color:#582902
    style UnitOfWork fill:#ffedd5,stroke:#c25b0c,color:#582902
    style JobRunner fill:#e5e7eb,stroke:#64748b,color:#222D3D
```

## Use-case walkthroughs

### Accept a position

Apply the [location checks](../contracts.md#rider-location) under the rider lock. A fresh stationary sample can renew presence. A duplicate cannot. After a gap of at least 60 seconds, start a new online period even if a timer is late.

<details>
<summary>Sequence · Accept or ignore a personal ping</summary>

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
    box rgb(219,234,254) Riders
        participant P as ReportPositionHandler
        participant R as RiderRules
        participant W as RiderUnitOfWork
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    box rgb(255,237,213) Dispatch
        participant O as OfferCloser
    end
    H->>P: handle(principal: Principal,<br/>ping: PositionPing) : PositionReceipt
    P->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = report
    A-->>P: Rider matches path or denied
    break Denied
        P-->>H: No change
    end
    P->>W: begin() : None
    P->>W: lockRider(id: Int64) : RiderFacts
    W-->>P: Previous position, period and affected offers
    P->>R: acceptSample(previous: Position?,<br/>ping: PositionPing, now: Instant)<br/>: SampleDecision
    R-->>P: Reject, ignore or accept
    alt Invalid, old or known duplicate
        P->>W: rollback() : None
        P-->>H: Error or unchanged revision
    else Fresh sample
        P->>W: savePosition(position: Position)<br/>: PositionVersion
        W-->>P: New revision and online period
        opt Lost range or prior online period
            P->>W: invalidateOffers(ids: Int64[]) : None
            loop Each affected offer once
                P->>O: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None
                O-->>P: Withdrawal and any replacement search staged
            end
        end
        P->>W: schedule(job: Job) : None<br/>job = CheckPresence
        loop Each affected active order
            Note over P,W: Advance affected order revision
            P->>W: schedule(job: Job) : None<br/>job = RefreshEta
            P->>W: schedule(job: Job) : None<br/>job = CheckFreshness at both thresholds
        end
        opt Eligibility improves
            P->>W: schedule(job: Job) : None<br/>job = WakeNearby
        end
        alt Writes and jobs staged
            P->>W: commit() : None
            P-->>H: Accepted with revision
        else Failed write or scheduling
            P->>W: rollback() : None
            P-->>H: No partial update
        end
    end
```

</details>

`invalidateOffers` and `closeOffer` coordinate a single withdrawal in the [same transaction](../transactions.md#shared-transaction). [Tracking](tracking.md#refresh-the-eta) and [nearby searches](dispatch.md#wake-nearby-searches) run after commit.

### Lose and regain contact

At 40 seconds of silence Sam receives an offer. After another 20 seconds Sam goes offline with 10 seconds left on the offer. Withdraw it and retain any active delivery. Use receipt time here and observation time for [customer visibility](tracking.md#check-position-freshness).

<details>
<summary>Sequence · Recheck the presence timer</summary>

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
    box rgb(219,234,254) Riders
        participant C as CheckPresenceJobHandler
        participant R as RiderRules
        participant W as RiderUnitOfWork
    end
    box rgb(255,237,213) Dispatch
        participant O as OfferCloser
    end
    J->>C: run(claim: JobClaim) : JobOutcome
    C->>W: begin() : None
    C->>W: lockRider(id: Int64) : RiderFacts
    W-->>C: Position, period, offers and deliveries
    break Position data unavailable
        C->>W: rollback() : None
        C-->>J: Retry without declaring inactivity
    end
    C->>R: isOnline(position: Position?, now: Instant)<br/>: Boolean
    R-->>C: Presence by receipt time
    alt Revision or period changed
        Note over C,W: Superseded claim, leave rider unchanged
    else Still online
        Note over C,W: No withdrawal before cutoff
    else Same period and at least 60 seconds silent
        C->>W: invalidateOffers(ids: Int64[]) : None
        loop Each outstanding invitation
            C->>O: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None
            O-->>C: Withdrawal and eligible retry staged
        end
        Note over C,W: Flag affected deliveries and retain assignments
    end
    Note over C,W: Commit with job completion or roll back on failed guard
    C-->>J: Completion outcome
```

</details>

<details>
<summary>Sequence · Resume contact after a gap</summary>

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
    box rgb(219,234,254) Riders
        participant P as ReportPositionHandler
        participant W as RiderUnitOfWork
        participant R as RiderRules
    end
    box rgb(255,237,213) Dispatch
        participant O as OfferCloser
    end
    H->>P: handle(principal: Principal,<br/>ping: PositionPing) : PositionReceipt
    Note over P,W: Authorized ping, inside the position transaction
    P->>W: lockRider(id: Int64) : RiderFacts
    W-->>P: Previous period and revision
    P->>R: acceptSample(previous: Position?,<br/>ping: PositionPing, now: Instant)<br/>: SampleDecision
    R-->>P: Sample decision
    alt Accepted after at least 60 seconds
        P->>W: savePosition(position: Position)<br/>: PositionVersion
        W-->>P: New period and revision
        loop Old offers still open
            P->>O: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None
            O-->>P: Old invitation invalidated
        end
        P->>W: schedule(job: Job) : None<br/>job = CheckPresence
        opt New availability
            P->>W: schedule(job: Job) : None<br/>job = WakeNearby
        end
        Note over P,W: Stage affected tracking jobs as for any accepted ping
        P->>W: commit() : None
        P-->>H: Accepted, previous offers stay invalid
    else Old or invalid sample
        P->>W: rollback() : None
        P-->>H: Presence unchanged
    end
```

</details>

## Testing in isolation

Run `CheckPresenceJobHandler` with real `RiderRules`, a fake `RiderUnitOfWork`, a recording `OfferCloser` and a fixed time. At 59 seconds of silence expect no withdrawal. At 60 seconds expect the open offer to close, the active assignment to remain and replacement work to be scheduled. Repeat with a newer position revision and expect the old timer to do nothing. Test `ReportPositionHandler` with a denying `Authorizer` and verify no position changes.
