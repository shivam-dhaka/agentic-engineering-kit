---
name: error-handling
description: Design, implement, or review exceptions, result types, retries, validation failures, boundary error mapping, cleanup, fallbacks, and failure observability. Use when code catches, raises, returns, retries, suppresses, translates, or recovers from errors.
---

# Error Handling

Make failures explicit, actionable, and owned by the layer that can interpret them.

## Workflow

1. Classify failures as invalid input, expected domain outcome, transient dependency failure, permanent dependency failure, or programming defect.
2. Handle a failure only where the code can add context, translate it for a boundary, retry it safely, compensate, or recover.
3. Preserve the original cause when translating errors.
4. Define what callers observe: status, code, message, retryability, and side effects.
5. Log once at the owning boundary with useful context and without secrets.
6. Test each recovery and propagation branch, including cleanup and partial completion.

## Rules

- Catch the narrowest useful exception type; never use a bare catch.
- Do not return success, empty data, or a default after an unknown failure.
- Retry only transient failures, with a limit and backoff, and only when the operation is idempotent or deduplicated.
- Separate user-safe messages from diagnostic detail.
- Use deterministic cleanup constructs for resources and locks.
- Preserve cancellation and interruption semantics.
- Treat malformed boundary input as a permanent request failure, not an endlessly retried job.
- Make partial failure and compensation behavior explicit for multi-step operations.

Avoid speculative defensive branches for impossible program states. If an invariant can fail, enforce it where the invalid state originates.
