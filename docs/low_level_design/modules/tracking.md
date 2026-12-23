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
| `OrderSnapshotReader` · `readSnapshot(principal, orderId, asOf)` | `SqlOrderSnapshotReader` | Orders and Support | Return the view permitted for one caller, order and observation time. |

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Verify the customer’s relationship to the order on connection and reconnect. |

Assignment, location and order changes arrive through stored facts and [queued work](../transactions.md#job-registry). The estimator does not call other modules’ handlers.

## UML class diagram

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams)

```mermaid
---
config:
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 145
  flowchart:
    nodeSpacing: 24
    rankSpacing: 145
---
classDiagram
    direction TB
    namespace Tracking {
        class TrackOrderHandler {
            +handle()
        }
        class SubscriptionHub {
            +subscribe()
            +publishLatest()
            +unsubscribe()
        }
        class OrderSnapshotReader {
            <<interface>>
            +readSnapshot()
        }
        class OrderStreamReader {
            <<interface>>
            +changedViews()
        }
        class SqlOrderSnapshotReader
        class TrackingRules {
            +visibleTracking()
        }
        class EtaEstimator {
            <<interface>>
            +estimate()
        }
        class DistanceEstimator {
            +estimate()
        }
        class TrackingUnitOfWork {
            <<interface>>
            +inputs()
            +saveIfCurrent()
            +clearIfStale()
        }
        class SqlTrackingUnitOfWork
        class CheckFreshnessJobHandler {
            +run()
        }
        class CheckPickupJobHandler {
            +run()
        }
        class RefreshEtaJobHandler {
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

    HttpRoutes ..> TrackOrderHandler
    TrackOrderHandler --> OrderSnapshotReader
    TrackOrderHandler --> SubscriptionHub
    TrackOrderHandler --> Authorizer
    SubscriptionHub --> OrderStreamReader
    SubscriptionHub --> TrackingRules
    SqlOrderSnapshotReader ..|> OrderSnapshotReader
    SqlOrderSnapshotReader ..|> OrderStreamReader
    SqlOrderSnapshotReader --> TrackingRules
    DistanceEstimator ..|> EtaEstimator
    SqlTrackingUnitOfWork ..|> TrackingUnitOfWork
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

    style TrackOrderHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SubscriptionHub fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OrderSnapshotReader fill:#dcfce7,stroke:#16803c,color:#113E25
    style OrderStreamReader fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlOrderSnapshotReader fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style TrackingRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style EtaEstimator fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DistanceEstimator fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style TrackingUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlTrackingUnitOfWork fill:#e5e7eb,stroke:#64748b,color:#222D3D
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

#### Read a snapshot

[Orders](orders.md#read-an-order), Tracking and [Support](support.md#answer-a-question) all use `OrderSnapshotReader`. Its implementation uses the same visibility rules as the live feed.

#### Publish changes and close the stream

Check immediately after registration to catch a change during setup. Recheck age at send time even during silence. The [slow-stream decision](../../README.md#unresolved-conflicts) remains open.

### Refresh the ETA

Assignment, a new usable position, pickup, a route change or recovery can trigger a refresh. Calculate outside the write lock. Recheck [all input versions](../transactions.md#deadlines-and-derived-results) so a calculation started before pickup cannot restore a trip to the kitchen.

### ETA calculation

`DistanceEstimator` implements the `EtaEstimator` strategy. Start the simulation at 18 km/h and approximate each route leg as 1.2 times the geographic distance. For [order 101](../../requirements/acceptance.md#eta-and-support) the adjusted legs are already in kilometres.

**Arrival = observation time + remaining travel time + remaining service time.**

- For each leg, travel minutes equal `60 × adjusted km / effective km per hour`. Before pickup include the journey to the kitchen, one two-minute pickup allowance and travel to the customer. Include other known stops and their service time once. After pickup drop the completed legs and allowance.
- Keep the original expected pickup for comparison. When that time passes with no reliable revised wait, withhold the ETA. Reject impossible jumps, avoid deriving speed from one noisy pair of points and withhold a precise ETA if stop order materially changes it.
- Use an absolute instant across midnight. Round only for display and never show negative time remaining. Recheck [input versions](../transactions.md#deadlines-and-derived-results) before saving.

### Check position freshness

Use observation age for visibility. [Rider presence](riders.md#lose-and-regain-contact) uses receipt time. A timer never renews GPS or removes an assignment.

### Check expected pickup

Preserve the original expected pickup. A missed estimate alone cannot establish custody.

## Testing in isolation

Give `TrackOrderHandler` an allowing `Authorizer`, a fixed `OrderSnapshotReader` and a real `SubscriptionHub` with a fake `OrderStreamReader`. Feed the same assigned position to the real `TrackingRules` at 14, 15 and 60 seconds of age. Expect a supported ETA, then only an aged point, then status alone. Capture published views in memory without an HTTP connection.

For `RefreshEtaJobHandler`, inject a fixed `EtaEstimator` and a fake `TrackingUnitOfWork`. Advance the position revision before saving. The older calculation must not overwrite the newer result. Test `DistanceEstimator` separately with the [worked route](../../requirements/acceptance.md#eta-and-support).
