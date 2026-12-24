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
| `SupportModel`, `BedrockAdapter` | Define and implement the model calls for tool selection and wording. |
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

The model provider is external to the application. Support owns `BedrockAdapter` and accesses it through `SupportModel`.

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
    namespace Tracking {
        class OrderSnapshotReader {
            <<interface>>
            +readSnapshot(principal: Principal, orderId: Int64, asOf: Instant) OrderSnapshot?
        }
    }
    namespace Identity {
        class Authorizer {
            <<interface>>
            +authorize(principal: Principal, action: Action, relation: Relation) Boolean
        }
    }
    namespace Support {
        class AskSupportHandler {
            +handle(principal: Principal, question: SupportQuestion) SupportAnswer
        }
        class SupportTools {
            +getOrderSnapshot(scope: SupportScope) SupportSnapshot
            +getDelayAssessment(scope: SupportScope, snapshot: SupportSnapshot) DelayAssessment?
        }
        class DelayRules {
            +assessDelay(snapshot: SupportSnapshot, evidence: DelayEvidence, asOf: Instant) DelayAssessment
        }
        class SupportModel {
            <<interface>>
            +requestTools(question: String) ToolRequest[]
            +explain(facts: SupportFacts) String
        }
        class DelayEvidenceReader {
            <<interface>>
            +readAt(orderId: Int64, revision: Int64, asOf: Instant) DelayEvidence?
        }
        class ToolAuditWriter {
            <<interface>>
            +recordCall(call: ToolCall) AuditResultTBD
        }
        class DelayAssessmentUnitOfWork {
            <<interface>>
            +saveAssessmentIfCurrent(assessment: DelayAssessment) Boolean
        }
        class AssessDelayJobHandler {
            +run(claim: JobClaim) JobOutcome
        }
    }
    namespace Jobs {
        class JobRunner {
            +runOnce(queue: QueueName) None
            +recoverExpired(now: Instant) None
        }
        class UnitOfWork {
            <<interface>>
            +schedule(job: Job) None
            +begin() None
            +commit() None
            +rollback() None
        }
    }
    namespace Http {
        class HttpRoutes {
            +dispatch(request: HttpRequest) HttpResponse
            +stream(request: HttpRequest) EventStream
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
    JobRunner ..> AssessDelayJobHandler
    AssessDelayJobHandler --> DelayEvidenceReader
    AssessDelayJobHandler --> DelayRules
    AssessDelayJobHandler --> DelayAssessmentUnitOfWork
    DelayAssessmentUnitOfWork --|> UnitOfWork

    note for OrderSnapshotReader "OrderSnapshotReader<br/>Implemented by: Tracking.SqlOrderSnapshotReader"
    note for Authorizer "Authorizer<br/>Implemented by: Identity.AccessRules"
    note for SupportModel "SupportModel<br/>Implemented by: Support.BedrockAdapter"
    note for DelayEvidenceReader "DelayEvidenceReader<br/>Implemented by: Support.SqlSupportRepository"
    note for ToolAuditWriter "ToolAuditWriter<br/>Implemented by: Support.SqlSupportRepository"
    note for DelayAssessmentUnitOfWork "DelayAssessmentUnitOfWork<br/>Implemented by: Support.SqlSupportRepository"

    style AskSupportHandler fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SupportTools fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DelayRules fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style SupportModel fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DelayEvidenceReader fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style ToolAuditWriter fill:#dbeafe,stroke:#2563eb,color:#102A4C
    style DelayAssessmentUnitOfWork fill:#dbeafe,stroke:#2563eb,color:#102A4C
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
    H->>Q: handle(principal: Principal,<br/>question: SupportQuestion) : SupportAnswer
    Q->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = ask
    A-->>Q: Access decision for explicit order
    break Missing scope or denied
        Q-->>H: Reject without tools or model calls
    end
    Q->>M: requestTools(question: String) : ToolRequest[]<br/>question = scoped question text
    M-->>Q: Proposed calls or model unavailable
    loop Initial pass and at most one refresh on change
        Q->>T: getOrderSnapshot(scope: SupportScope)<br/>: SupportSnapshot
        T-->>Q: Authorized snapshot or failure
        Q->>W: recordCall(call: ToolCall) : AuditResultTBD<br/>call = snapshot metadata
        W-->>Q: Audit outcome
        break Cannot verify current order
            Q-->>H: 503 if unavailable, no disclosure if access lost
        end
        opt Delay or combined question
            Q->>T: getDelayAssessment(scope: SupportScope,<br/>snapshot: SupportSnapshot) : DelayAssessment?
            T-->>Q: Supported explanation or insufficient evidence
            Q->>W: recordCall(call: ToolCall) : AuditResultTBD<br/>call = assessment metadata
            W-->>Q: Audit outcome
        end
        opt Model available
            Q->>M: explain(facts: SupportFacts) : String
            M-->>Q: Proposed wording or failure
        end
        Q->>A: authorize(principal: Principal,<br/>action: Action, relation: Relation) : Boolean<br/>action = ask
        A-->>Q: Current access
        break Authorization lost
            Q-->>H: Withhold answer
        end
        Q->>T: getOrderSnapshot(scope: SupportScope)<br/>: SupportSnapshot
        T-->>Q: Latest revision and freshness or unavailable
        Q->>W: recordCall(call: ToolCall) : AuditResultTBD<br/>call = recheck metadata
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
    Q->>T: getOrderSnapshot(scope: SupportScope)<br/>: SupportSnapshot
    Note over T,S: Short read for the bound order and observation time
    T->>S: readSnapshot(principal: Principal,<br/>orderId: Int64, asOf: Instant)<br/>: OrderSnapshot?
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
    Q->>T: getDelayAssessment(scope: SupportScope,<br/>snapshot: SupportSnapshot) : DelayAssessment?
    T->>D: readAt(orderId: Int64, revision: Int64,<br/>asOf: Instant) : DelayEvidence?
    D-->>T: Matching evidence or unavailable
    alt Matching observation
        T->>R: assessDelay(snapshot: SupportSnapshot,<br/>evidence: DelayEvidence, asOf: Instant)<br/>: DelayAssessment
        R-->>T: Stage, measured changes and supported contributors
        alt First ETA exists
            T-->>Q: Compare forecast or actual delivery with first ETA
        else No baseline
            T-->>Q: Current stage and measured wait only
        end
    else No comparable evidence
        T-->>Q: No assessment, keep verified order facts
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
    J->>C: run(claim: JobClaim) : JobOutcome
    C->>D: readAt(orderId: Int64, revision: Int64,<br/>asOf: Instant) : DelayEvidence?
    D-->>C: Evidence for the current observation or unavailable
    break No verifiable observation
        C-->>J: Retry without replacing prior assessment
    end
    C->>R: assessDelay(snapshot: SupportSnapshot,<br/>evidence: DelayEvidence, asOf: Instant)<br/>: DelayAssessment
    R-->>C: Evidence-based assessment
    C->>W: begin() : None
    C->>W: saveAssessmentIfCurrent(assessment: DelayAssessment)<br/>: Boolean
    W-->>C: True if staged, false if superseded
    alt Current claim
        Note over C,W: Commit completion and any current assessment together
        C-->>J: Saved or stale result discarded
    else Lost claim
        C->>W: rollback() : None
        C-->>J: No result published
    end
```

</details>

## Testing in isolation

Keep `AskSupportHandler`, `SupportTools` and `DelayRules` real. Use an allowing `Authorizer`, readers fixed at the same revision and observation time, a recording `ToolAuditWriter` and a `SupportModel` double that times out. Ask why the ETA changed. Verify both required tool calls and their audit records. The fallback may report the supported seven-minute shift and must omit unsupported causes.

Repeat with a denying authorizer. Expect no model or tool calls. For `AssessDelayJobHandler`, give the fake `DelayAssessmentUnitOfWork` a newer revision and verify that the older assessment cannot replace it.
