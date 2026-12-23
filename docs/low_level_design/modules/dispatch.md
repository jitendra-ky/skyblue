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

### List offers

The rider sees only the offer and order IDs. Polling cannot reserve a slot, reset the deadline or reveal pickup and drop-off details.

### Accept an offer

For [order 101](../../requirements/acceptance.md#order-101), Sam's offer 31 expires. Jo accepts offer 32 at 12:01:00, a second before its cutoff. [Competing acceptances](../transactions.md#accepting-an-offer) serialize on the rider.

[Tracking](tracking.md#refresh-the-eta) applies already-crossed freshness thresholds immediately. A failed transaction grants no capacity and publishes no jobs.

### Close an offer or release a slot

These two operations share the [caller's transaction](../transactions.md#shared-transaction). Only an active assignment consumes capacity. The existing design leaves the [persistence binding](../README.md#uml-details-to-confirm) open.

### Expire an unanswered offer

The 30-second expiry belongs to the exact offer ID. After expiry the same rider must wait at least another 30 seconds for this order. A different eligible rider can receive an offer immediately.

### Wake nearby searches

A new eligible rider or freed slot can bring the [next search](#find-a-rider) forward. Selection still rechecks eligibility.

### Flag a dispatch wait

At two minutes, record one alert for a continuing wait. The alert never stops the search.

## Testing in isolation

Use real `OfferRules` with a stub `RiderAvailability` that reports an online rider with a free slot. Inject that rule, an allowing `Authorizer` and a fake `OfferAcceptanceUnitOfWork` into `AcceptOfferHandler`. Set `now()` exactly to the expiry instant. Expect closure and retry for that offer, no assignment and no slot consumption. Repeat one instant earlier to exercise the grant. Verify the actual [last-slot race](../transactions.md#accepting-an-offer) separately with independent connections.
