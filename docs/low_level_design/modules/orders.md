# Orders

[Module overview](../README.md#seven-business-modules) · [API contracts](../contracts.md#route-map) · [Class index](../README.md#class-ownership-index) · [Full UML](../class_diagram.mmd)

## Purpose and responsibilities

Orders validates menu items, prices the purchase and owns fulfillment and history. **Restaurant acceptance starts preparation. Rider acceptance assigns a rider.** An assigned order stays `READY` until pickup.

[Class diagram](#uml-class-diagram) · [Checkout](#place-an-order) · [Pricing](#pricing-and-snapshots) · [Status changes](#change-status) · [Deadlines](#deadlines) · [Cleanup](#terminal-cleanup) · [Order read](#read-an-order)

## Owned classes and interfaces

| Owned types | Responsibility |
| --- | --- |
| `PlaceOrderHandler`, `GetOrderHandler`, `ChangeStatusHandler` | Coordinate checkout, authorized reads and status changes. |
| `PricingRules` | Normalize the basket and calculate the server price from one menu snapshot. |
| `OrderRules` | Decide legal transitions and the active deadline. |
| `OrderEffects` | Apply due expiry, record changes and coordinate terminal cleanup. |
| `CheckPaymentJobHandler`, `CheckRestaurantJobHandler` | Recheck the relevant [deadline](#deadlines) when a timer runs. |
| `OrderUnitOfWork` | Read the menu, save [orders and lines](../database_design.md#orders), record events and schedule work together. |
| `SqlOrderUnitOfWork` | Implement the write interface on the current transaction. |
| `OrderExpiry`, `OrderChangeRecorder` | [Public interfaces](#public-interfaces-exposed-to-other-modules) used by other modules. |

## Public interfaces exposed to other modules

| Interface and operation | Implemented by | Used by | Purpose |
| --- | --- | --- | --- |
| `OrderExpiry` · `expireIfDue(work, facts, now)` | `OrderEffects` | Payments | Apply a due cancellation during payment processing. |
| `OrderChangeRecorder` · `recordChange(work, event)` | `OrderEffects` | Dispatch | Record a wait alert without exposing cancellation. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Check access to the order. |
| [Tracking](tracking.md#public-interfaces-exposed-to-other-modules) | `OrderSnapshotReader` | Read one authorized view, including tracking visibility. |
| [Dispatch](dispatch.md#public-interfaces-exposed-to-other-modules) | `OfferCloser`, `AssignmentReleaser` | Close an invitation or release an occupied slot. |
| [Payments](payments.md#public-interfaces-exposed-to-other-modules) | `PaymentReviewWriter` | Request a review for the applied receipt on paid cancellation. |

When the restaurant marks an order ready, Orders schedules a [search job](../transactions.md#finding-a-rider). The worker invokes the search handler after commit.

## UML class diagram

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams)

```mermaid
---
config:
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 165
  flowchart:
    nodeSpacing: 24
    rankSpacing: 165
---
classDiagram
    direction TB
    namespace Orders {
        class PlaceOrderHandler {
            +handle()
        }
        class ChangeStatusHandler {
            +handle()
        }
        class GetOrderHandler {
            +handle()
        }
        class PricingRules {
            +normalizeLines()
            +quote()
        }
        class OrderRules {
            +transition()
            +pendingDeadline()
            +dueReason()
        }
        class OrderExpiry {
            <<interface>>
            +expireIfDue()
        }
        class OrderChangeRecorder {
            <<interface>>
            +recordChange()
        }
        class OrderEffects {
            +expireIfDue()
            +closeOrder()
            +recordChange()
        }
        class OrderUnitOfWork {
            <<interface>>
            +findByKey()
            +menuSnapshot()
            +lockOrder()
            +save()
            +applyTransition()
            +recordChange()
        }
        class SqlOrderUnitOfWork
        class CheckPaymentJobHandler {
            +run()
        }
        class CheckRestaurantJobHandler {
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
        class AssignmentReleaser {
            <<interface>>
            +release()
        }
    }
    namespace Payments {
        class PaymentReviewWriter {
            <<interface>>
            +ensureReview()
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
    namespace Tracking {
        class OrderSnapshotReader {
            <<interface>>
            +readSnapshot()
        }
    }

    HttpRoutes ..> PlaceOrderHandler
    HttpRoutes ..> ChangeStatusHandler
    HttpRoutes ..> GetOrderHandler
    OrderEffects ..|> OrderExpiry
    OrderEffects ..|> OrderChangeRecorder
    PlaceOrderHandler --> OrderUnitOfWork
    PlaceOrderHandler --> PricingRules
    PlaceOrderHandler --> OrderRules
    PlaceOrderHandler --> Authorizer
    ChangeStatusHandler --> Authorizer
    ChangeStatusHandler --> OrderRules
    ChangeStatusHandler --> OrderEffects
    ChangeStatusHandler --> OrderUnitOfWork
    OrderEffects --> OrderRules
    OrderEffects --> OrderUnitOfWork
    OrderEffects --> OfferCloser
    OrderEffects --> AssignmentReleaser
    OrderEffects --> PaymentReviewWriter
    SqlOrderUnitOfWork ..|> OrderUnitOfWork
    OrderUnitOfWork --|> UnitOfWork
    GetOrderHandler --> OrderSnapshotReader
    GetOrderHandler --> Authorizer
    JobRunner ..> CheckPaymentJobHandler
    JobRunner ..> CheckRestaurantJobHandler
    CheckPaymentJobHandler --> OrderEffects
    CheckPaymentJobHandler --> OrderUnitOfWork
    CheckRestaurantJobHandler --> OrderEffects
    CheckRestaurantJobHandler --> OrderUnitOfWork

    style PlaceOrderHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style ChangeStatusHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style GetOrderHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style PricingRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderExpiry fill:#dcfce7,stroke:#16803c,color:#113E25
    style OrderChangeRecorder fill:#dcfce7,stroke:#16803c,color:#113E25
    style OrderEffects fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlOrderUnitOfWork fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style CheckPaymentJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style CheckRestaurantJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style Authorizer fill:#ffedd5,stroke:#c25b0c,color:#582902
    style OfferCloser fill:#ffedd5,stroke:#c25b0c,color:#582902
    style AssignmentReleaser fill:#ffedd5,stroke:#c25b0c,color:#582902
    style PaymentReviewWriter fill:#ffedd5,stroke:#c25b0c,color:#582902
    style UnitOfWork fill:#ffedd5,stroke:#c25b0c,color:#582902
    style JobRunner fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style OrderSnapshotReader fill:#ffedd5,stroke:#c25b0c,color:#582902
```

## Use-case walkthroughs

### Place an order

The [request fingerprint](../contracts.md#creating-an-order) uses normalized quantities, restaurant and destination. Check it **before** reading current prices. For [order 101](../../requirements/acceptance.md#order-101), Maya's retry with `lunch-42` returns the original 1,250 even after a menu change. A new key uses the current menu.

#### Pricing and snapshots

| Decision | Owner | Result |
| --- | --- | --- |
| Validate the basket | `PricingRules` | Reject the entire basket if any item is missing, unavailable or belongs to another restaurant. Require positive integer quantities within bounds. |
| Calculate the total | `PricingRules` | Use only server menu prices. Multiply each nonnegative unit price by its normalized quantity and sum in integer minor units. Reject overflow and nonpositive totals. Return priced lines and total. |
| Preserve the purchase | `PlaceOrderHandler` through `OrderUnitOfWork` | Save the pickup, destination, currency and total with the [item names, unit prices and quantities](../database_design.md#order_items). Payment checks the saved total. Reads never reprice a purchase. |

### Change status

All status requests use this path. The [lock order](../transactions.md#lock-order) protects concurrent pickup and cancellation. Recheck access and the exact replay identity after waiting. Reject skipped stages, reversals and attempts to reopen a closed order.

For [order 101](../../requirements/acceptance.md#order-101), readiness at 11:59:59 makes the [rider search](dispatch.md#find-a-rider) and [wait check](dispatch.md#flag-a-dispatch-wait) eligible at their respective due times. Neither runs inside the request.

#### Other transitions

A customer may cancel while placed. A restaurant can decline a paid order or cancel during preparation if unable to fulfill it. An admin needs a reason and cannot cancel after pickup. A failed handoff leaves custody and capacity unchanged.

#### Deadlines

`pendingDeadline` selects the unpaid cutoff, restaurant cutoff or no deadline. `dueReason` compares that cutoff with service time. The [commit crossing the cutoff](../../README.md#unresolved-conflicts) remains open. [Payments](payments.md#apply-a-payment) calls the same effect through `OrderExpiry`.

#### Terminal cleanup

`OrderEffects.closeOrder` runs inside the [initiator's transaction](../transactions.md#shared-transaction). [Dispatch](dispatch.md#close-an-offer-or-release-a-slot) owns invitations and assignments. [Payments](payments.md#review-a-receipt) owns receipt reviews. A failure at any step rolls back the whole transition.

### Read an order

[Identity](identity.md#read-a-customers-order) verifies access. [Tracking](tracking.md#follow-an-order) and [Support](support.md#answer-a-question) use the same reader so they agree on visibility at a given observation time.

## Testing in isolation

- **Pricing.** Exercise the real `PricingRules` with an in-memory menu. Two lines of the same item with quantities one and two at 1,250 must produce one line of three and a total of 3,750. Try a mixed restaurant, unavailable item, invalid quantity, overflow and a zero total. Each must fail the whole quote.
- **Checkout.** Use the real pricing and order rules with an allowing `Authorizer` and fake `OrderUnitOfWork`. Reject client-supplied prices at the [request boundary](../contracts.md#request-boundary). Check the saved snapshots. For a matching replay, make the fake fail if it reads the menu, saves again or queues a second timer.
- **Closure.** Run `ChangeStatusHandler` with real `OrderEffects` and recording doubles for the three cleanup interfaces. Cancel a paid, assigned order before pickup as an admin with a reason. Expect one release, one review and no offer closure. If the review fails, neither cancellation nor release commits.
- **Read.** Stub `OrderSnapshotReader` and deny the caller through `Authorizer`. No order details may be returned.
