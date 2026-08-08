---
name: api-design
description: Design or review REST, GraphQL, RPC, webhook, and event APIs, including resources, operations, schemas, errors, pagination, idempotency, compatibility, authorization, and versioning. Use when adding or changing endpoints, resolvers, mutations, public contracts, callbacks, or client-facing payloads.
---

# API Design

Design from caller needs and stable domain concepts, not from current storage shapes.

## Workflow

1. Identify callers, use cases, trust boundaries, latency needs, and compatibility constraints.
2. Inspect neighboring APIs and reuse their naming, envelope, pagination, and error conventions.
3. Define operations and schemas with required fields explicit and nullability intentional.
4. Specify validation, authorization, idempotency, concurrency, and retry behavior.
5. Define success and failure responses, including machine-readable error codes.
6. Check backward compatibility for every field or behavior change.
7. Test the contract from a caller's perspective, including malformed, duplicate, stale, empty, and unauthorized requests.

## Contract rules

- Use nouns for resources and verbs only when the operation is not ordinary resource manipulation.
- Keep transport types separate from domain models.
- Reject invalid input at the boundary with actionable errors.
- Authenticate the caller and authorize the requested resource or action separately.
- Make create-like retryable operations idempotent when duplication is costly.
- Use stable cursors for mutable collections; define ordering explicitly.
- Additive optional fields are usually safer than changing existing meaning.
- Never expose secrets, stack traces, or storage implementation details.
- Document rate limits, timeouts, delivery guarantees, and eventual consistency where relevant.

## Review output

Provide the proposed contract, key decisions, compatibility impact, error table, security notes, and contract-test cases. Call out unresolved choices rather than inventing defaults.
