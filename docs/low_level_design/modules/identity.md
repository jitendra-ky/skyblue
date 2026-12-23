# Identity

[Module overview](../README.md#seven-business-modules) · [Request boundary](../contracts.md#request-boundary) · [Class index](../README.md#class-ownership-index) · [Full UML](../class_diagram.mmd)

## Purpose and responsibilities

Identity decides whether a verified caller may act on a resource. HTTP verifies the token. The business handler supplies the current relationship between the caller and the resource.

[Class diagram](#uml-class-diagram) · [Order access](#read-a-customers-order) · [Evaluation setup](#create-evaluation-actors)

## Owned classes and interfaces

| Owned types | Responsibility |
| --- | --- |
| `AccessRules` | Evaluate the action, role and relationship supplied by a trusted handler. |
| `CreateEvalActorsHandler` | Create evaluation accounts and matching profiles when the hook is enabled. |
| `IdentityRepository` | Look up an enabled account or create profiles. |
| `SqlIdentityRepository` | Implement the repository against the [actor records](../database_design.md#actors). |
| `Authorizer` | [Public interfaces](#public-interfaces-exposed-to-other-modules) used by other modules. |

## Public interfaces exposed to other modules

| Interface and operation | Implemented by | Used by | Purpose |
| --- | --- | --- | --- |
| `Authorizer` · `authorize(principal, action, relation)` | `AccessRules` | Orders, Riders, Dispatch, Tracking and Support | Allow or deny one action in the current context. |

## External dependencies and their owning modules

Identity calls no other business module. [HTTP](../README.md#shared-infrastructure) supplies the authenticated caller. `JwtAuth` reads `IdentityRepository`. The Orders handler in the diagram is a **consumer** of authorization.

## UML class diagram

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams)

```mermaid
---
config:
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 60
  flowchart:
    nodeSpacing: 24
    rankSpacing: 60
---
classDiagram
    direction LR
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize()
        }
        class AccessRules {
            +authorize()
        }
        class CreateEvalActorsHandler {
            +handle()
        }
        class IdentityRepository {
            <<interface>>
            +enabledActor()
            +createProfiles()
        }
        class SqlIdentityRepository
    }
    namespace Http {
        class HttpRoutes {
            +dispatch()
            +stream()
        }
        class JwtAuth {
            +authenticate()
        }
    }
    namespace Orders {
        class GetOrderHandler {
            +handle()
        }
    }

    HttpRoutes --> JwtAuth
    HttpRoutes ..> CreateEvalActorsHandler
    HttpRoutes ..> GetOrderHandler
    AccessRules ..|> Authorizer
    JwtAuth --> IdentityRepository
    CreateEvalActorsHandler --> IdentityRepository
    SqlIdentityRepository ..|> IdentityRepository
    GetOrderHandler --> Authorizer

    style Authorizer fill:#dcfce7,stroke:#16803c,color:#113E25
    style AccessRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style CreateEvalActorsHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style IdentityRepository fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlIdentityRepository fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style JwtAuth fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style GetOrderHandler fill:#ffedd5,stroke:#c25b0c,color:#582902
```

## Use-case walkthroughs

### Read a customer's order

HTTP authenticates the token. [Orders](orders.md#read-an-order) supplies the current relationship to `Authorizer`. For order 101, Maya can read her own order. Another customer gets the same [error](../contracts.md#errors) as for a missing order.

For writes, recheck changing relationships under the [appropriate locks](../transactions.md#lock-order). A former assignee may replay an authorized receipt without regaining delivery details. [Payment webhooks](payments.md#verify-a-delivery) use a separate verifier. Workers use a job claim.

### Create evaluation actors

Enable the route and its OpenAPI entry together. Provision admins separately. Evaluation setup seeds deterministic menu fixtures. [Orders](orders.md#pricing-and-snapshots) owns checkout validation and pricing.

See the [required response arrays](../../problem_statement.md#required-contract). Only `createProfiles` is specified for the write. The interface does not expose transaction controls.

## Testing in isolation

Exercise the real `AccessRules` with a customer, the read action and an ownership fact. Allow the owner. Change only the owner ID and expect denial. No Orders handler or token is needed.

For `CreateEvalActorsHandler` inject a recording `IdentityRepository`. Verify the requested profiles and the absence of admin accounts. For the HTTP boundary, give `JwtAuth` a valid token fixture at a fixed time and a repository double that finds no enabled actor. Expect rejection before the business handler runs.
