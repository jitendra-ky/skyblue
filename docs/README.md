# Tomato Live

The project is in design. SQL migrations and executable tests will follow during implementation.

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

## Unresolved conflicts

- **Restaurant deadline.** A guarded write happens before expiry but commits after it. The earlier lifecycle description requires timely commit. The [transaction design](low_level_design/transactions.md#lock-order) checks the write time. Which instant decides acceptance?
- **Slow stream.** Must a connected customer receive every intermediate status, or may the [stream buffer](low_level_design/contracts.md#tracking-stream) send only the latest view? Terminal cleanup is required either way.

## Details to confirm

- **Evaluator** — Menu, currency, amount and ID formats, proposed payloads and response codes, including duplicate webhooks. Does `near` seed an online rider? Confirm optional ping metadata, clock skew and backlog limits.
- **Operations** — Admin provisioning, review and stalled-delivery owners, kitchen readiness targets and retention of receipts, reviews, traces and completed jobs.
- **Deployment** — Hosting, stream behavior, database permissions and versions, backup and restore objectives.
