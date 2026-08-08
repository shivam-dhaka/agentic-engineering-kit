---
name: code-quality
description: Write, review, simplify, or refactor code for clarity, cohesion, naming, maintainability, testability, and minimal complexity. Use for implementation, code review, cleanup, duplication removal, function or class design, dead-code removal, and maintainability feedback in any language.
---

# Code Quality

Optimize for the next reader while preserving behavior.

## Workflow

1. Establish required behavior and read nearby code before editing.
2. Trace each value and side effect from input to output.
3. Make the smallest change that fully solves the problem.
4. Prefer direct control flow, precise names, narrow responsibilities, and explicit dependencies.
5. Remove imports, parameters, branches, helpers, and compatibility shims made obsolete by the change.
6. Test observable behavior, then re-read the diff for accidental complexity and unsupported claims.

## Review questions

- Can a reader understand the happy path without jumping across unnecessary abstractions?
- Does every function operate at one level of abstraction and have one reason to change?
- Are names based on domain meaning rather than implementation mechanics?
- Are invariants represented by types or validation instead of comments?
- Are side effects visible and isolated?
- Does every abstraction have more value than its indirection cost?
- Do tests cover behavior and meaningful branches rather than implementation trivia?

Prefer three clear similar lines over a premature helper. Add comments only when explaining a non-obvious constraint or decision that code cannot express. Report review findings only when a concrete failure or maintenance cost can be shown.
