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
- Keep transport types separate from domain models — a request/response DTO is not the domain entity, even when the fields overlap today.
- Reject invalid input at the boundary with actionable errors.
- Authenticate the caller and authorize the requested resource or action separately; authorization failures and validation failures are different error classes.
- Make create-like retryable operations idempotent when duplication is costly.
- Use stable cursors for mutable collections; define ordering explicitly.
- Additive optional fields are usually safer than changing existing meaning.
- Never expose secrets, stack traces, or storage implementation details.
- Document rate limits, timeouts, delivery guarantees, and eventual consistency where relevant.

## GraphQL naming and shape

```graphql
# Mutations: verb + noun
mutation createOrder($data: CreateOrderInput!) { ... }
mutation updateBillingProfile($data: UpdateBillingProfileInput!) { ... }
mutation deleteNotification($notificationId: ID!) { ... }

# Queries: get (single) / list (multiple)
query getOrder($orderId: ID!) { ... }
query listOrders($limit: Int, $offset: Int) { ... }

# Input types: Action + Entity + Input
input CreateOrderInput { ... }
input UpdateBillingProfileInput { ... }

# Result types: Action + Entity + Result
type CreateOrderResult { ... }
type UpdateBillingProfileResult { ... }
```

Required fields come first in an input type; optional fields carry explicit defaults:

```python
@strawberry.input
class CreateOrderInput:
    customer_id: str
    line_items: list[LineItemInput]

    notes: str | None = None
    is_gift: bool = False
```

Mutation results carry a uniform envelope so callers branch on `ok` before touching the payload:

```python
@strawberry.type
class MutationResult:
    ok: bool
    error_message: str | None = None

@strawberry.type
class CreateOrderResult(MutationResult):
    order_id: str | None = None
```

Resolvers check authorization first, validate second, and translate every failure mode into the result envelope rather than letting an exception surface as an opaque `500`:

```python
async def create_order_resolver(data: CreateOrderInput, info: Info) -> CreateOrderResult:
    try:
        await authorize_create_order(info, customer_id=data.customer_id)
    except Forbidden as error:
        return CreateOrderResult(ok=False, error_message=error.error_code)

    if not data.line_items:
        return CreateOrderResult(ok=False, error_message="MISSING_LINE_ITEMS")

    try:
        order = await order_service.create_order(data.to_command())
    except OrderAlreadyExistsError:
        return CreateOrderResult(ok=False, error_message="ORDER_ALREADY_EXISTS")
    except Exception as error:
        logger.error("Error creating order", exc_info=error)
        return CreateOrderResult(ok=False, error_message="INTERNAL_ERROR")

    return CreateOrderResult(ok=True, order_id=order.order_id)
```

Error codes are `UPPER_SNAKE_CASE` and grouped by class so a caller can branch on the shape, not the string: `FORBIDDEN`/`UNAUTHORIZED` for authorization, `MISSING_<FIELD>`/`INVALID_<FIELD>_FORMAT` for validation, `<ENTITY>_NOT_FOUND`/`<ENTITY>_ALREADY_EXISTS`/`INVALID_<ENTITY>_STATE` for business rules, `INTERNAL_ERROR`/`SERVICE_UNAVAILABLE` for the system class.

## REST resource design

```
GET    /api/v1/orders              # List orders
POST   /api/v1/orders              # Create order
GET    /api/v1/orders/{id}         # Get order
PUT    /api/v1/orders/{id}         # Update order (full replace)
PATCH  /api/v1/orders/{id}         # Update order (partial)
DELETE /api/v1/orders/{id}         # Delete order

# Nested resources for relationships
GET    /api/v1/customers/{id}/orders

# Actions as sub-resources when CRUD doesn't fit
POST   /api/v1/orders/{id}/cancel
POST   /api/v1/notifications/{id}/resend
```

Status codes follow the operation: `200` for a successful read or update, `201` for a create (with a `Location` header or the created resource in the body), `204` for a delete with no body, `400` for malformed input, `401`/`403` for authentication/authorization, `404` for a missing resource, `409` for a conflicting state.

## Pagination

Offset pagination is simplest and fine for small, mostly-static collections; cap the page size server-side regardless of what the caller requests:

```python
@strawberry.type
class PaginatedOrdersResult:
    orders: list[OrderType]
    total_count: int
    limit: int
    offset: int
    has_more: bool

async def list_orders_resolver(pagination: PaginationInput, info: Info) -> PaginatedOrdersResult:
    orders, total = await order_service.list_orders(
        limit=min(pagination.limit, 100),
        offset=pagination.offset,
    )
    return PaginatedOrdersResult(
        orders=[OrderType.from_domain(o) for o in orders],
        total_count=total,
        limit=pagination.limit,
        offset=pagination.offset,
        has_more=pagination.offset + len(orders) < total,
    )
```

Cursor pagination is required once the collection is large or mutates while being paged — offsets shift under concurrent writes and silently skip or duplicate rows:

```python
@strawberry.type
class PaginatedOrdersResult:
    orders: list[OrderType]
    page_info: PageInfo

@strawberry.type
class PageInfo:
    has_next_page: bool
    end_cursor: str | None
```

## Filtering, sorting, and versioning

Keep filter and sort inputs as separate, named types rather than loose primitives on the query itself — it keeps the resolver signature stable as filters grow, and validate the sort field against an explicit allow-list rather than passing it straight into a query builder.

Prefer evolution over versioning: add new fields as optional, deprecate old ones with a reason, and only cut a new version (`/api/v2/...`) when a change cannot be made backward compatible. A deprecated field stays functional until every known caller has migrated off it — check field-level usage before removing anything, not just the schema diff.

## Review output

Provide the proposed contract, key decisions, compatibility impact, error table, security notes, and contract-test cases. Call out unresolved choices rather than inventing defaults.

## Key conventions

1. Consistent naming across every endpoint in a surface.
2. Structured errors — every mutation returns `ok`/`error_message`, never a bare exception.
3. Uppercase snake-case error codes, grouped by failure class.
4. Paginate every list endpoint; cap the page size server-side.
5. Validate at the API boundary; never let unvalidated input reach domain logic.
6. Prefer evolution; version only for genuine breaking changes.
7. Design mutations to be safely retryable wherever duplication is costly.
8. Compare 2-3 real options for non-trivial contract decisions (simplicity, blast radius, reversibility, pattern fit) and commit to one with a stated rationale — never leave an unranked survey.
9. Ground field and type decisions in the schema and resolver files actually read this session, not recalled conventions.
