---
name: mermaid
description: Create, edit, validate, or review Mermaid diagrams for architecture, flows, sequences, state machines, entities, timelines, and dependency maps. Use when a Markdown-native technical diagram is requested or when relationships are materially clearer visually.
---

# Mermaid

Choose the smallest diagram type that explains the relationship.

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

## Style

- Prefer top-to-bottom for hierarchy and left-to-right for pipelines.
- Avoid decorative colors unless they encode a documented meaning.
- Split dense diagrams instead of shrinking labels or crossing many edges.
- Use notes sparingly for constraints that cannot fit in labels.
- Keep implementation detail out of context diagrams.

Return a fenced `mermaid` block and a short legend only when the symbols are not self-explanatory.
