# Payments

[Module overview](../README.md#seven-business-modules) · [Webhook contract](../contracts.md#payment-webhook) · [Class index](../README.md#class-ownership-index) · [Full UML](../class_diagram.mmd)

## Purpose and responsibilities

Payments verifies the outcome of a provider event against the frozen order total and records any review. **Payment confirmation leaves fulfillment at `PLACED`.** The restaurant must still accept.

[Class diagram](#uml-class-diagram) · [Verification](#verify-a-delivery) · [Receipt decision](#apply-a-payment) · [Manual review](#review-a-receipt)

## Owned classes and interfaces

| Owned types | Responsibility |
| --- | --- |
| `ReceivePaymentHandler` | Process a verified event and acknowledge a committed result. |
| `PaymentRules` | Decide the receipt outcome from the event, order and payment history. |
| `PaymentEffects` | Open one manual review for an affected receipt. |
| `PaymentUnitOfWork` | Lock the order and protect [receipt identity](../database_design.md#payment_events) and [review identity](../database_design.md#payment_reviews). |
| `SqlPaymentUnitOfWork` | Persist the receipt and any review within the current transaction. |
| `PaymentReviewWriter` | [Public interfaces](#public-interfaces-exposed-to-other-modules) used by other modules. |

## Public interfaces exposed to other modules

| Interface and operation | Implemented by | Used by | Purpose |
| --- | --- | --- | --- |
| `PaymentReviewWriter` · `ensureReview(work, receipt, reason)` | `PaymentEffects` | Orders | Request a review without exposing webhook processing. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Orders](orders.md#public-interfaces-exposed-to-other-modules) | `OrderExpiry` | Check whether the order has expired at the payment decision time. |

[HTTP](../README.md#shared-infrastructure) owns `WebhookVerifier` and passes only a verified event to the handler.

## UML class diagram

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams)

```mermaid
---
config:
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 50
  flowchart:
    nodeSpacing: 24
    rankSpacing: 50
---
classDiagram
    direction TB
    namespace Payments {
        class ReceivePaymentHandler {
            +handle()
        }
        class PaymentRules {
            +decideReceipt()
        }
        class PaymentReviewWriter {
            <<interface>>
            +ensureReview()
        }
        class PaymentEffects {
            +ensureReview()
        }
        class PaymentUnitOfWork {
            <<interface>>
            +lockOrder()
            +recordOnce()
            +openReviewOnce()
        }
        class SqlPaymentUnitOfWork
    }
    namespace Http {
        class HttpRoutes {
            +dispatch()
            +stream()
        }
        class WebhookVerifier {
            +verifyDelivery()
        }
    }
    namespace Orders {
        class OrderExpiry {
            <<interface>>
            +expireIfDue()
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
    }

    HttpRoutes --> WebhookVerifier
    HttpRoutes ..> ReceivePaymentHandler
    PaymentEffects ..|> PaymentReviewWriter
    ReceivePaymentHandler --> PaymentRules
    ReceivePaymentHandler --> PaymentEffects
    ReceivePaymentHandler --> OrderExpiry
    ReceivePaymentHandler --> PaymentUnitOfWork
    PaymentEffects --> PaymentUnitOfWork
    SqlPaymentUnitOfWork ..|> PaymentUnitOfWork
    PaymentUnitOfWork --|> UnitOfWork

    style ReceivePaymentHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style PaymentRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style PaymentReviewWriter fill:#dcfce7,stroke:#16803c,color:#113E25
    style PaymentEffects fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style PaymentUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlPaymentUnitOfWork fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style WebhookVerifier fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style OrderExpiry fill:#ffedd5,stroke:#c25b0c,color:#582902
    style UnitOfWork fill:#ffedd5,stroke:#c25b0c,color:#582902
```

## Use-case walkthroughs

### Verify a delivery

HTTP verifies the original bytes **before parsing**. The [webhook contract](../contracts.md#payment-webhook) defines the signature and skew checks. A fresh signature says nothing about whether the order is still payable.

<details>
<summary>Sequence · Authenticate the provider delivery</summary>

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
        participant V as WebhookVerifier
    end
    box rgb(219,234,254) Payments
        participant P as ReceivePaymentHandler
    end
    H->>V: verifyDelivery(rawBody, signature, now)
    V-->>H: Verified or rejected
    alt Invalid or stale signature
        Note over H,V: 401. No event consumed.
    else Clock or secret unavailable
        Note over H,V: Fail closed and alert operations
    else Authentic delivery
        Note over H: Parse and validate the signed body
        alt Malformed or unsupported event
            Note over H: 400 or 422. No write.
        else Valid success
            H->>P: handle(verifiedEvent)
            P-->>H: Committed outcome, conflict or unavailable
        end
    end
```

</details>

### Apply a payment

Use the service decision time and the [frozen total](orders.md#pricing-and-snapshots). The [outcome table](../contracts.md#payment-webhook) gives precedence and HTTP results. The [one-applied-payment constraint](../database_design.md#conditional-uniqueness) also protects against distinct successes racing.

<details>
<summary>Sequence · Record a payment exactly once per provider event</summary>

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
    box rgb(219,234,254) Payments
        participant P as ReceivePaymentHandler
        participant W as PaymentUnitOfWork
        participant R as PaymentRules
        participant E as PaymentEffects
    end
    box rgb(255,237,213) Orders
        participant O as OrderExpiry
    end
    H->>P: handle(verifiedEvent)
    P->>W: begin()
    P->>W: lockOrder(id)
    W-->>P: Locked order and applied receipt, missing or failed
    break Lookup failed
        P->>W: rollback()
        P-->>H: 503, no unknown-order decision
    end
    opt Order exists
        P->>O: expireIfDue(work, facts, now)
        O-->>P: State after any due cancellation
    end
    P->>R: decideReceipt(event, order, paidAt, now)
    R-->>P: Receipt outcome
    P->>W: recordOnce(receipt)
    W-->>P: Staged or duplicate event
    alt Duplicate event
        P->>W: rollback()
        P-->>H: 409, original outcome preserved
    else New event
        alt APPLIED
            Note over P,W: Record payment event and revision, stay PLACED
            P->>W: schedule(CheckRestaurant)
        else AMOUNT_MISMATCH, LATE or EXTRA
            P->>E: ensureReview(work, receipt, reason)
            E-->>P: Review staged or already present
        else UNKNOWN_ORDER
            Note over P,W: Retain reported ID without linking an order
        end
        P->>W: commit()
        alt Confirmed
            W-->>P: Durable result
            P-->>H: Status for recorded outcome
        else Uncertain
            P-->>H: 503, retry same identity
        end
    end
```

</details>

For [order 101](../../requirements/acceptance.md#order-101), `evt_101` becomes receipt 21 at 11:41. Replaying it cannot extend the [restaurant window](orders.md#deadlines).

### Review a receipt

A second success for an open paid order and a [later cancellation](orders.md#terminal-cleanup) can require two separate reviews. Each concerns a different receipt. No refund is executed.

<details>
<summary>Sequence · Ensure one review per affected receipt</summary>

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
    box rgb(219,234,254) Payments
        participant P as ReceivePaymentHandler
    end
    box rgb(255,237,213) Orders
        participant O as OrderEffects
    end
    box rgb(219,234,254) Payments
        participant E as PaymentEffects
        participant W as PaymentUnitOfWork
    end
    Note over P,W: Caller owns the existing transaction
    alt Payment outcome needs investigation
        P->>E: ensureReview(work, receipt, reason)
    else Paid order cancelled
        Note over O,E: Orders calls through PaymentReviewWriter
        O->>E: ensureReview(work, receipt, reason)
    end
    E->>W: openReviewOnce(receipt, reason)
    W-->>E: Created, already open or failure
    alt Payment handler initiated the review
        E-->>P: Review outcome
    else Order closure initiated the review
        E-->>O: Review outcome
    end
    Note over P,W: A failed write rolls back the caller's entire transaction
```

</details>

## Testing in isolation

Give `ReceivePaymentHandler` a verified event, real `PaymentRules` and `PaymentEffects`, a fake `PaymentUnitOfWork` and an `OrderExpiry` double that reports cancellation at the cutoff. Expect a `LATE` receipt, one review and no restaurant timer. Have the fake reject a duplicate and verify that all tentative writes roll back. Exercise signature verification separately at the HTTP boundary.
