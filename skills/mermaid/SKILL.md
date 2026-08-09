---
name: mermaid
description: Create, edit, validate, or review Mermaid diagrams for architecture, flows, sequences, state machines, entities, timelines, and dependency maps. Use when a Markdown-native technical diagram is requested or when relationships are materially clearer visually.
---

# Mermaid

Choose the smallest diagram type that explains the relationship. Mermaid's advantage over an image-export diagramming tool is that it renders natively wherever Markdown renders — a docs tool, an issue tracker, a code host — so the diagram stays live and editable where the team actually reads it, with no separate render-and-attach step.

## Selection

- Use `flowchart` for components, decisions, ownership, and dependencies.
- Use `sequenceDiagram` for ordered interactions and failure paths.
- Use `stateDiagram-v2` for lifecycle states and transitions.
- Use `erDiagram` for entities and cardinality.
- Use `timeline` only for genuinely time-based milestones.

## Construction

1. Write one sentence describing the question the diagram must answer.
2. Limit the diagram to concepts needed for that answer.
3. Use short stable ASCII identifiers and human-readable labels.
4. Quote labels containing punctuation, parentheses, operators, or line breaks.
5. Label meaningful edges and show direction consistently.
6. Include alternate or failure paths only when they affect the decision.
7. Validate syntax with the available Mermaid renderer when possible.
8. Check that the diagram still communicates in plain text and does not contradict the prose.

## The diagram set

A non-trivial design ships a numbered set of diagrams, not loose files scattered through the doc. Numbers define reading order; together they form a guided tour:

| # | Type | Shows | When to include |
|---|---|---|---|
| 00 | `flowchart` | System context — components, data stores, queues, external systems | Always |
| 01–0N | `sequenceDiagram` | Cross-component flows: happy path first, then variants, then failure/retry, then idempotency/dedup | Always (happy path + failure at minimum) |
| 0N+ | `sequenceDiagram` | Internal flow of one component (entry point → service → ports → adapters) | When a component's internal design is itself a decision |
| 0N+ | `flowchart` | Data contracts — per-field mapping rules, with decision diamonds for branching logic | When field-level mapping is the hard part |
| NN (last) | `stateDiagram-v2` | Entity status lifecycle with triggers and terminal states | Whenever the design introduces a status field |

Extension: `.mmd`, one diagram per file, filed next to the document they support with a `README.md` gallery (below).

## File and header conventions

Use Mermaid's frontmatter `title:` to name and cross-reference each diagram:

```mermaid
---
title: Order Fulfillment — Happy Path (TASK-2923, Section 11.2)
---
sequenceDiagram
```

- **Filename**: `NN-kebab-id.mmd` (e.g. `01-order-fulfillment-happy-path.mmd`) — it names the diagram's place in the set.
- **`title:`**: `<Feature> — <Aspect>`, with a ticket key and/or a section reference in parentheses.
- **Label line breaks use `<br/>`**, not `\n`.

## Element vocabulary

Semantics come from element type and shape, never from color:

| Element | Mermaid shape | Example |
|---|---|---|
| Our component | rectangle `["..."]` | `BE["order service"]` |
| Database | cylinder `[("...")]` | `DB[("Postgres<br/>orders")]` |
| Queue (message bus or task queue) | hexagon `{{"..."}}` | `Q{{"queue<br/>ORDER_CREATED"}}` |
| External system we call | stadium `("...")` | `Pay("payments provider<br/>api.example.com")` |
| Downstream system we reach indirectly | subroutine `[["..."]]` | `Warehouse[["warehouse system"]]` |
| Human | circle `(("..."))` | `Cust(("customer"))` |
| Our boundary | `subgraph Ours ... end` | wrap everything we own |

Node ids are short PascalCase; the quoted label carries the real name. Lay the flowchart out `LR` or `TD` in dependency-flow order.

`sequenceDiagram` has no shape vocabulary of its own — recover the semantics two ways:
- **`actor` for humans, `participant` for everything else**, with the element type folded into the label: `participant Q as "queue<br/>ORDER_CREATED"`, `participant DB as "Postgres<br/>orders"`.
- **`box` groups your own boundary** (kept colorless): `box Ours` … `end` for your components, a second `box External` … `end` for third-party systems.

Declare all participants at the top, in left-to-right flow order.

## Arrow semantics

