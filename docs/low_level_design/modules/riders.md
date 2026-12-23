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

`invalidateOffers` and `closeOffer` coordinate a single withdrawal in the [same transaction](../transactions.md#shared-transaction). [Tracking](tracking.md#refresh-the-eta) and [nearby searches](dispatch.md#wake-nearby-searches) run after commit.

### Lose and regain contact

At 40 seconds of silence Sam receives an offer. After another 20 seconds Sam goes offline with 10 seconds left on the offer. Withdraw it and retain any active delivery. Use receipt time here and observation time for [customer visibility](tracking.md#check-position-freshness).

## Testing in isolation

Run `CheckPresenceJobHandler` with real `RiderRules`, a fake `RiderUnitOfWork`, a recording `OfferCloser` and a fixed time. At 59 seconds of silence expect no withdrawal. At 60 seconds expect the open offer to close, the active assignment to remain and replacement work to be scheduled. Repeat with a newer position revision and expect the old timer to do nothing. Test `ReportPositionHandler` with a denying `Authorizer` and verify no position changes.
