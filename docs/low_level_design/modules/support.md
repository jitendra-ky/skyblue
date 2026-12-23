# AI support

[Module overview](../README.md#seven-business-modules) · [Support contract](../contracts.md#support) · [Class index](../README.md#class-ownership-index) · [Full UML](../class_diagram.mmd)

## Purpose and responsibilities

Support answers questions about one authorized order. **Tools supply verified facts. The model proposes wording.** Operations receives delay assessments independently of customer questions.

[Class diagram](#uml-class-diagram) · [Question](#answer-a-question) · [Snapshot tool](#read-the-scoped-snapshot) · [Delay tool](#explain-a-changed-eta) · [Operations](#classify-for-operations)

## Owned classes and interfaces

| Owned types | Responsibility |
| --- | --- |
| `AskSupportHandler` | Bind the question to an authorized order and verify the answer. |
| `SupportTools` | Read the snapshot and delay assessment for the same observation. |
| `DelayRules`, `AssessDelayJobHandler` | Classify evidence for questions and background operations. |
| `SupportModel`, `OpenAIAdapter` | Define and implement the model calls for tool selection and wording. |
| `DelayEvidenceReader` | Read evidence for a particular revision and time. |
| `ToolAuditWriter` | Record restricted [tool metadata](../database_design.md#support_tool_calls). |
| `DelayAssessmentUnitOfWork` | Save a current [operations assessment](../database_design.md#delay_assessments). |
| `SqlSupportRepository` | Implement the evidence reader, audit writer and assessment unit of work. |

## Public interfaces exposed to other modules

Support exposes no interface to other business modules. HTTP invokes `AskSupportHandler` and the shared worker runs `AssessDelayJobHandler`. The [read-only tools](../contracts.md#tool-calls) are internal to Support.

## External dependencies and their owning modules

| Owning module | Dependency | Purpose |
| --- | --- | --- |
| [Identity](identity.md#public-interfaces-exposed-to-other-modules) | `Authorizer` | Check the actor’s access to the explicit order. |
| [Tracking](tracking.md#public-interfaces-exposed-to-other-modules) | `OrderSnapshotReader` | Read the permitted order view at the chosen observation time. |

The model provider is external to the application. Support owns `OpenAIAdapter` and accesses it through `SupportModel`.

## UML class diagram

**Blue** internal class or local interface · **Green** public interface · **Orange** external dependency · **Grey** infrastructure implementation · [UML key](../README.md#reading-the-diagrams)

```mermaid
---
config:
  class:
    hideEmptyMembersBox: true
    nodeSpacing: 24
    rankSpacing: 105
  flowchart:
    nodeSpacing: 24
    rankSpacing: 105
---
classDiagram
    direction TB
    namespace Jobs {
        class JobRunner {
            +runOnce()
            +recoverExpired()
        }
        class UnitOfWork {
            <<interface>>
            +schedule()
            +begin()
            +commit()
            +rollback()
        }
    }
    namespace Tracking {
        class OrderSnapshotReader {
            <<interface>>
            +readSnapshot()
        }
    }
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize()
        }
    }
    namespace Http {
        class HttpRoutes {
            +dispatch()
            +stream()
        }
    }
    namespace Support {
        class AskSupportHandler {
            +handle()
        }
        class SupportTools {
            +getOrderSnapshot()
            +getDelayAssessment()
        }
        class DelayRules {
            +assessDelay()
        }
        class SupportModel {
            <<interface>>
            +requestTools()
            +explain()
        }
        class OpenAIAdapter {
            +requestTools()
            +explain()
        }
        class DelayEvidenceReader {
            <<interface>>
            +readAt()
        }
        class ToolAuditWriter {
            <<interface>>
            +recordCall()
        }
        class DelayAssessmentUnitOfWork {
            <<interface>>
            +saveAssessmentIfCurrent()
        }
        class SqlSupportRepository
        class AssessDelayJobHandler {
            +run()
        }
    }

    HttpRoutes ..> AskSupportHandler
    AskSupportHandler --> Authorizer
    AskSupportHandler --> SupportTools
    AskSupportHandler --> SupportModel
    AskSupportHandler --> ToolAuditWriter
    SupportTools --> OrderSnapshotReader
    SupportTools --> DelayEvidenceReader
    SupportTools --> DelayRules
    OpenAIAdapter ..|> SupportModel
    SqlSupportRepository ..|> DelayEvidenceReader
    SqlSupportRepository ..|> ToolAuditWriter
    SqlSupportRepository ..|> DelayAssessmentUnitOfWork
    JobRunner ..> AssessDelayJobHandler
    AssessDelayJobHandler --> DelayEvidenceReader
    AssessDelayJobHandler --> DelayRules
    AssessDelayJobHandler --> DelayAssessmentUnitOfWork
    DelayAssessmentUnitOfWork --|> UnitOfWork

    style AskSupportHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SupportTools fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DelayRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SupportModel fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style OpenAIAdapter fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style DelayEvidenceReader fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style ToolAuditWriter fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DelayAssessmentUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SqlSupportRepository fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style AssessDelayJobHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style HttpRoutes fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style Authorizer fill:#ffedd5,stroke:#c25b0c,color:#582902
    style OrderSnapshotReader fill:#ffedd5,stroke:#c25b0c,color:#582902
    style JobRunner fill:#e5e7eb,stroke:#64748b,color:#222D3D
    style UnitOfWork fill:#ffedd5,stroke:#c25b0c,color:#582902
```

## Use-case walkthroughs

### Answer a question

Bind the verified actor and explicit order before any model call. Enforce the [required tools](../contracts.md#tool-calls) even when the model omits them. Audit each call using restricted metadata. Keep model calls outside database transactions.

<details>
<summary>Sequence · Answer from verified facts or fall back</summary>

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
    box rgb(219,234,254) Support
        participant Q as AskSupportHandler
        participant M as SupportModel
        participant T as SupportTools
        participant W as ToolAuditWriter
    end
    box rgb(255,237,213) Identity
        participant A as Authorizer
    end
    H->>Q: handle(principal, question)
    Q->>A: authorize(principal, ask, relation)
    A-->>Q: Access decision for explicit order
    break Missing scope or denied
        Q-->>H: Reject without tools or model calls
    end
    Q->>M: requestTools(question)
    M-->>Q: Proposed calls or model unavailable
    loop Initial pass and at most one refresh on change
        Q->>T: getOrderSnapshot(scope)
        T-->>Q: Authorized snapshot or failure
        Q->>W: recordCall(snapshot metadata)
        W-->>Q: Audit outcome
        break Cannot verify current order
            Q-->>H: 503 if unavailable, no disclosure if access lost
        end
        opt Delay or combined question
            Q->>T: getDelayAssessment(scope, snapshot)
            T-->>Q: Supported explanation or insufficient evidence
            Q->>W: recordCall(assessment metadata)
            W-->>Q: Audit outcome
        end
        opt Model available
            Q->>M: explain(facts)
            M-->>Q: Proposed wording or failure
        end
        Q->>A: authorize(principal, ask, relation)
        A-->>Q: Current access
        break Authorization lost
            Q-->>H: Withhold answer
        end
        Q->>T: getOrderSnapshot(scope)
        T-->>Q: Latest revision and freshness or unavailable
        Q->>W: recordCall(recheck metadata)
        break Recheck failed or access lost
            Q-->>H: Unavailable or denied, no stale answer
        end
        break Stable verified facts
            Q-->>H: Checked wording or factual fallback
        end
        Note over Q,T: Changed facts allow one refresh only
    end
    Q-->>H: Latest verified facts only if still changing after refresh
```

</details>

#### Read the scoped snapshot

Use the same [authorized view](tracking.md#read-a-snapshot) as Tracking. Never let a question, note or model response change the bound scope.

<details>
<summary>Sequence · Get order facts for a tool call</summary>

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
    box rgb(219,234,254) Support
        participant Q as AskSupportHandler
        participant T as SupportTools
    end
    box rgb(255,237,213) Tracking
        participant S as OrderSnapshotReader
    end
    Q->>T: getOrderSnapshot(scope)
    Note over T,S: Short read for the bound order and observation time
    T->>S: readSnapshot(principal, orderId, asOf)
    S-->>T: Authorized view, access lost or unavailable
    alt Current permitted view
        T-->>Q: Verified facts without exact GPS or unrelated deliveries
    else Denied or failed
        T-->>Q: No usable snapshot
    end
```

</details>

### Explain a changed ETA

For [order 101](../../requirements/acceptance.md#eta-and-support), the first ETA was 12:23. Pickup added two minutes and travel increased by five. The new ETA at 12:15 is 12:30. Explain a seven-minute forecast change without promising a deadline or blaming traffic.

<details>
<summary>Sequence · Assess the change at the snapshot revision</summary>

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
    box rgb(219,234,254) Support
        participant Q as AskSupportHandler
        participant T as SupportTools
        participant D as DelayEvidenceReader
        participant R as DelayRules
    end
    Q->>T: getDelayAssessment(scope, snapshot)
    T->>D: readAt(orderId, revision, asOf)
    D-->>T: Matching evidence or unavailable
    alt Matching observation
        T->>R: assessDelay(snapshot, evidence, asOf)
        R-->>T: Stage, measured changes and supported contributors
        alt First ETA exists
            T-->>Q: Compare forecast or actual delivery with first ETA
        else No baseline
            T-->>Q: Current stage and measured wait only
        end
    else No comparable evidence
        T-->>Q: Omit disputed causes, keep verified order facts
    end
    Note over Q,R: Read only. No operational assessment write.
```

</details>

The [delay code table](../contracts.md#delay-evidence) defines each reason. A tracking gap alone cannot explain a delivery delay.

### Classify for operations

A milestone, search outcome, estimate or time boundary can trigger the job. It uses the same rules as the tools. It makes no model calls and never schedules itself.

<details>
<summary>Sequence · Guard an operations assessment</summary>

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
    box rgb(219,234,254) Support
        participant C as AssessDelayJobHandler
        participant D as DelayEvidenceReader
        participant R as DelayRules
        participant W as DelayAssessmentUnitOfWork
    end
    J->>C: run(claim)
    C->>D: readAt(orderId, revision, asOf)
    D-->>C: Evidence for the current observation or unavailable
    break No verifiable observation
        C-->>J: Retry without replacing prior assessment
    end
    C->>R: assessDelay(snapshot, evidence, asOf)
    R-->>C: Evidence-based assessment
    C->>W: begin()
    C->>W: saveAssessmentIfCurrent(assessment)
    W-->>C: Staged or superseded by newer facts
    alt Current claim
        Note over C,W: Commit completion and any current assessment together
        C-->>J: Saved or stale result discarded
    else Lost claim
        C->>W: rollback()
        C-->>J: No result published
    end
```

</details>

## Testing in isolation

Keep `AskSupportHandler`, `SupportTools` and `DelayRules` real. Use an allowing `Authorizer`, readers fixed at the same revision and observation time, a recording `ToolAuditWriter` and a `SupportModel` double that times out. Ask why the ETA changed. Verify both required tool calls and their audit records. The fallback may report the supported seven-minute shift and must omit unsupported causes.

Repeat with a denying authorizer. Expect no model or tool calls. For `AssessDelayJobHandler`, give the fake `DelayAssessmentUnitOfWork` a newer revision and verify that the older assessment cannot replace it.
