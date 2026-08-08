---
name: architecture
description: Design or review software architecture, module boundaries, dependency direction, data flow, deployment shape, and cross-cutting system decisions. Use for new subsystems, structural refactors, service decomposition, component ownership, integration boundaries, or architecture decision records.
---

# Architecture

Design the smallest structure that satisfies the current constraints and remains easy to change.

## Workflow

1. Define the outcome, constraints, quality attributes, and riskiest assumption.
2. Read the current system and find established patterns before proposing new ones.
3. Map responsibilities, data ownership, callers, dependencies, and failure boundaries.
4. Compare two or three viable approaches by simplicity, coupling, reversibility, operational cost, and pattern fit.
5. Recommend one approach and state why it wins for this context.
6. Describe boundaries, dependency direction, contracts, data flow, failure behavior, migration, and rollback.
7. Identify the smallest implementation slices and the verification for each slice.
8. Refute the design with likely change, scale, outage, and partial-migration scenarios.

## Guardrails

- Keep domain policy independent of transport, storage, and vendor SDKs.
- Give each source of truth one clear owner.
- Prefer explicit interfaces at volatile or external boundaries.
- Avoid layers, services, queues, caches, and configuration that solve no current requirement.
- Keep synchronous paths short; make asynchronous delivery semantics explicit.
- Treat observability, security, migrations, and rollback as part of the design.
- Mark facts as observed, inferred, or unknown.

## Deliverable

Lead with the recommendation. Include a compact context map, key decisions and rejected alternatives, interface and data-flow details, risks, rollout steps, and executable verification.
