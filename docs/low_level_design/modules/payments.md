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

### Apply a payment

Use the service decision time and the [frozen total](orders.md#pricing-and-snapshots). The [outcome table](../contracts.md#payment-webhook) gives precedence and HTTP results. The [one-applied-payment constraint](../database_design.md#conditional-uniqueness) also protects against distinct successes racing.

For [order 101](../../requirements/acceptance.md#order-101), `evt_101` becomes receipt 21 at 11:41. Replaying it cannot extend the [restaurant window](orders.md#deadlines).

### Review a receipt

A second success for an open paid order and a [later cancellation](orders.md#terminal-cleanup) can require two separate reviews. Each concerns a different receipt. No refund is executed.

## Testing in isolation

Give `ReceivePaymentHandler` a verified event, real `PaymentRules` and `PaymentEffects`, a fake `PaymentUnitOfWork` and an `OrderExpiry` double that reports cancellation at the cutoff. Expect a `LATE` receipt, one review and no restaurant timer. Have the fake reject a duplicate and verify that all tentative writes roll back. Exercise signature verification separately at the HTTP boundary.
