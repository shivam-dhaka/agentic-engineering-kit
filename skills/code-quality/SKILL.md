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

## Naming

Names should reveal domain meaning, not implementation detail — `pending_orders` beats `filtered_list_2`, and `is_eligible_for_refund` beats `check_flag`. A name that needs a comment to explain it is usually the wrong name. Prefer full words over abbreviations except where the abbreviation is the domain's own vocabulary (an ID, a well-known acronym).

## Function design

- One level of abstraction per function — a function that mixes "validate this field" with "now call the payment gateway" is doing two jobs at two different altitudes.
- Guard clauses over nested conditionals: return or raise early on the invalid case, then let the rest of the function read as the happy path.

```python
# BAD — happy path buried in nesting
def process_order(order):
    if order is not None:
        if order.items:
            if order.customer.is_active:
                return fulfill(order)
            else:
                raise InactiveCustomerError()
        else:
            raise EmptyOrderError()
    else:
        raise ValueError("order required")

# GOOD — guard clauses, flat happy path
def process_order(order):
    if order is None:
        raise ValueError("order required")
    if not order.items:
        raise EmptyOrderError()
    if not order.customer.is_active:
        raise InactiveCustomerError()
    return fulfill(order)
```

- Keep parameter lists short; group related parameters into a value object once they start traveling together across more than one call site.
- A function's name is a promise about what it does and nothing else — if it also logs, mutates a global, or has a side effect the name doesn't mention, either rename it or split it.

## No premature abstraction

Three similar-looking lines are not evidence of a missing abstraction — they're evidence the pattern hasn't been used enough times yet to know what the *real* shared shape is. A helper extracted after two call sites is usually wrong for the third, because the third caller's difference gets forced through a parameter that doesn't generalize cleanly. Prefer duplication until a third or fourth occurrence makes the actual shared contract obvious, then extract with a name that describes what it does, not how many times it's been copy-pasted.

Don't add configuration, feature flags, or extension points for a variation that doesn't exist yet — every unused branch is a maintenance cost with no offsetting benefit, and it makes the actual behavior harder to read because a reader now has to mentally evaluate a condition that never varies in practice.

## Dead code and refactors

When rewriting a function body, remove every parameter, import, branch, and variable the new body no longer needs — don't rename an unused parameter to `_unused` and leave it, and don't add a backwards-compatibility re-export "just in case." If nothing in the codebase calls it, delete it; version control remembers it if it's ever needed again.

## Comment discipline

Code should explain itself through names and structure. A comment is justified only when it captures something the code genuinely cannot express on its own — a non-obvious business constraint, a reason a seemingly-wrong-looking choice is actually correct, a link to the source of a subtle requirement. A comment that restates what the next line does is noise, and noise trains readers to stop reading comments at all, including the ones that matter.

```python
# BAD — restates the code
# increment the counter by one
counter += 1

# GOOD — explains a non-obvious constraint
# The provider's API is eventually consistent for up to 30s after a write,
# so a read-your-write check here would flake; poll with backoff instead.
```

## Key conventions

1. Optimize for the next reader, not for fewer keystrokes now.
2. Guard clauses over nested conditionals.
3. One level of abstraction, one reason to change, per function.
4. Names carry domain meaning; invariants live in types or validation, not comments.
5. Three similar lines beat a premature abstraction — wait for the real shared shape to emerge.
6. No speculative configuration, flags, or extension points for variation that doesn't exist yet.
7. Delete what a refactor makes obsolete — parameters, imports, branches, shims — rather than leaving it inert.
8. Comments explain what code cannot; they never restate it.
