# Tomato Live

See the [local setup](../README.md), [implementation record](implementation_guide.md#implementation-record), [system validation](validation.md) and [deployment runbook](deployment.md) for the running backend.

## Reading order

1. Read the [original problem statement](problem_statement.md) for the evaluator’s contract and scoring.
2. Review the [Software Requirements Specification](requirements/README.md) for product behavior, permissions and performance targets. Follow [order 101](requirements/acceptance.md#order-101) through delivery and check the [boundary cases](requirements/acceptance.md#boundary-cases).
3. Open the [high-level design](high_level_design/README.md) to see how the API, worker and database communicate.
4. Choose one of the [seven module guides](low_level_design/README.md#seven-business-modules) for its class diagram, interfaces and interactions. Start with [Orders and checkout pricing](low_level_design/modules/orders.md).

## Design guide

| Topic | Reference |
| --- | --- |
| Classes and interfaces | [Class ownership index](low_level_design/README.md#class-ownership-index) · [Full Mermaid class diagram](low_level_design/class_diagram.mmd) |
| Requests, responses and errors | [API contracts](low_level_design/contracts.md) |
| Concurrent writes, deadlines and retries | [Transactions and workers](low_level_design/transactions.md) |
| Database | [Full ER diagram](low_level_design/database_design.md) · [16 tables](low_level_design/database_design.md#table-guide) · [Column reference](low_level_design/database_design.md#columns-and-keys) · [Indexes](low_level_design/database_design.md#indexes) |
| Acceptance tests | [Database scenarios](requirements/acceptance.md#database-scenarios) · [Correctness](requirements/acceptance.md#correctness) · [Load and recovery](requirements/acceptance.md#acceptance-runs) |

## Implementation decisions

- PostgreSQL samples `clock_timestamp()` at the guarded write after locking. Expiry wins at equality, even when the request arrived earlier. A later commit does not undo a timely decision.
- Each subscriber has space for one pending snapshot. A slow reader may miss intermediate revisions. Closure replaces any buffered update with cleared live fields, then closes the feed. Reconnection starts at the current authorized snapshot.
- Evaluation uses decimal IDs, USD minor units and a deterministic menu. The first accepted ping establishes presence. The [local guide](../README.md) lists the environment switches and clock tolerances.
- Support uses the LangChain Bedrock adapter, read-only tools and a server-verified response. An unavailable model leaves the grounded fallback available.
- Operators create admins with the seed CLI. Preparation targets are optional. The backend retains receipts, reviews and job history. M13 hosts the public evaluator on Lightsail with Neon. Set an explicit retention policy before accepting real data.
