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
| `Authorizer` · [`authorize`](#uml-class-diagram) | `AccessRules` | Orders, Riders, Dispatch, Tracking and Support | Allow or deny one action in the current context. |

## External dependencies and their owning modules

Identity calls no other business module. [HTTP](../README.md#shared-infrastructure) supplies the authenticated caller. `JwtAuth` reads `IdentityRepository`. The Orders handler in the diagram is a **consumer** of authorization.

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
    rankSpacing: 60
  flowchart:
    wrappingWidth: 480
    nodeSpacing: 24
    rankSpacing: 60
---
classDiagram
    direction LR
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize(principal: Principal, action: Action, relation: Relation) Boolean
        }
        class CreateEvalActorsHandler {
            +handle(request: EvalRequest) EvalActors
        }
        class IdentityRepository {
            <<interface>>
            +enabledActor(id: Int64) Actor?
            +createProfiles(request: EvalRequest) ActorProfiles
        }
    }
    namespace Http {
        class HttpRoutes {
            +dispatch(request: HttpRequest) HttpResponse
            +stream(request: HttpRequest) EventStream
        }
        class JwtAuth {
            +authenticate(token: String) Principal
        }
    }
    namespace Orders {
        class GetOrderHandler {
            +handle(principal: Principal, orderId: Int64) OrderSnapshot
        }
    }

    HttpRoutes --> JwtAuth
    HttpRoutes ..> CreateEvalActorsHandler
    HttpRoutes ..> GetOrderHandler
    JwtAuth --> IdentityRepository
    CreateEvalActorsHandler --> IdentityRepository
    GetOrderHandler --> Authorizer

    note for Authorizer "Authorizer<br/>Implemented by: Identity.AccessRules"
    note for IdentityRepository "IdentityRepository<br/>Implemented by: Identity.SqlIdentityRepository"

    style Authorizer fill:#dcfce7,stroke:#16803c,color:#113E25
    style CreateEvalActorsHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style IdentityRepository fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style JwtAuth fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style GetOrderHandler fill:#ffedd5,stroke:#c25b0c,color:#582902
```

## Use-case walkthroughs

### Read a customer's order

HTTP authenticates the token. [Orders](orders.md#read-an-order) supplies the current relationship to `Authorizer`. For order 101, Maya can read her own order. Another customer gets the same [error](../contracts.md#errors) as for a missing order.

<details>
<summary>Sequence · Authenticate and authorize an order read</summary>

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
        participant J as JwtAuth
    end
    box rgb(219,234,254) Identity
        participant R as IdentityRepository
    end
    box rgb(255,237,213) Orders
        participant G as GetOrderHandler
    end
    box rgb(220,252,231) Identity
        participant A as Authorizer
    end
    H->>J: authenticate(token: String) : Principal
    break Invalid signature, algorithm, issuer, audience or expiry
        J-->>H: Reject before dispatch (401)
    end
    J->>R: enabledActor(id: Int64) : Actor?
    R-->>J: Account and role, or absent
    alt Disabled, missing or mismatched role
        J-->>H: Authentication failed (401)
    else Verified
        J-->>H: Principal
        H->>G: handle(principal: Principal, orderId: Int64)<br/>: OrderSnapshot
        Note over G,A: Read only. Use current order facts.
        G->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean
        A-->>G: Allow or deny
        alt Customer owns the order
            G-->>H: Permitted view
        else Missing or outside customer scope
            G-->>H: No order details (404)
        end
    end
```

</details>

For writes, recheck changing relationships under the [appropriate locks](../transactions.md#lock-order). A former assignee may replay an authorized receipt without regaining delivery details. [Payment webhooks](payments.md#verify-a-delivery) use a separate verifier. Workers use a job claim.

### Create evaluation actors

Enable the route and its OpenAPI entry together. Provision admins separately. Evaluation setup seeds deterministic menu fixtures. [Orders](orders.md#pricing-and-snapshots) owns checkout validation and pricing.

<details>
<summary>Sequence · Provision the requested evaluation profiles</summary>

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
    box rgb(219,234,254) Identity
        participant C as CreateEvalActorsHandler
        participant R as IdentityRepository
    end
    alt Evaluation disabled
        Note over H: Route absent. No handler call.
    else Enabled
        H->>C: handle(request: EvalRequest) : EvalActors
        alt Invalid counts or rider capacity
            C-->>H: Validation error
        else Valid request
            C->>R: createProfiles(request: EvalRequest)<br/>: ActorProfiles
            Note over R: Persist matching accounts and profiles
            alt Write confirmed
                R-->>C: Created actors and profile data
                C-->>H: Riders, restaurants and customers with tokens
            else Storage unavailable
                R-->>C: Creation unconfirmed
                C-->>H: No success response
            end
        end
    end
```

</details>

See the [required response arrays](../../problem_statement.md#required-contract). Only `createProfiles` is specified for the write. The interface does not expose transaction controls.

## Testing in isolation

Exercise the real `AccessRules` with a customer, the read action and an ownership fact. Allow the owner. Change only the owner ID and expect denial. No Orders handler or token is needed.

For `CreateEvalActorsHandler` inject a recording `IdentityRepository`. Verify the requested profiles and the absence of admin accounts. For the HTTP boundary, give `JwtAuth` a valid token fixture at a fixed time and a repository double that finds no enabled actor. Expect rejection before the business handler runs.
