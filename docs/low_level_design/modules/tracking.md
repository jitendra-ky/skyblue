# Tracking and ETA

[Module overview](../README.md#seven-business-modules) · [Stream contract](../contracts.md#tracking-stream) · [Class index](../README.md#class-ownership-index) · [Full UML](../class_diagram.mmd)

## Purpose and responsibilities

Tracking publishes a customer’s current order view and estimates arrival. **Status is available from placement. Rider location and ETA require an active assignment.** The API streams updates and a worker calculates estimates.

[Class diagram](#uml-class-diagram) · [Connect](#follow-an-order) · [Snapshot](#read-a-snapshot) · [Streaming](#publish-changes-and-close-the-stream) · [Refresh](#refresh-the-eta) · [Calculation](#eta-calculation) · [Freshness](#check-position-freshness) · [Pickup](#check-expected-pickup)

## Owned classes and interfaces

| Owned types | Responsibility |
| --- | --- |
| `TrackOrderHandler`, `SubscriptionHub` | Open an authorized stream, publish changes and remove subscriptions. |
| `TrackingRules` | Decide which position and estimate are visible at a given time. |
| `RefreshEtaJobHandler`, `CheckPickupJobHandler`, `CheckFreshnessJobHandler` | Refresh the estimate, check an overdue pickup and enforce position age limits. |
| `OrderStreamReader` | Read changed views for a batch of local subscriptions. |
| `SqlOrderSnapshotReader` | Implement the snapshot and stream readers with the same visibility rules. |
| `EtaEstimator`, `DistanceEstimator` | Define and implement the strategy for [estimating arrival](#eta-calculation). |
| `TrackingUnitOfWork`, `SqlTrackingUnitOfWork` | Guard reads and updates to the [tracking record](../database_design.md#tracking). |
| `OrderSnapshotReader` | [Public interfaces](#public-interfaces-exposed-to-other-modules) used by other modules. |

## Public interfaces exposed to other modules

| Interface and operation | Implemented by | Used by | Purpose |
| --- | --- | --- | --- |
| `OrderSnapshotReader` · [`readSnapshot`](#uml-class-diagram) | `SqlOrderSnapshotReader` | Orders and Support | Return the view permitted for one caller, order and observation time. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Verify the customer’s relationship to the order on connection and reconnect. |

Assignment, location and order changes arrive through stored facts and [queued work](../transactions.md#job-registry). The estimator does not call other modules’ handlers.

## UML class diagram

An `Implemented by: Module.ClassName` note replaces a class box when this view only uses the interface.

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams) · [Signature types](../README.md#method-signatures) · [TBD](../README.md#signature-types-to-confirm)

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
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize(principal: Principal, action: Action, relation: Relation) Boolean
        }
    }
    namespace Tracking {
        class TrackOrderHandler {
            +handle(principal: Principal, orderId: Int64) OrderStream
        }
        class SubscriptionHub {
            +subscribe(scope: TrackingScope, cursor: StreamCursor) SubscriptionResultTBD
            +publishLatest(view: OrderSnapshot) None
            +unsubscribe(scope: TrackingScope) None
        }
        class OrderSnapshotReader {
            <<interface>>
            +readSnapshot(principal: Principal, orderId: Int64, asOf: Instant) OrderSnapshot?
        }
        class OrderStreamReader {
            <<interface>>
            +changedViews(scopes: TrackingScope[], cursors: StreamCursor[]) OrderSnapshot[]
        }
        class SqlOrderSnapshotReader {
            +readSnapshot(principal: Principal, orderId: Int64, asOf: Instant) OrderSnapshot?
            +changedViews(scopes: TrackingScope[], cursors: StreamCursor[]) OrderSnapshot[]
        }
        class TrackingRules {
            +visibleTracking(facts: TrackingFacts, asOf: Instant) VisibleTracking
        }
        class EtaEstimator {
            <<interface>>
            +estimate(route: Route, at: Instant, settings: EtaSettings) Instant?
        }
        class TrackingUnitOfWork {
            <<interface>>
            +inputs(orderId: Int64) TrackingFacts
            +saveIfCurrent(facts: TrackingFacts, estimate: Instant) Boolean
            +clearIfStale(facts: TrackingFacts, now: Instant) Boolean
        }
        class CheckFreshnessJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
        class CheckPickupJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
        class RefreshEtaJobHandler {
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

    HttpRoutes ..> TrackOrderHandler
    TrackOrderHandler --> OrderSnapshotReader
    TrackOrderHandler --> SubscriptionHub
    TrackOrderHandler --> Authorizer
    SubscriptionHub --> OrderStreamReader
    SubscriptionHub --> TrackingRules
    SqlOrderSnapshotReader ..|> OrderSnapshotReader
    SqlOrderSnapshotReader ..|> OrderStreamReader
    SqlOrderSnapshotReader --> TrackingRules
    TrackingUnitOfWork --|> UnitOfWork
    JobRunner ..> CheckFreshnessJobHandler
    JobRunner ..> CheckPickupJobHandler
    JobRunner ..> RefreshEtaJobHandler
    CheckFreshnessJobHandler --> TrackingRules
    CheckFreshnessJobHandler --> TrackingUnitOfWork
    CheckPickupJobHandler --> TrackingRules
    CheckPickupJobHandler --> TrackingUnitOfWork
    RefreshEtaJobHandler --> TrackingUnitOfWork
    RefreshEtaJobHandler --> EtaEstimator
    RefreshEtaJobHandler --> TrackingRules

    note for EtaEstimator "EtaEstimator<br/>Implemented by: Tracking.DistanceEstimator"
    note for TrackingUnitOfWork "TrackingUnitOfWork<br/>Implemented by: Tracking.SqlTrackingUnitOfWork"
    note for Authorizer "Authorizer<br/>Implemented by: Identity.AccessRules"

    style TrackOrderHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SubscriptionHub fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderSnapshotReader fill:#dcfce7,stroke:#16803c,color:#113E25
    style OrderStreamReader fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlOrderSnapshotReader fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style TrackingRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style EtaEstimator fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style TrackingUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style CheckFreshnessJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style CheckPickupJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style RefreshEtaJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style Authorizer fill:#ffedd5,stroke:#c25b0c,color:#582902
    style UnitOfWork fill:#ffedd5,stroke:#c25b0c,color:#582902
    style JobRunner fill:#e5e7eb,stroke:#64748b,color:#222D3D
```

## Use-case walkthroughs

### Follow an order

The customer gets a full snapshot on connection and reconnect. A closed order produces one terminal view. Release the database connection between reads. The [stream contract](../contracts.md#tracking-stream) defines ordering, null fields and event IDs.

<details>
<summary>Sequence · Open or reconnect a stream</summary>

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
    box rgb(219,234,254) Tracking
        participant T as TrackOrderHandler
    end
    box rgb(220,252,231) Tracking
        participant S as OrderSnapshotReader
    end
    box rgb(219,234,254) Tracking
        participant B as SubscriptionHub
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    H->>T: handle(principal: Principal, orderId: Int64)<br/>: OrderStream
    T->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = track
    A-->>T: Current ownership decision
    break Denied
        T-->>H: No stream or order data
    end
    T->>S: readSnapshot(principal: Principal,<br/>orderId: Int64, asOf: Instant)<br/>: OrderSnapshot?
    S-->>T: Current authorized view or failure
    alt Missing, inaccessible or unavailable
        T-->>H: Request error before streaming
    else Already closed
        T-->>H: Stream with cleared terminal view and EOF
    else Open
        T-->>H: Stream starting with full snapshot and cursor
        T->>B: subscribe(scope: TrackingScope,<br/>cursor: StreamCursor) : SubscriptionResultTBD
        B-->>T: Subscription ready for immediate catch-up
    end
    Note over H,B: No transaction remains open for the stream
```

</details>

#### Read a snapshot

[Orders](orders.md#read-an-order), Tracking and [Support](support.md#answer-a-question) all use `OrderSnapshotReader`. Its implementation uses the same visibility rules as the live feed.

<details>
<summary>Sequence · Project one authorized view</summary>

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
    box rgb(219,234,254) Tracking
        participant T as TrackOrderHandler
    end
    box rgb(229,231,235) Tracking
        participant S as SqlOrderSnapshotReader
    end
    box rgb(219,234,254) Tracking
        participant R as TrackingRules
    end
    Note over T,S: Call via OrderSnapshotReader, short read only
    T->>S: readSnapshot(principal: Principal,<br/>orderId: Int64, asOf: Instant)<br/>: OrderSnapshot?
    alt Order missing or scope lost
        S-->>T: No permitted view
    else Authorized
        S->>R: visibleTracking(facts: TrackingFacts,<br/>asOf: Instant) : VisibleTracking
        R-->>S: Allowed live fields or cleared values
        S-->>T: View with revision and observation time
    end
```

</details>

#### Publish changes and close the stream

Check immediately after registration to catch a change during setup. Recheck age at send time even during silence. Use the [latest pending snapshot](../../README.md#implementation-decisions), including terminal cleanup.

<details>
<summary>Sequence · Catch up, publish and unsubscribe</summary>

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
    box rgb(219,234,254) Tracking
        participant T as TrackOrderHandler
        participant B as SubscriptionHub
        participant S as OrderStreamReader
        participant R as TrackingRules
    end
    loop Immediately, then every 500 ms while subscribed
        B->>S: changedViews(scopes: TrackingScope[],<br/>cursors: StreamCursor[]) : OrderSnapshot[]
        S-->>B: Batch of changed views or read failure
        Note over B,S: Release the read connection
        break Access lost, disconnect or stream failure
            T->>B: unsubscribe(scope: TrackingScope) : None
            B-->>T: Removed
            T-->>H: End feed
        end
        loop Each changed view or time-only visibility change
            B->>B: publishLatest(view: OrderSnapshot)<br/>: None
            B->>R: visibleTracking(facts: TrackingFacts,<br/>asOf: Instant) : VisibleTracking
            R-->>B: Fields allowed at send time
            break Closed
                B-->>T: Final view replaces buffered updates
                T--)H: Terminal frame with live fields cleared
                T->>B: unsubscribe(scope: TrackingScope) : None
                B-->>T: Removed
                T-->>H: EOF
            end
            alt Newer revision or visibility phase
                B-->>T: Current view
                T--)H: Order frame, including nulls
            else Older frame
                Note over B: Discard without publishing
            end
        end
    end
```

</details>

### Refresh the ETA

Assignment, a new usable position, pickup, a route change or recovery can trigger a refresh. Calculate outside the write lock. Recheck [all input versions](../transactions.md#deadlines-and-derived-results) so a calculation started before pickup cannot restore a trip to the kitchen.

<details>
<summary>Sequence · Estimate from current inputs and guard the write</summary>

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
    box rgb(219,234,254) Tracking
        participant F as RefreshEtaJobHandler
        participant W as TrackingUnitOfWork
        participant R as TrackingRules
        participant E as EtaEstimator
    end
    J->>F: run(claim: JobClaim) : JobOutcome
    F->>W: inputs(orderId: Int64) : TrackingFacts
    W-->>F: Assignment, stage, position, route and versions
    opt Usable inputs and active assignment
        F->>E: estimate(route: Route, at: Instant,<br/>settings: EtaSettings) : Instant?
        E-->>F: Arrival estimate or unsupported
    end
    F->>W: begin() : None
    Note over F,W: Verify claim and current inputs under lock
    F->>R: visibleTracking(facts: TrackingFacts,<br/>asOf: Instant) : VisibleTracking
    R-->>F: Visibility decision
    alt Current and supported
        F->>W: saveIfCurrent(facts: TrackingFacts,<br/>estimate: Instant) : Boolean
        W-->>F: True if saved, false if superseded
    else Unsupported or stale
        F->>W: clearIfStale(facts: TrackingFacts,<br/>now: Instant) : Boolean
        W-->>F: True if cleared, false if unchanged
    end
    alt Inputs changed while calculating
        Note over F,W: Discard obsolete result, requeue newer inputs if needed
    else Material estimate change
        F->>W: schedule(job: Job) : None<br/>job = AssessDelay
        opt First reliable expected pickup before collection
            F->>W: schedule(job: Job) : None<br/>job = CheckPickup
        end
    end
    Note over F,W: Commit with completion or roll back on lost claim
    F-->>J: Refresh outcome
```

</details>

### ETA calculation

`DistanceEstimator` implements the `EtaEstimator` strategy. Start the simulation at 18 km/h and approximate each route leg as 1.2 times the geographic distance. For [order 101](../../requirements/acceptance.md#eta-and-support) the adjusted legs are already in kilometres.

**Arrival = observation time + remaining travel time + remaining service time.**

- For each leg, travel minutes equal `60 × adjusted km / effective km per hour`. Before pickup include the journey to the kitchen, one two-minute pickup allowance and travel to the customer. Include other known stops and their service time once. After pickup drop the completed legs and allowance.
- Keep the original expected pickup for comparison. When that time passes with no reliable revised wait, withhold the ETA. Reject impossible jumps, avoid deriving speed from one noisy pair of points and withhold a precise ETA if stop order materially changes it.
- Use an absolute instant across midnight. Round only for display and never show negative time remaining. Recheck [input versions](../transactions.md#deadlines-and-derived-results) before saving.

<details>
<summary>Sequence · Calculate the remaining journey</summary>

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
    box rgb(219,234,254) Tracking
        participant F as RefreshEtaJobHandler
        participant D as DistanceEstimator
    end
    Note over F,D: Via EtaEstimator, outside write locks
    F->>D: estimate(route: Route, at: Instant,<br/>settings: EtaSettings) : Instant?
    alt Unreliable route, speed or pickup wait
        D-->>F: No supported estimate
    else Reliable inputs
        opt Before pickup
            Note over D: Keep the kitchen leg and pickup allowance in the route
        end
        loop Remaining legs and known stops in order
            Note over D: Add adjusted travel and each remaining service time once
        end
        D-->>F: Absolute arrival instant
    end
```

</details>

### Check position freshness

Use observation age for visibility. [Rider presence](riders.md#lose-and-regain-contact) uses receipt time. A timer never renews GPS or removes an assignment.

<details>
<summary>Sequence · Apply the 15 and 60 second thresholds</summary>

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
    box rgb(219,234,254) Tracking
        participant C as CheckFreshnessJobHandler
        participant W as TrackingUnitOfWork
        participant R as TrackingRules
    end
    J->>C: run(claim: JobClaim) : JobOutcome
    C->>W: begin() : None
    C->>W: inputs(orderId: Int64) : TrackingFacts
    W-->>C: Current assignment, position revision and age
    alt Assignment or revision changed
        Note over C,W: Ignore obsolete timer
    else Same source
        C->>R: visibleTracking(facts: TrackingFacts,<br/>asOf: Instant) : VisibleTracking
        R-->>C: Visible point and ETA policy
        alt At least 60 seconds old or unverifiable
            C->>W: clearIfStale(facts: TrackingFacts,<br/>now: Instant) : Boolean
            W-->>C: Whether the view changed<br/>Status only
        else At least 15 seconds old
            C->>W: clearIfStale(facts: TrackingFacts,<br/>now: Instant) : Boolean
            W-->>C: Whether the view changed<br/>Aged point without live ETA
        else Still fresh
            Note over C,W: No premature clearing
        end
        opt Material visibility change
            Note over W: Advance revision and preserve first ETA
            C->>W: schedule(job: Job) : None<br/>job = AssessDelay
        end
    end
    Note over C,W: Commit with completion or roll back on lost claim
    C-->>J: Visibility outcome
```

</details>

### Check expected pickup

Preserve the original expected pickup. A missed estimate alone cannot establish custody.

<details>
<summary>Sequence · Recheck a missed pickup</summary>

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
    box rgb(219,234,254) Tracking
        participant C as CheckPickupJobHandler
        participant W as TrackingUnitOfWork
        participant R as TrackingRules
    end
    J->>C: run(claim: JobClaim) : JobOutcome
    C->>W: begin() : None
    C->>W: inputs(orderId: Int64) : TrackingFacts
    W-->>C: Assignment, stage and pickup expectation
    alt Same active assignment, due and still awaiting pickup
        C->>R: visibleTracking(facts: TrackingFacts,<br/>asOf: Instant) : VisibleTracking
        R-->>C: Current ETA support
        opt No reliable revised wait
            C->>W: clearIfStale(facts: TrackingFacts,<br/>now: Instant) : Boolean
            W-->>C: Whether the ETA was cleared<br/>Keep the original estimate
        end
        C->>W: schedule(job: Job) : None<br/>job = AssessDelay
    else Already picked up, replaced or closed
        Note over C,W: No wait recorded for this claim
    end
    Note over C,W: Commit with completion or roll back on failed guard
    C-->>J: Pickup check outcome
```

</details>

## Testing in isolation

Give `TrackOrderHandler` an allowing `Authorizer`, a fixed `OrderSnapshotReader` and a real `SubscriptionHub` with a fake `OrderStreamReader`. Feed the same assigned position to the real `TrackingRules` at 14, 15 and 60 seconds of age. Expect a supported ETA, then only an aged point, then status alone. Capture published views in memory without an HTTP connection.

For `RefreshEtaJobHandler`, inject a fixed `EtaEstimator` and a fake `TrackingUnitOfWork`. Advance the position revision before saving. The older calculation must not overwrite the newer result. Test `DistanceEstimator` separately with the [worked route](../../requirements/acceptance.md#eta-and-support).
