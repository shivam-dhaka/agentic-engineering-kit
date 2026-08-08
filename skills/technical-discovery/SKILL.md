---
name: technical-discovery
description: Investigate and plan a multi-component feature, migration, integration, or project before implementation. Use for technical discovery, architecture options, repository mapping, cross-service impact, dependency sequencing, risk analysis, estimates, open questions, and implementation-ready project breakdowns.
---

# Technical Discovery

Produce an evidence-backed decision and implementation map. Remain read-only unless the user separately asks for changes.

## Workflow

1. Frame the problem, outcome, non-goals, constraints, and riskiest unknown.
2. Map repositories or modules, entry points, data ownership, contracts, runtime flows, and operational dependencies.
3. Cite exact files, schemas, tests, or documentation for codebase claims.
4. Separate observed facts, inferences, assumptions, and open questions.
5. Compare two or three approaches by pattern fit, complexity, blast radius, reversibility, migration cost, and operational risk.
6. Recommend one approach and explain why it best fits the evidence.
7. Describe the target flow, data model, contracts, failure behavior, security, observability, migration, and rollback.
8. Break delivery into independently verifiable slices with dependencies and acceptance evidence.
9. Refute the proposal against partial rollout, duplicate delivery, stale data, dependency outage, and rollback scenarios.

Use Mermaid only when a flow, sequence, state transition, or ownership map is clearer than prose. Keep diagrams small and label uncertain edges.

## Deliverable

Lead with the recommendation. Include scope, current-state evidence, target design, options and tradeoffs, implementation sequence, test strategy, rollout and rollback, risks, and unresolved questions. Do not fabricate estimates or decisions that require stakeholder input.