- **Sequence**: `->>` for a request, `-->>` for a response/return, a self-message (`Svc->>Svc:`) for an internal step worth calling out. Use `activate`/`deactivate` sparingly, only when the lifeline clarifies something.
- **Flowchart**: `-->` for a primary dependency, `-.->` for a secondary or read-only dependency (label it: `Svc -.->|read order (GraphQL)| BE`).
- **Labels carry real names** — actual operation names, topic names, endpoints, field names, not "send data" or "process". A diagram with generic labels documents nothing; with real names it doubles as an implementation contract.
- Multi-line labels via `<br/>`: the action on line 1, the payload/qualifier on line 2.

## Notes discipline

Notes are where the design thinking lives. `sequenceDiagram` and `stateDiagram-v2` support `Note over A,B: …` / `Note right of A: …`. `flowchart` has no note primitive — use a dedicated node (`OPEN1["OPEN: retry policy undecided"]`) or a `%%` source comment.

Four legitimate uses:

1. **Open decisions** — the options and where they're tracked in the surrounding document. Anything marked as an open issue in a diagram must also appear in the document's open-questions list — the diagram surfaces it, the list tracks it to resolution.
2. **Invariants** — constraints the implementation must honor (e.g. "the same idempotency key MUST be used for both requests").
3. **Cross-references to sibling diagrams by number** — "when the payload has a field with no upstream source, see 03-fallback-path".
4. **Requirement traceability** — a short pointer back to the requirement or section the arrow satisfies.

Notes are not for restating what the arrows already show.

## State machines

```mermaid
stateDiagram-v2
  [*] --> PENDING: insert before external call<br/>(unique on idempotency key)
  PENDING --> FAILED: validation / auth / downstream error
  FAILED --> PENDING: retry<br/>(attempt lock)
  PENDING --> SUCCEEDED: downstream 2xx
  SUCCEEDED --> [*]
  note right of FAILED
    Re-delivery of the same event is idempotent —
    the PENDING insert is keyed on the idempotency key.
  end note
```

- `[*]` marks entry and terminal states; every enum value in the status field appears as a state.
- Transition labels: trigger on line 1, guard/mechanism on line 2 (`<br/>`).
- Terminal and loop-back states get a note explaining idempotent re-entry — what happens if the same event is delivered twice.
- Mandatory whenever the design introduces a status field: it forces the "can we get from FAILED back to PENDING?" question during design instead of during a bug report.

## Styling

Minimal and uniform — no themes, no custom colors. Semantics come from shape and structure. If a diagram needs color to be understood, it has too much in it — split it.

## README gallery index

Every diagram set ships a `README.md` that embeds each diagram as a fenced ` ```mermaid ` block, so the README itself renders as a live gallery wherever Markdown renders, plus an index table mapping each diagram to the section it illustrates:

```markdown
# [Feature] — Flow Diagrams ([TICKET])

Diagrams for every flow in the [design doc](<relative-path>). Section references point into that document.

## Index

| # | File | Type | Flow | Doc section |
|---|---|---|---|---|
| 00 | `00-context.mmd` | flowchart | System context | 6.1 |
| ... |

## 00 — System context (6.1)
​```mermaid
<contents of 00-context.mmd>
​```
```

The index table is the contract between diagrams and document — every diagram maps to the section(s) it illustrates.

## Rendering and verification

Mermaid's payoff is that the native preview *is* the verification step — no separate render artifact to keep in sync. Confirm the diagram renders in at least one native surface (your docs tool, issue tracker, or code host — any Markdown renderer with Mermaid support) before calling it done. If none is available, use a local renderer (`mmdc -i NN-topic.mmd -o /tmp/out.svg`, via the Mermaid CLI) or the Mermaid Live Editor — a clean render means valid syntax. A `.mmd` file that doesn't render is worse than no diagram.

## Key conventions

1. Numbered set, not loose files — `NN-topic.mmd` in reading order: context → happy path → variants/failures → component-level → state machine.
2. `title:` frontmatter always set, carrying a ticket key and/or section reference.
3. Semantic element types — flowchart shapes for context (cylinder = database, hexagon = queue, stadium = external system, subroutine = downstream system, `subgraph` for your own boundary); sequence encodes type in participant labels plus `box` grouping for your boundary.
4. Real names on arrows — actual operations, topics, endpoints, fields; never "send data".
5. `-.->` for read-only or secondary dependencies in flowcharts.
6. Notes carry decisions, invariants, cross-references, and requirement traceability — open issues mirror the document's open-questions list.
7. A `stateDiagram-v2` for every status field, with idempotent re-entry notes on terminal states.
8. README embeds diagrams as fenced Mermaid blocks for a live gallery, plus an index table mapping each to its document section.
9. `<br/>` for label line breaks, not `\n`.
10. Verify the diagram renders natively (or via a Mermaid CLI) before calling it done.
