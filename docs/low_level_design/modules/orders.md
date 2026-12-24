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
| `OrderExpiry` · [`expireIfDue`](#uml-class-diagram) | `OrderEffects` | Payments | Apply a due cancellation during payment processing. |
| `OrderChangeRecorder` · [`recordChange`](#uml-class-diagram) | `OrderEffects` | Dispatch | Record a wait alert without exposing cancellation. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Check access to the order. |
| [Tracking](tracking.md#public-interfaces-exposed-to-other-modules) | `OrderSnapshotReader` | Read one authorized view, including tracking visibility. |
| [Dispatch](dispatch.md#public-interfaces-exposed-to-other-modules) | `OfferCloser`, `AssignmentReleaser` | Close an invitation or release an occupied slot. |
| [Payments](payments.md#public-interfaces-exposed-to-other-modules) | `PaymentReviewWriter` | Request a review for the applied receipt on paid cancellation. |

When the restaurant marks an order ready, Orders schedules a [search job](../transactions.md#finding-a-rider). The worker invokes the search handler after commit.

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
    namespace Dispatch {
        class OfferCloser {
            <<interface>>
            +closeOffer(work: UnitOfWork, offer: Offer, reason: OfferCloseReason?) None
        }
        class AssignmentReleaser {
            <<interface>>
            +release(work: UnitOfWork, assignment: Assignment, reason: ClosureReason) None
        }
    }
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize(principal: Principal, action: Action, relation: Relation) Boolean
        }
    }
    namespace Payments {
        class PaymentReviewWriter {
            <<interface>>
            +ensureReview(work: UnitOfWork, receipt: PaymentReceipt, reason: ReviewReason) ReviewOutcome
        }
    }
    namespace Tracking {
        class OrderSnapshotReader {
            <<interface>>
            +readSnapshot(principal: Principal, orderId: Int64, asOf: Instant) OrderSnapshot?
        }
    }
    namespace Orders {
        class PlaceOrderHandler {
            +handle(principal: Principal, command: PlaceOrderCommand) PlaceOrderResult
        }
        class ChangeStatusHandler {
            +handle(principal: Principal, command: ChangeStatusCommand) StatusReceipt
        }
        class GetOrderHandler {
            +handle(principal: Principal, orderId: Int64) OrderSnapshot
        }
        class PricingRules {
            +normalizeLines(lines: BasketLine[]) NormalizedLine[]
            +quote(menu: MenuSnapshot, lines: NormalizedLine[]) Quote
        }
        class OrderRules {
            +transition(facts: OrderFacts, target: OrderStatus, principal: Principal, reason: String?, now: Instant) TransitionDecision
            +pendingDeadline(status: OrderStatus, placedAt: Instant, paidAt: Instant?) Instant?
            +dueReason(status: OrderStatus, placedAt: Instant, paidAt: Instant?, now: Instant) ClosureReason?
        }
        class OrderExpiry {
            <<interface>>
            +expireIfDue(work: UnitOfWork, facts: OrderFacts, now: Instant) OrderFacts
        }
        class OrderChangeRecorder {
            <<interface>>
            +recordChange(work: UnitOfWork, event: OrderEvent) None
        }
        class OrderEffects {
            +expireIfDue(work: UnitOfWork, facts: OrderFacts, now: Instant) OrderFacts
            +closeOrder(work: UnitOfWork, facts: OrderFacts, reason: ClosureReason) None
            +recordChange(work: UnitOfWork, event: OrderEvent) None
        }
        class OrderUnitOfWork {
            <<interface>>
            +findByKey(customerId: Int64, key: String) StoredPurchase?
            +menuSnapshot(restaurantId: Int64) MenuSnapshot
            +lockOrder(id: Int64) OrderFacts?
            +save(order: Order, items: OrderItem[]) SaveOutcome
            +applyTransition(decision: TransitionDecision) None
            +recordChange(event: OrderEvent) None
        }
        class CheckPaymentJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
        class CheckRestaurantJobHandler {
            +run(claim: JobClaim) JobOutcome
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
    OrderUnitOfWork --|> UnitOfWork
    GetOrderHandler --> OrderSnapshotReader
    GetOrderHandler --> Authorizer
    JobRunner ..> CheckPaymentJobHandler
    JobRunner ..> CheckRestaurantJobHandler
    CheckPaymentJobHandler --> OrderEffects
    CheckPaymentJobHandler --> OrderUnitOfWork
    CheckRestaurantJobHandler --> OrderEffects
    CheckRestaurantJobHandler --> OrderUnitOfWork

    note for OrderUnitOfWork "OrderUnitOfWork<br/>Implemented by: Orders.SqlOrderUnitOfWork"
    note for Authorizer "Authorizer<br/>Implemented by: Identity.AccessRules"
    note for OfferCloser "OfferCloser<br/>Implemented by: Dispatch.OfferEffects"
    note for AssignmentReleaser "AssignmentReleaser<br/>Implemented by: Dispatch.OfferEffects"
    note for PaymentReviewWriter "PaymentReviewWriter<br/>Implemented by: Payments.PaymentEffects"
    note for OrderSnapshotReader "OrderSnapshotReader<br/>Implemented by: Tracking.SqlOrderSnapshotReader"

    style PlaceOrderHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style ChangeStatusHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style GetOrderHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style PricingRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderExpiry fill:#dcfce7,stroke:#16803c,color:#113E25
    style OrderChangeRecorder fill:#dcfce7,stroke:#16803c,color:#113E25
    style OrderEffects fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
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

<details>
<summary>Sequence · Create or replay a purchase</summary>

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
    box rgb(219,234,254) Orders
        participant P as PlaceOrderHandler
        participant R as PricingRules
        participant W as OrderUnitOfWork
        participant D as OrderRules
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    H->>P: handle(principal: Principal,<br/>command: PlaceOrderCommand) : PlaceOrderResult
    P->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = place
    A-->>P: Allow self only
    break Not authorized
        P-->>H: Denied
    end
    P->>R: normalizeLines(lines: BasketLine[])<br/>: NormalizedLine[]
    R-->>P: Sorted, combined lines or validation error
    break Invalid input
        P-->>H: Reject before purchase
    end
    P->>W: begin() : None
    P->>W: findByKey(customerId: Int64, key: String)<br/>: StoredPurchase?
    W-->>P: Stored purchase or miss
    alt Existing key
        P->>W: rollback() : None
        P-->>H: Same fingerprint 200, different 409
    else New key
        P->>W: menuSnapshot(restaurantId: Int64)<br/>: MenuSnapshot
        W-->>P: Pickup and listings
        P->>R: quote(menu: MenuSnapshot,<br/>lines: NormalizedLine[]) : Quote<br/>lines = normalized basket
        R-->>P: Frozen lines and total, or error
        opt Valid quote
            P->>W: save(order: Order, items: OrderItem[])<br/>: SaveOutcome
            W-->>P: Staged order or competing key
        end
        alt Quote error or competing key
            P->>W: rollback() : None
            Note over P,W: Recheck the winner in a fresh attempt
            P->>W: findByKey(customerId: Int64, key: String)<br/>: StoredPurchase?
            W-->>P: Winning purchase or absent
            P-->>H: Replay, conflict or confirmed validation error
        else New order staged
            P->>D: pendingDeadline(status: OrderStatus,<br/>placedAt: Instant, paidAt: Instant?)<br/>: Instant?<br/>status = PLACED, paidAt = absent
            D-->>P: Placement plus ten minutes
            P->>W: recordChange(event: OrderEvent) : None<br/>event = placement
            P->>W: schedule(job: Job) : None<br/>job = CheckPayment
            P->>W: commit() : None
            W-->>P: Committed
            P-->>H: 201 with ID, status and total
        end
    end
```

</details>

#### Pricing and snapshots

<details>
<summary>Sequence · Price one basket from a single menu snapshot</summary>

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
    box rgb(219,234,254) Orders
        participant P as PlaceOrderHandler
        participant R as PricingRules
        participant W as OrderUnitOfWork
    end
    Note over P,W: New key, inside checkout
    P->>W: menuSnapshot(restaurantId: Int64)<br/>: MenuSnapshot
    W-->>P: One restaurant, pickup and menu
    P->>R: quote(menu: MenuSnapshot,<br/>lines: NormalizedLine[]) : Quote<br/>lines = normalized basket
    loop Each normalized item
        Note over R: Check membership, availability and integer bounds
        break Invalid item, quantity, price or overflow
            R-->>P: Reject entire quote
        end
    end
    alt Total is positive
        R-->>P: Priced lines and total in minor units
        P->>W: save(order: Order, items: OrderItem[])<br/>: SaveOutcome
        W-->>P: Staged purchase or key conflict
    else Zero total
        R-->>P: Invalid quote
    end
    Note over P,W: Checkout resolves conflicts and owns commit
```

</details>

| Decision | Owner | Result |
| --- | --- | --- |
| Validate the basket | `PricingRules` | Reject the entire basket if any item is missing, unavailable or belongs to another restaurant. Require positive integer quantities within bounds. |
| Calculate the total | `PricingRules` | Use only server menu prices. Multiply each nonnegative unit price by its normalized quantity and sum in integer minor units. Reject overflow and nonpositive totals. Return priced lines and total. |
| Preserve the purchase | `PlaceOrderHandler` through `OrderUnitOfWork` | Save the pickup, destination, currency and total with the [item names, unit prices and quantities](../database_design.md#order_items). Payment checks the saved total. Reads never reprice a purchase. |

### Change status

All status requests use this path. The [lock order](../transactions.md#lock-order) protects concurrent pickup and cancellation. Recheck access and the exact replay identity after waiting. Reject skipped stages, reversals and attempts to reopen a closed order.

<details>
<summary>Sequence · Check a transition and mark food ready</summary>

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
    box rgb(219,234,254) Orders
        participant C as ChangeStatusHandler
        participant W as OrderUnitOfWork
        participant E as OrderEffects
        participant R as OrderRules
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    H->>C: handle(principal: Principal,<br/>command: ChangeStatusCommand) : StatusReceipt
    C->>W: begin() : None
    C->>W: lockOrder(id: Int64) : OrderFacts?
    W-->>C: Locked facts and prior receipt, if any
    C->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean
    A-->>C: Scope and permission decision
    break Denied or authorized exact replay
        C->>W: rollback() : None
        C-->>H: Error or original receipt only
    end
    C->>E: expireIfDue(work: UnitOfWork,<br/>facts: OrderFacts, now: Instant) : OrderFacts
    E-->>C: Current state
    break Expiry wins
        C->>W: commit() : None
        C-->>H: Conflict after cancellation and any review
    end
    C->>R: transition(facts: OrderFacts,<br/>target: OrderStatus, principal: Principal,<br/>reason: String?, now: Instant)<br/>: TransitionDecision<br/>target = READY
    R-->>C: Decision
    alt Illegal transition
        C->>W: rollback() : None
        C-->>H: Conflict
    else Owning kitchen, accepted order
        C->>W: applyTransition(decision: TransitionDecision)<br/>: None
        C->>E: recordChange(work: UnitOfWork,<br/>event: OrderEvent) : None<br/>event = readiness
        E->>W: recordChange(event: OrderEvent) : None<br/>event = readiness
        E-->>C: Event and revision staged
        C->>W: schedule(job: Job) : None<br/>job = FindRider
        C->>W: schedule(job: Job) : None<br/>job = CheckDispatchWait
        alt All writes staged
            C->>W: commit() : None
            W-->>C: Committed
            C-->>H: READY receipt
        else Scheduling failed
            C->>W: rollback() : None
            C-->>H: No readiness change
        end
    end
```

</details>

For [order 101](../../requirements/acceptance.md#order-101), readiness at 11:59:59 makes the [rider search](dispatch.md#find-a-rider) and [wait check](dispatch.md#flag-a-dispatch-wait) eligible at their respective due times. Neither runs inside the request.

#### Other transitions

These sequences focus on the decision after locking, authorization and replay checks. Each uses the same [deadline check](#deadlines) and guarded write time. The restaurant example shows the expiry branch explicitly.

<details>
<summary>Sequence · Restaurant accepts a paid order</summary>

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
    box rgb(219,234,254) Orders
        participant C as ChangeStatusHandler
        participant R as OrderRules
        participant E as OrderEffects
        participant W as OrderUnitOfWork
    end
    Note over C,W: Inside the status transaction
    C->>E: expireIfDue(work: UnitOfWork,<br/>facts: OrderFacts, now: Instant) : OrderFacts
    E-->>C: Current state
    alt Acceptance deadline reached
        Note over E,W: Cancellation and review already staged
        C->>W: commit() : None
        C-->>H: Conflict
    else Still open
        C->>R: transition(facts: OrderFacts,<br/>target: OrderStatus, principal: Principal,<br/>reason: String?, now: Instant)<br/>: TransitionDecision<br/>target = ACCEPTED
        R-->>C: Decision
        alt Owning restaurant and paid PLACED order
            C->>W: applyTransition(decision: TransitionDecision)<br/>: None
            C->>E: recordChange(work: UnitOfWork,<br/>event: OrderEvent) : None<br/>event = acceptance
            C->>W: commit() : None
            C-->>H: ACCEPTED receipt
        else Not eligible
            C->>W: rollback() : None
            C-->>H: Refused
        end
    end
```

</details>

<details>
<summary>Sequence · Assigned rider picks up the order</summary>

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
    box rgb(219,234,254) Orders
        participant C as ChangeStatusHandler
        participant R as OrderRules
        participant E as OrderEffects
        participant W as OrderUnitOfWork
    end
    Note over C,W: Inside the status transaction
    C->>R: transition(facts: OrderFacts,<br/>target: OrderStatus, principal: Principal,<br/>reason: String?, now: Instant)<br/>: TransitionDecision<br/>target = PICKED_UP
    R-->>C: Custody decision
    alt READY with this active assignee
        C->>W: applyTransition(decision: TransitionDecision)<br/>: None
        C->>E: recordChange(work: UnitOfWork,<br/>event: OrderEvent) : None<br/>event = pickup
        C->>W: schedule(job: Job) : None<br/>job = RefreshEta
        C->>W: commit() : None
        C-->>H: PICKED_UP receipt, same occupied slot
    else Cancelled or no matching assignment
        C->>W: rollback() : None
        C-->>H: Refused
    end
```

</details>

<details>
<summary>Sequence · Confirm delivery</summary>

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
    box rgb(219,234,254) Orders
        participant C as ChangeStatusHandler
        participant R as OrderRules
        participant E as OrderEffects
        participant W as OrderUnitOfWork
    end
    Note over C,W: Inside the status transaction
    C->>R: transition(facts: OrderFacts,<br/>target: OrderStatus, principal: Principal,<br/>reason: String?, now: Instant)<br/>: TransitionDecision<br/>target = DELIVERED
    R-->>C: Handoff decision
    alt PICKED_UP and confirmed by active assignee
        C->>E: closeOrder(work: UnitOfWork,<br/>facts: OrderFacts, reason: ClosureReason)<br/>: None
        E-->>C: Handoff, release and final view staged
        C->>W: commit() : None
        C-->>H: DELIVERED receipt
    else Invalid transition
        C->>W: rollback() : None
        C-->>H: No delivery or slot release
    end
```

</details>

<details>
<summary>Sequence · Cancel before pickup</summary>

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
    box rgb(219,234,254) Orders
        participant C as ChangeStatusHandler
        participant R as OrderRules
        participant E as OrderEffects
        participant W as OrderUnitOfWork
    end
    Note over C,W: Inside the status transaction
    C->>R: transition(facts: OrderFacts,<br/>target: OrderStatus, principal: Principal,<br/>reason: String?, now: Instant)<br/>: TransitionDecision<br/>target = CANCELLED
    R-->>C: Cancellation decision
    alt Permitted by actor, stage and reason
        C->>E: closeOrder(work: UnitOfWork,<br/>facts: OrderFacts, reason: ClosureReason)<br/>: None
        E-->>C: Cancellation and cleanup staged
        C->>W: commit() : None
        C-->>H: CANCELLED receipt
    else Pickup won or cancellation forbidden
        C->>W: rollback() : None
        C-->>H: Refused, custody unchanged
    end
```

</details>

A customer may cancel while placed. A restaurant can decline a paid order or cancel during preparation if unable to fulfill it. An admin needs a reason and cannot cancel after pickup. A failed handoff leaves custody and capacity unchanged.

#### Deadlines

`pendingDeadline` selects the unpaid cutoff, restaurant cutoff or no deadline. `dueReason` compares that cutoff with service time. Use [guarded write time](../../README.md#implementation-decisions), with expiry winning at equality. [Payments](payments.md#apply-a-payment) calls the same effect through `OrderExpiry`.

<details>
<summary>Sequence · Check unpaid expiry at ten minutes</summary>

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
    box rgb(219,234,254) Orders
        participant T as CheckPaymentJobHandler
        participant W as OrderUnitOfWork
        participant E as OrderEffects
        participant R as OrderRules
    end
    J->>T: run(claim: JobClaim) : JobOutcome
    T->>W: begin() : None
    T->>W: lockOrder(id: Int64) : OrderFacts?
    W-->>T: Stage and current applied receipt
    alt Paid or no longer PLACED
        Note over T,W: Superseded timer. No order change.
    else Same unpaid order
        T->>E: expireIfDue(work: UnitOfWork,<br/>facts: OrderFacts, now: Instant) : OrderFacts
        E->>R: dueReason(status: OrderStatus,<br/>placedAt: Instant, paidAt: Instant?,<br/>now: Instant) : ClosureReason?
        R->>R: pendingDeadline(status: OrderStatus,<br/>placedAt: Instant,<br/>paidAt: Instant?) : Instant?
        R-->>E: Unpaid timeout or not due
        alt At or beyond cutoff
            E->>E: closeOrder(work: UnitOfWork,<br/>facts: OrderFacts,<br/>reason: ClosureReason) : None
            E-->>T: Cancelled order facts
        else Early
            E-->>T: Current order facts, window still open
            T->>W: schedule(job: Job) : None<br/>job = CheckPayment at original deadline
        end
    end
    Note over T,W: Commit with claim completion or roll back on lost lease
    T-->>J: Completion outcome
```

</details>

<details>
<summary>Sequence · Check restaurant acceptance at five minutes</summary>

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
    box rgb(219,234,254) Orders
        participant T as CheckRestaurantJobHandler
        participant W as OrderUnitOfWork
        participant E as OrderEffects
        participant R as OrderRules
    end
    J->>T: run(claim: JobClaim) : JobOutcome
    T->>W: begin() : None
    T->>W: lockOrder(id: Int64) : OrderFacts?
    W-->>T: Stage and current applied receipt
    alt Wrong receipt or no longer PLACED
        Note over T,W: Superseded timer. No order change.
    else Same paid order awaiting acceptance
        T->>E: expireIfDue(work: UnitOfWork,<br/>facts: OrderFacts, now: Instant) : OrderFacts
        E->>R: dueReason(status: OrderStatus,<br/>placedAt: Instant, paidAt: Instant?,<br/>now: Instant) : ClosureReason?
        R->>R: pendingDeadline(status: OrderStatus,<br/>placedAt: Instant,<br/>paidAt: Instant?) : Instant?
        R-->>E: Restaurant timeout or not due
        alt At or beyond cutoff
            E->>E: closeOrder(work: UnitOfWork,<br/>facts: OrderFacts,<br/>reason: ClosureReason) : None
            E-->>T: Cancelled order facts, review staged
        else Early
            E-->>T: Current order facts, window still open
            T->>W: schedule(job: Job) : None<br/>job = CheckRestaurant at original deadline
        end
    end
    Note over T,W: Commit with claim completion or roll back on lost lease
    T-->>J: Completion outcome
```

</details>

#### Terminal cleanup

`OrderEffects.closeOrder` runs inside the [initiator's transaction](../transactions.md#shared-transaction). [Dispatch](dispatch.md#close-an-offer-or-release-a-slot) owns invitations and assignments. [Payments](payments.md#review-a-receipt) owns receipt reviews. A failure at any step rolls back the whole transition.

<details>
<summary>Sequence · Close an order atomically</summary>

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
    box rgb(219,234,254) Orders
        participant E as OrderEffects
        participant W as OrderUnitOfWork
    end
    box rgb(255,237,213) Dispatch
        participant O as OfferCloser
        participant A as AssignmentReleaser
    end
    box rgb(255,237,213) Payments
        participant P as PaymentReviewWriter
    end
    Note over E,W: Existing transaction, including timeout paths
    E->>W: applyTransition(decision: TransitionDecision)<br/>: None
    Note over E,W: Stop search and clear live tracking, retain history
    alt Open invitation
        E->>O: closeOffer(work: UnitOfWork, offer: Offer,<br/>reason: OfferCloseReason?) : None<br/>reason = order closed
        O-->>E: Invitation closed, no new search
    else Active assignment
        E->>A: release(work: UnitOfWork,<br/>assignment: Assignment, reason: ClosureReason)<br/>: None<br/>reason = DELIVERED or CANCELLED
        A-->>E: Slot returned and wake-up staged
    end
    opt Paid cancellation
        E->>P: ensureReview(work: UnitOfWork,<br/>receipt: PaymentReceipt, reason: ReviewReason)<br/>: ReviewOutcome<br/>reason = paid cancellation
        P-->>E: Review exists or write failed
        break Write failed
            Note over E,W: Propagate failure. Owner rolls back all changes.
        end
    end
    E->>E: recordChange(work: UnitOfWork,<br/>event: OrderEvent) : None
    E->>W: recordChange(event: OrderEvent) : None
    W-->>E: Final revision and event staged
    Note over E,W: Caller commits only after all effects succeed
```

</details>

### Read an order

[Identity](identity.md#read-a-customers-order) verifies access. [Tracking](tracking.md#follow-an-order) and [Support](support.md#answer-a-question) use the same reader so they agree on visibility at a given observation time.

<details>
<summary>Sequence · Return an authorized order view</summary>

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
    box rgb(219,234,254) Orders
        participant G as GetOrderHandler
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    box rgb(255,237,213) Tracking
        participant S as OrderSnapshotReader
    end
    H->>G: handle(principal: Principal, orderId: Int64)<br/>: OrderSnapshot
    Note over G,S: Read only. Use current relationship facts.
    G->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = read
    A-->>G: Allow or deny
    alt Outside scope or missing
        G-->>H: No order details
    else Permitted
        G->>S: readSnapshot(principal: Principal,<br/>orderId: Int64, asOf: Instant)<br/>: OrderSnapshot?
        S-->>G: Permitted fields or access lost
        G-->>H: Current view or no disclosure
    end
```

</details>

## Testing in isolation

- **Pricing.** Exercise the real `PricingRules` with an in-memory menu. Two lines of the same item with quantities one and two at 1,250 must produce one line of three and a total of 3,750. Try a mixed restaurant, unavailable item, invalid quantity, overflow and a zero total. Each must fail the whole quote.
- **Checkout.** Use the real pricing and order rules with an allowing `Authorizer` and fake `OrderUnitOfWork`. Reject client-supplied prices at the [request boundary](../contracts.md#request-boundary). Check the saved snapshots. For a matching replay, make the fake fail if it reads the menu, saves again or queues a second timer.
- **Closure.** Run `ChangeStatusHandler` with real `OrderEffects` and recording doubles for the three cleanup interfaces. Cancel a paid, assigned order before pickup as an admin with a reason. Expect one release, one review and no offer closure. If the review fails, neither cancellation nor release commits.
- **Read.** Stub `OrderSnapshotReader` and deny the caller through `Authorizer`. No order details may be returned.
