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
| `RiderAvailability` · `isOnline(position, now)`, `hasSlot(rider)` | `RiderRules` | Dispatch | Check presence and spare capacity. Sample validation stays local. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Match the authenticated rider to the path. |
| [Dispatch](dispatch.md#public-interfaces-exposed-to-other-modules) | `OfferCloser` | Withdraw an invalid offer and coordinate follow-up work. |

Riders can withdraw an invitation. Only [assignment changes](../database_design.md#assignment-safety) consume or release a slot.

## UML class diagram

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams)

```mermaid
---
config:
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 85
  flowchart:
    nodeSpacing: 24
    rankSpacing: 85
---
classDiagram
    direction TB
    namespace Riders {
        class ReportPositionHandler {
            +handle()
        }
        class RiderAvailability {
            <<interface>>
            +isOnline()
            +hasSlot()
        }
        class RiderRules {
            +acceptSample()
            +isOnline()
            +hasSlot()
        }
        class RiderUnitOfWork {
            <<interface>>
            +lockRider()
            +savePosition()
            +invalidateOffers()
        }
        class SqlRiderUnitOfWork
        class CheckPresenceJobHandler {
            +run()
        }
    }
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
    namespace Dispatch {
        class OfferCloser {
            <<interface>>
            +closeOffer()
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

    HttpRoutes ..> ReportPositionHandler
    RiderRules ..|> RiderAvailability
    ReportPositionHandler --> Authorizer
    ReportPositionHandler --> RiderRules
    ReportPositionHandler --> RiderUnitOfWork
    ReportPositionHandler --> OfferCloser
    SqlRiderUnitOfWork ..|> RiderUnitOfWork
    RiderUnitOfWork --|> UnitOfWork
    JobRunner ..> CheckPresenceJobHandler
    CheckPresenceJobHandler --> RiderRules
    CheckPresenceJobHandler --> RiderUnitOfWork
    CheckPresenceJobHandler --> OfferCloser

    style ReportPositionHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style RiderAvailability fill:#dcfce7,stroke:#16803c,color:#113E25
    style RiderRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style RiderUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlRiderUnitOfWork fill:#e5e7eb,stroke:#64748b,color:#222D3D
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
    H->>P: handle(principal, ping)
    P->>A: authorize(principal, report, relation)
    A-->>P: Rider matches path or denied
    break Denied
        P-->>H: No change
    end
    P->>W: begin()
    P->>W: lockRider(id)
    W-->>P: Previous position, period and affected offers
    P->>R: acceptSample(previous, ping, now)
    R-->>P: Reject, ignore or accept
    alt Invalid, old or known duplicate
        P->>W: rollback()
        P-->>H: Error or unchanged revision
    else Fresh sample
        P->>W: savePosition(position)
        W-->>P: New revision and online period
        opt Lost range or prior online period
            P->>W: invalidateOffers(ids)
            loop Each affected offer once
                P->>O: closeOffer(work, offer, reason)
                O-->>P: Withdrawal and any replacement search staged
            end
        end
        P->>W: schedule(CheckPresence)
        loop Each affected active order
            Note over P,W: Advance affected order revision
            P->>W: schedule(RefreshEta)
            P->>W: schedule(CheckFreshness at both thresholds)
        end
        opt Eligibility improves
            P->>W: schedule(WakeNearby)
        end
        alt Writes and jobs staged
            P->>W: commit()
            P-->>H: Accepted with revision
        else Failed write or scheduling
            P->>W: rollback()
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
    J->>C: run(claim)
    C->>W: begin()
    C->>W: lockRider(id)
    W-->>C: Position, period, offers and deliveries
    break Position data unavailable
        C->>W: rollback()
        C-->>J: Retry without declaring inactivity
    end
    C->>R: isOnline(position, now)
    R-->>C: Presence by receipt time
    alt Revision or period changed
        Note over C,W: Superseded claim, leave rider unchanged
    else Still online
        Note over C,W: No withdrawal before cutoff
    else Same period and at least 60 seconds silent
        C->>W: invalidateOffers(ids)
        loop Each outstanding invitation
            C->>O: closeOffer(work, offer, reason)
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
    H->>P: handle(principal, ping)
    Note over P,W: Authorized ping, inside the position transaction
    P->>W: lockRider(id)
    W-->>P: Previous period and revision
    P->>R: acceptSample(previous, ping, now)
    R-->>P: Sample decision
    alt Accepted after at least 60 seconds
        P->>W: savePosition(position)
        W-->>P: New period and revision
        loop Old offers still open
            P->>O: closeOffer(work, offer, reason)
            O-->>P: Old invitation invalidated
        end
        P->>W: schedule(CheckPresence)
        opt New availability
            P->>W: schedule(WakeNearby)
        end
        Note over P,W: Stage affected tracking jobs as for any accepted ping
        P->>W: commit()
        P-->>H: Accepted, previous offers stay invalid
    else Old or invalid sample
        P->>W: rollback()
        P-->>H: Presence unchanged
    end
```

</details>

## Testing in isolation

Run `CheckPresenceJobHandler` with real `RiderRules`, a fake `RiderUnitOfWork`, a recording `OfferCloser` and a fixed time. At 59 seconds of silence expect no withdrawal. At 60 seconds expect the open offer to close, the active assignment to remain and replacement work to be scheduled. Repeat with a newer position revision and expect the old timer to do nothing. Test `ReportPositionHandler` with a denying `Authorizer` and verify no position changes.
