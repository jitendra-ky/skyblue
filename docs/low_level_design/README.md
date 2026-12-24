# Low-level design

[Guide](../README.md) · [Runtime architecture](../high_level_design/README.md) · [Class ownership index](#class-ownership-index) · [Full Mermaid class diagram](class_diagram.mmd)

[Dependency injection](#dependency-injection) · [API contracts](contracts.md) · [Transactions and workers](transactions.md) · [Database design](database_design.md)

## Seven business modules

Each guide has one class diagram and a sequence diagram for each workflow. All seven modules run inside the same application. The API and the worker call them in process.

| Module | What to follow | Isolated example |
| --- | --- | --- |
| [Identity](modules/identity.md) | How a verified caller gets access to a specific order | [Wrong owner](modules/identity.md#testing-in-isolation) |
| [Orders](modules/orders.md) | How checkout pricing, snapshots and fulfillment work | [Price changes and cancellation](modules/orders.md#testing-in-isolation) |
| [Payments](modules/payments.md) | How a signed event becomes a receipt or a review | [Late payment](modules/payments.md#testing-in-isolation) |
| [Riders](modules/riders.md) | How a ping changes presence and availability | [Lost contact](modules/riders.md#testing-in-isolation) |
| [Dispatch](modules/dispatch.md) | How an offer becomes an assignment without exceeding capacity | [Expired offer](modules/dispatch.md#testing-in-isolation) |
| [Tracking and ETA](modules/tracking.md) | How a customer sees a position and a current estimate | [Aging position](modules/tracking.md#testing-in-isolation) |
| [AI support](modules/support.md) | How tool calls and delay evidence support an answer | [Model outage](modules/support.md#testing-in-isolation) |

## Reading the diagrams

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation

Class namespaces and sequence boxes identify owners. For example, `Authorizer` is green in Identity and orange in Orders. Infrastructure stays grey. The [complete diagram](class_diagram.mmd) shows each class and interface once in its owner's color. Use the same [method signatures](#method-signatures) to follow a call across diagrams. Zoom in on the larger class diagrams to read individual methods.

| Class notation | Meaning | Example |
| --- | --- | --- |
| `-->` Association | Holds a collaborator, even if only for this attempt | `PlaceOrderHandler` retains the injected `OrderUnitOfWork`. |
| `..>` Dependency | Uses a collaborator for a call | `JobQueue.finish` uses the supplied `UnitOfWork`. |
| `--\|>` Generalization | Inherits a contract | `OrderUnitOfWork` extends `UnitOfWork`. |
| `..\|>` Realization | Implements an interface | `SqlOrderUnitOfWork` implements `OrderUnitOfWork`. |

No shared or exclusively owned parts are specified, so the diagrams use neither aggregation nor composition. A namespace records responsibility for a type. It says nothing about the lifetime of its instances.

### Method signatures

Read `enabledActor(id: Int64) : Actor?` as “look up an actor by numeric ID and return the enabled actor if present.” Mermaid adds the colon before the return type in a class diagram. The sequence diagrams show it explicitly.

| Notation | Meaning |
| --- | --- |
| `name: Type` | One named input. Only operations without inputs use `()`, such as `now() : Instant`. |
| `None` | No value is returned. For example, `commit() : None` can still fail. |
| `T?` · `T[]` | `T?` allows an absent value. `T[]` holds zero or more values. An empty collection is a successful read. |
| `Int64` · `Instant` | Internal IDs and revisions use 64-bit integers. Instants are timezone-aware. The [HTTP examples](contracts.md#route-map) show wire formats. |
| `UnitOfWork` | The caller's [transaction context](transactions.md#shared-transaction). Each module still uses its own persistence interface. |

Names such as `OrderFacts`, `Quote` and `JobOutcome` describe the information in the existing workflows. They introduce no new classes. A return type describes the normal result. A missing record and a failed read remain distinct. The labels leave internal error handling and concrete data representations open. The [HTTP error contract](contracts.md#errors) still applies.

**Sequence diagrams.** Solid arrows show typed calls. A line such as `target = READY` identifies the value used in that example. Open arrowheads send stream events. Dashed arrows show results, failures or completion of a `None` operation. Expand a sequence in any guide to see its participants. Notes describe effects where the interfaces omit a storage method.

A scheduled job becomes available only after commit. Each worker sequence starts with a claimed job and uses the [same claim and completion checks](transactions.md#worker-recovery). A nested effect shares the [initiator's transaction](transactions.md#shared-transaction).

### Signature types to confirm

A `TBD` suffix marks a placeholder for an unresolved return type wherever the operation appears.

| Operation | Unresolved result | Decision needed |
| --- | --- | --- |
| [`SubscriptionHub.subscribe`](modules/tracking.md#follow-an-order) | `SubscriptionResultTBD` | Does registration return a subscription handle or just complete before catch-up? |
| [`ToolAuditWriter.recordCall`](modules/support.md#answer-a-question) | `AuditResultTBD` | Does the caller receive an audit result or only learn about failures? |
| [`JobQueue.finish`](transactions.md#worker-recovery) | `ClaimCheckTBD` | Is a failed lease check reported by a return value or an error? Either way the attempt must roll back. |

The [stream reader](modules/tracking.md#publish-changes-and-close-the-stream) receives scopes and cursors in batches. The pairing of scopes to cursors needs confirmation. The [operations job](modules/support.md#classify-for-operations) needs a snapshot and matching evidence, but the source of its snapshot is unspecified.

### UML details to confirm

- **Handler lifetimes.** Startup registers HTTP and job entry points. The diagrams show invocation dependencies. Confirm whether `HttpRoutes` or `JobRunner` actually keeps handler instances between calls. A stored instance would warrant an association. The [per-attempt binding](#dependency-injection) still applies.
- **Dispatch writes.** `OfferEffects` receives the caller's work, but the existing persistence contracts do not name the adapter for closing an offer or releasing an assignment. The [Dispatch sequences](modules/dispatch.md#close-an-offer-or-release-a-slot) show the required effects without assigning them to a repository.
- **Worker completion.** `JobQueue.finish` must run inside the job's write transaction. The current contracts leave its call site unspecified. The [completion sequence](transactions.md#worker-recovery) marks that constraint without adding a queue dependency to each handler.
- **Read access.** `Authorizer` takes a trusted relationship. The read, stream and support handlers need that fact before returning data or invoking the model. The current signatures do not specify how the initial relationship is loaded.

## Module interactions

Each box represents a module in the application. Arrows point from callers to providers. The five arrows to Identity use `Authorizer`. Queued work follows the [job registry](transactions.md#job-registry) separately. For example, Orders prices a basket locally and queues the rider search when food is ready.

```mermaid
flowchart LR
    Orders -->|review| Payments
    Payments -->|expiry| Orders
    Orders -->|cleanup| Dispatch
    Dispatch -->|wait alert| Orders
    Riders -->|withdraw| Dispatch
    Dispatch -->|availability| Riders
    Orders -->|snapshot| Tracking
    Support -->|snapshot| Tracking
    Orders --> Identity
    Riders --> Identity
    Dispatch --> Identity
    Tracking --> Identity
    Support --> Identity
    classDef internal fill:#dbeafe,stroke:#2563eb,color:#102A4C
    class Identity,Orders,Payments,Riders,Dispatch,Tracking,Support internal
```

### Cross-module interfaces

Providers publish narrow interfaces with plain inputs. The concrete class stays inside the provider. Callers import only the contract, which has no dependency on handlers, storage adapters or application startup.

| Caller | Injected interface | Production implementation | What a test can control |
| --- | --- | --- | --- |
| Orders, Riders, Dispatch, Tracking, Support | `Authorizer` | Identity · `AccessRules` | Allow or deny one action without a token or account lookup. |
| Payments | `OrderExpiry` | Orders · `OrderEffects` | Simulate an expired order without running the entire cancellation flow. |
| Dispatch wait job | `OrderChangeRecorder` | Orders · `OrderEffects` | Observe a wait alert without giving the job access to order closure. |
| Orders | `PaymentReviewWriter` | Payments · `PaymentEffects` | Observe which receipt needs review without processing a webhook. |
| Dispatch | `RiderAvailability` | Riders · `RiderRules` | Vary presence and capacity separately from GPS ingestion. |
| Orders, Riders | `OfferCloser` | Dispatch · `OfferEffects` | Verify withdrawal of a specific invitation. |
| Orders | `AssignmentReleaser` | Dispatch · `OfferEffects` | Verify release of an occupied slot. The Riders module receives only `OfferCloser`. |
| Orders, Support | `OrderSnapshotReader` | Tracking · `SqlOrderSnapshotReader` | Supply one authorized view without a live stream. |

Opposite arrows represent different operations. For example, the payment handler can check expiry through Orders. When an order closes, Orders can request a review from Payments. The review operation ends there, so neither handler calls the other.

## How a module works

A route or job runner calls one handler. The handler gets facts, checks access where applicable, asks its own rules for a decision and coordinates effects. A read uses a reader. A write owns one [transaction](transactions.md#shared-transaction), including follow-up jobs.

```mermaid
flowchart TD
    entry["HTTP route or job runner"] --> handler["Handler"]
    handler --> rules["Concrete rules in this module"]
    handler --> contract["Injected public interface"]
    provider["External module"] -. implements .-> contract
    adapter["Infrastructure adapter"] -. implements .-> contract
    fake["Test double"] -. implements .-> contract
    style entry fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style handler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style rules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style contract fill:#dcfce7,stroke:#16803c,color:#113E25
    style provider fill:#ffedd5,stroke:#c25b0c,color:#582902
    style adapter fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style fake fill:#e5e7eb,stroke:#64748b,color:#222D3D
```

## Dependency injection

- **Startup.** `bootstrap.py` supplies dependencies through constructors. In the API it connects routes to handlers and verification adapters. Handlers receive verified inputs, so a module test can bypass HTTP and token or signature verification. In the worker it registers each job handler's `run` method. Business modules never look up services or construct database, network or model clients.
- **Per attempt.** Bind persistence adapters and any effects that use them to the caller's transaction. Create a fresh set of adapters on retry. Keep stateless rules reusable. Keep live subscriptions in the API process.
- **Time.** Pass `now` or `asOf` into decisions. Supply a controllable time source at the edge for reads and timers. Binding writes still use [database time after locking](transactions.md#lock-order). Tests supply those instants through the fake work or reader.
- **In a module test.** Construct the real handler with its own concrete rules and effects. Substitute only the interfaces it uses. Use a stub to supply facts, a recording double to capture calls, and a fake unit of work to stage changes and jobs until commit. No running API, worker, database or model is required.

### Design principles

- **Single responsibility and dependency inversion.** Each module owns its decisions. Other modules see only the operation they need. The same concrete rule can implement a public interface and be used directly inside its own module.
- **Keep it simple.** Keep `PricingRules`, `OrderRules`, `PaymentRules`, `OfferRules`, `TrackingRules` and `DelayRules` concrete. Reuse repositories, readers, units of work, `EtaEstimator` and `SupportModel`. Do not add a wrapper per class or an interface for every queued job.
- **Verify the contracts.** Check the same inputs and observable results against a double and its provider. Use [integration scenarios](../requirements/acceptance.md#correctness) for real locks, uniqueness, triggers and rollback under contention. A fake can verify intent, but cannot establish database guarantees.

## Naming conventions

Read the end of a class name to see its responsibility. The `Sql` prefix identifies a database implementation.

| Responsibility | Suffix | Example |
| --- | --- | --- |
| Handle one API request | `Handler` | `PlaceOrderHandler` |
| Process one queued job | `JobHandler` | `FindRiderJobHandler` |
| Decide what is allowed | `Rules` | `OrderRules` |
| Coordinate the consequences of a decision | `Effects` | `OrderEffects` |
| Load and save records | `Repository` | `IdentityRepository` and `SqlIdentityRepository` |
| Commit related changes together | `UnitOfWork` | `OrderUnitOfWork` and `SqlOrderUnitOfWork` |
| Read a specific view | `Reader` | `OrderSnapshotReader` and `SqlOrderSnapshotReader` |

UML uses `lockScope` and `orderId`. Python uses `lock_scope` and `order_id`. The API keeps its [documented field names](contracts.md).

## Shared infrastructure

### Shared HTTP

The `Http` namespace owns `HttpRoutes`, `JwtAuth` and `WebhookVerifier`. Routes dispatch verified inputs to the [registered handlers](contracts.md#route-map). `JwtAuth` checks the caller through Identity’s repository. `WebhookVerifier` checks the signed provider delivery. These are application entry points, separate from the business modules.

### Shared worker

The `Jobs` namespace owns `JobRunner`, `JobQueue`, `SqlJobQueue` and the common `UnitOfWork` interface. `SqlJobQueue` implements the queue. Module-specific units of work inherit the shared [transaction and scheduling operations](transactions.md#shared-transaction). A job handler belongs to the module whose decision it makes, even when a shared worker invokes it.

`JobRunner` claims work through `JobQueue` and invokes the handler registered for that job. The [job registry](transactions.md#job-registry) lists triggers and guards. The [recovery process](transactions.md#worker-recovery) covers failed or abandoned claims. Test the scheduling decision in the producer’s module and pass a matching claim to the job handler in its own test.

<details>
<summary>Python package layout and dependency rules</summary>

```text
tomato/
  api.py                  FastAPI app and lifespan
  worker.py               Worker entry point
  bootstrap.py            Construct the dependencies for each process
  http/                   Routers, Pydantic DTOs, auth, errors, SSE encoding
  runner/                 Polling, claims, leases and job handler registry
  identity/               Principal, access rules and evaluation setup
  orders/                 Menu validation, pricing, order snapshots and lifecycle
  payments/               Verified receipts, outcome rules and reviews
  riders/                 Location updates, online periods and availability
  dispatch/               Candidate search, offer decisions and assignments
  tracking/               Snapshot, visibility, ETA and subscriptions
  support/                Tools, evidence rules and answer composition
  adapters/
    postgres/             SQLAlchemy mappings, locking queries, jobs and work units
    provider.py           Signed webhook verification
    model.py              External model client
tests/
  unit/  integration/  contract/  concurrency/  recovery/
```

Keep each feature's handlers, rules and interfaces together. Keep public contracts separate from implementation imports. Share deadline, closure and tracking logic between handlers and jobs through the interfaces above. Only startup code and adapters depend on concrete clients. The ETA strategy can change without changing visibility rules. Database ownership is listed in the [table guide](database_design.md#table-guide).

</details>

## Class ownership index

Use **Ctrl+F** or **⌘F** to find a class or interface. Each row links to its owner. The index covers all 74 types in the [complete UML](class_diagram.mmd), including the shared HTTP and worker infrastructure.

| Class name | Owning module | Class type | Documentation |
| --- | --- | --- | --- |
| `AcceptOfferHandler` | Dispatch | Request handler | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `AccessRules` | Identity | Business rules | [Module guide](modules/identity.md#owned-classes-and-interfaces) |
| `AskSupportHandler` | Support | Request handler | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `AssessDelayJobHandler` | Support | Job handler | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `AssignmentReleaser` | Dispatch | Public interface | [Public contract](modules/dispatch.md#public-interfaces-exposed-to-other-modules) |
| `Authorizer` | Identity | Public interface | [Public contract](modules/identity.md#public-interfaces-exposed-to-other-modules) |
| `ChangeStatusHandler` | Orders | Request handler | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `CheckDispatchWaitJobHandler` | Dispatch | Job handler | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `CheckFreshnessJobHandler` | Tracking | Job handler | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `CheckPaymentJobHandler` | Orders | Job handler | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `CheckPickupJobHandler` | Tracking | Job handler | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `CheckPresenceJobHandler` | Riders | Job handler | [Module guide](modules/riders.md#owned-classes-and-interfaces) |
| `CheckRestaurantJobHandler` | Orders | Job handler | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `CreateEvalActorsHandler` | Identity | Request handler | [Module guide](modules/identity.md#owned-classes-and-interfaces) |
| `DelayAssessmentUnitOfWork` | Support | Persistence interface | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `DelayEvidenceReader` | Support | Persistence interface | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `DelayRules` | Support | Business rules | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `DispatchSearchUnitOfWork` | Dispatch | Persistence interface | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `DistanceEstimator` | Tracking | ETA strategy | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `EtaEstimator` | Tracking | Estimator interface | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `ExpireOfferJobHandler` | Dispatch | Job handler | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `FindRiderJobHandler` | Dispatch | Job handler | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `GetOrderHandler` | Orders | Request handler | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `HttpRoutes` | Shared HTTP | HTTP routes | [Infrastructure](#shared-http) |
| `IdentityRepository` | Identity | Persistence interface | [Module guide](modules/identity.md#owned-classes-and-interfaces) |
| `JobQueue` | Shared worker | Queue interface | [Infrastructure](#shared-worker) |
| `JobRunner` | Shared worker | Worker runtime | [Infrastructure](#shared-worker) |
| `JwtAuth` | Shared HTTP | Authentication adapter | [Infrastructure](#shared-http) |
| `ListOffersHandler` | Dispatch | Request handler | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `OfferAcceptanceUnitOfWork` | Dispatch | Persistence interface | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `OfferCloser` | Dispatch | Public interface | [Public contract](modules/dispatch.md#public-interfaces-exposed-to-other-modules) |
| `OfferEffects` | Dispatch | Effects | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `OfferReader` | Dispatch | Persistence interface | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `OfferRules` | Dispatch | Business rules | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `BedrockAdapter` | Support | Model adapter | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `OrderChangeRecorder` | Orders | Public interface | [Public contract](modules/orders.md#public-interfaces-exposed-to-other-modules) |
| `OrderEffects` | Orders | Effects | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `OrderExpiry` | Orders | Public interface | [Public contract](modules/orders.md#public-interfaces-exposed-to-other-modules) |
| `OrderRules` | Orders | Business rules | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `OrderSnapshotReader` | Tracking | Public interface | [Public contract](modules/tracking.md#public-interfaces-exposed-to-other-modules) |
| `OrderStreamReader` | Tracking | Persistence interface | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `OrderUnitOfWork` | Orders | Persistence interface | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `PaymentEffects` | Payments | Effects | [Module guide](modules/payments.md#owned-classes-and-interfaces) |
| `PaymentReviewWriter` | Payments | Public interface | [Public contract](modules/payments.md#public-interfaces-exposed-to-other-modules) |
| `PaymentRules` | Payments | Business rules | [Module guide](modules/payments.md#owned-classes-and-interfaces) |
| `PaymentUnitOfWork` | Payments | Persistence interface | [Module guide](modules/payments.md#owned-classes-and-interfaces) |
| `PlaceOrderHandler` | Orders | Request handler | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `PricingRules` | Orders | Business rules | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `ReceivePaymentHandler` | Payments | Request handler | [Module guide](modules/payments.md#owned-classes-and-interfaces) |
| `RefreshEtaJobHandler` | Tracking | Job handler | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `ReportPositionHandler` | Riders | Request handler | [Module guide](modules/riders.md#owned-classes-and-interfaces) |
| `RiderAvailability` | Riders | Public interface | [Public contract](modules/riders.md#public-interfaces-exposed-to-other-modules) |
| `RiderRules` | Riders | Business rules | [Module guide](modules/riders.md#owned-classes-and-interfaces) |
| `RiderUnitOfWork` | Riders | Persistence interface | [Module guide](modules/riders.md#owned-classes-and-interfaces) |
| `SqlDispatchRepository` | Dispatch | SQL adapter | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `SqlIdentityRepository` | Identity | SQL adapter | [Module guide](modules/identity.md#owned-classes-and-interfaces) |
| `SqlJobQueue` | Shared worker | SQL adapter | [Infrastructure](#shared-worker) |
| `SqlOfferAcceptanceUnitOfWork` | Dispatch | SQL adapter | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `SqlOrderSnapshotReader` | Tracking | SQL adapter | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `SqlOrderUnitOfWork` | Orders | SQL adapter | [Module guide](modules/orders.md#owned-classes-and-interfaces) |
| `SqlPaymentUnitOfWork` | Payments | SQL adapter | [Module guide](modules/payments.md#owned-classes-and-interfaces) |
| `SqlRiderUnitOfWork` | Riders | SQL adapter | [Module guide](modules/riders.md#owned-classes-and-interfaces) |
| `SqlSupportRepository` | Support | SQL adapter | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `SqlTrackingUnitOfWork` | Tracking | SQL adapter | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `SubscriptionHub` | Tracking | Subscription manager | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `SupportModel` | Support | Model interface | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `SupportTools` | Support | Read-only tools | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `ToolAuditWriter` | Support | Persistence interface | [Module guide](modules/support.md#owned-classes-and-interfaces) |
| `TrackingRules` | Tracking | Business rules | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `TrackingUnitOfWork` | Tracking | Persistence interface | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `TrackOrderHandler` | Tracking | Request handler | [Module guide](modules/tracking.md#owned-classes-and-interfaces) |
| `UnitOfWork` | Shared worker | Shared transaction interface | [Infrastructure](#shared-worker) |
| `WakeNearbyJobHandler` | Dispatch | Job handler | [Module guide](modules/dispatch.md#owned-classes-and-interfaces) |
| `WebhookVerifier` | Shared HTTP | Webhook verifier | [Infrastructure](#shared-http) |
