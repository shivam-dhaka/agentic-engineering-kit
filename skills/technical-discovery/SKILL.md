---
name: technical-discovery
description: Investigate and plan a multi-component feature, migration, integration, or project before implementation. Use for technical discovery, architecture options, repository mapping, cross-service impact, dependency sequencing, risk analysis, estimates, open questions, and implementation-ready project breakdowns.
---

# Technical Discovery

Produce an evidence-backed decision and implementation map. Remain read-only unless the user separately asks for changes.

## Core principles

1. **Doc-first, doc-only.** A discovery produces a document that decides *what* to build. Slicing it into tickets (*how*, and in what order) is a deliberately separate step — never fold ticket creation into a discovery.
2. **Publish where the team actually reads it.** Send the finished document to your team's shared docs tool or tracker — not a file buried in a repo, which holds per-ticket working artifacts, not project intent. This is also why diagrams should render natively in that surface (see the `mermaid` skill) rather than as exported images.
3. **Grounded in real code.** Every reuse claim or new-surface claim cites an exact file path. The document is a record of decisions informed by research, not independent design — never invent options the user didn't surface.
4. **Options in tables, always** — even when one option is obvious, include the rejected option, and mark the choice with a Decision row.
5. **Honest unknowns.** Open questions are surfaced explicitly and left checkable, never buried in prose or silently assumed away.

## Workflow

1. Frame the problem, outcome, non-goals, constraints, and riskiest unknown.
2. Map repositories or modules, entry points, data ownership, contracts, runtime flows, and operational dependencies.
3. Cite exact files, schemas, tests, or documentation for every codebase claim.
4. Separate observed facts, inferences, assumptions, and open questions.
5. Compare two or three approaches by pattern fit, complexity, blast radius, reversibility, migration cost, and operational risk.
6. Recommend one approach and explain why it best fits the evidence.
7. Describe the target flow, data model, contracts, failure behavior, security, observability, migration, and rollback.
8. Break delivery into independently verifiable slices with dependencies and acceptance evidence.
9. Refute the proposal against partial rollout, duplicate delivery, stale data, dependency outage, and rollback scenarios.

Use a diagram only when a flow, sequence, state transition, or ownership map is clearer than prose. Keep diagrams small and label uncertain edges. See the `mermaid` skill for the diagram-set convention.

## When discovery applies

- **Always** for big architectural changes — new services, core data-model or infrastructure changes, cross-team integrations. These also warrant review from senior engineers or an architecture group before committing, shared with enough lead time to actually read it.
- **When the approach is genuinely open** — several viable options, an unclear data model, a new integration.
- **Skip it** when the path is already clear and normal refinement can handle the remaining details.
- Two sizes, same discipline: a **project** discovery (a whole initiative — discovery map plus per-component sections) or a **narrower** discovery (a single design question — a leaner document).

## Document structure

In order: **Goal line → Discovery map → Context (current state / desired state / flow diagram) → Requirements (by role) → Architecture overview (sequence diagram plus a component-role table) → Modelling approach (option tables; data-model sketches with expected-evolution notes) → Per-component sections (scope / auth / performance / non-goals) → Feature-specific deep dive → Known eventual-consistency and edge cases → Open questions → Future evolution → Appendix (codebase references, related prior discoveries).**

- **Discovery map** is the highest-value table — one row per sub-area (mapping later to a cluster of tickets). Three to five rows is healthy; eight or more usually means it's actually two projects.
- **Modelling approach** is where discoveries are won or lost — every decision with more than one viable option gets a table with the rejected option and a Decision row. Sketch data models with expected-evolution notes inline, not as an afterthought.
- **Per option**, name the riskiest assumption and the cheapest way to de-risk it before committing. The Decision row is one recommendation with a stated rationale — never an unranked survey; give rejected options one line each so a later ticket doesn't re-litigate the choice from scratch.
- **Domain touchpoints** (reads from / writes to / publishes / consumes / calls / triggered by) belong in the architecture overview and appendix, grounded in cited files.
- **Open questions** absorb everything partially understood — if this section is empty, the investigation wasn't deep enough.

## Process

1. Clarify scope (sequence, code access, publishing destination) in one round-trip with the requester.
2. Gather references — mirror the shape of prior discoveries where they exist (discovery map, option tables, milestone grouping). Read back any retrospective notes from past discoveries for lessons that apply here.
3. Investigate in parallel across every repository or module involved, then resolve contradictions before drafting. Answer: which components are involved and who owns them, what to reuse, the minimal new surface required, any implicit contracts (access control, consent, validation), and the exact target locations for new code.
4. Draft from a consistent skeleton (structure above). Work in a scratch file first.
5. Self-review against a fixed checklist before publishing — close every gap it surfaces rather than shipping a known contradiction. A useful checklist covers: every claim cited to a file, every option table has a Decision row, every diagram arrow is labeled and every component in a diagram appears in the prose, every open question is genuinely open (not something you could have looked up), no invented options, no ticket creation snuck in, no unresolved contradiction between two sections.
6. Publish to the agreed destination, then suggest ticket-shaping as a distinct next step — don't create tickets as part of the discovery itself.

## After the discovery

The chosen approach becomes tickets in a separate step. Build bottom-up: domain → backend → frontend/consumers. After a phase or project ships, compare the discovery against what actually shipped and capture what the discovery got right or wrong — feed that back into how the next discovery is scoped and reviewed.

## Anti-patterns

1. **Generic discovery** — no file paths means the investigation was skipped.
2. **Wish list** — options listed with no decision. Force a Decision row per table.
3. **Hidden unknowns** — every genuinely open item belongs in Open Questions, not buried in prose.
4. **Unlabeled diagram arrows**, or a component that appears in a diagram but not in the prose (or vice versa).
5. **Inventing options** the user didn't surface, or inventing a new flag/mechanism name.
6. **Creating tickets during discovery** — it's doc-only; ticket creation is a separate step.
7. **Padding** — density over length; a tight document beats a long one. Prefer tables over parallel prose paragraphs.

## Key conventions

1. Doc-first, doc-only — discovery decides *what*; ticketing is a separate step.
2. Publish to the team's shared docs tool or tracker — never the sole copy buried in a repo; diagrams render natively there.
3. Grounded in cited files — a record of researched decisions, not independent design.
4. Options in tables with a Decision row; the rejected option stays visible.
5. Self-review against a fixed checklist before publishing; never publish a known contradiction.
6. Route big architectural changes through a review with senior engineers or an architecture group, with enough lead time to read it.
7. Confirm and apply the receiving team's own conventions (naming, sizing, labels) rather than assuming your own.
