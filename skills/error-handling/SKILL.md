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

## Exception hierarchy

Define one exception base per domain module, with specific subtypes callers can branch on:

```python
# domain/orders/exceptions.py

class OrderError(Exception):
    pass

class OrderNotFoundError(OrderError):
    pass

class OrderAlreadyExistsError(OrderError):
    pass

class InvalidOrderStateError(OrderError):
    pass

class OrderValidationError(OrderError):
    def __init__(self, field: str, message: str):
        self.field = field
        self.message = message
        super().__init__(f"{field}: {message}")

__all__ = [
    "OrderError",
    "OrderNotFoundError",
    "OrderAlreadyExistsError",
    "InvalidOrderStateError",
    "OrderValidationError",
]
```

Authorization failures deserve their own hierarchy so a boundary layer can catch them separately from business-rule failures:

```python
class AuthorizationError(Exception):
    pass

class Forbidden(AuthorizationError):
    def __init__(self, message: str = "Access denied"):
        self.error_code = "FORBIDDEN"
        super().__init__(message)
```

## Where to catch what

| Layer | Catch | Action |
|---|---|---|
| Domain service | Nothing, usually | Raise domain exceptions |
| Application service | Domain exceptions | Orchestrate, may translate |
| API resolver/endpoint | All exceptions | Translate to a result type or HTTP response |
| Adapter | External library errors | Wrap in domain exceptions |

Domain services raise and let exceptions propagate; they should not decide how a failure looks to a caller. The boundary layer — a GraphQL resolver, a REST endpoint, a message handler — is the only place with enough context to turn an exception into a response the caller can act on.

**Trace to origin before placing a handler.** The crash site shows where a bad value surfaced, not where it was created. Walk the value back to its origin, then put the handler where the context to act actually exists — a catch that logs and continues at the crash site is a patch, not a fix.

```python
# service layer — raise, don't handle
class OrderService:
    async def get_order(self, order_id: str) -> Order:
        order = await self.order_storage_port.get_by_id(order_id)
        if not order:
            raise OrderNotFoundError(f"Order {order_id} not found")
        return order

# API boundary — catch, translate, respond
async def create_order_resolver(data: CreateOrderInput, info: Info) -> CreateOrderResult:
    try:
        order = await order_service.create_order(data.to_command())
    except OrderAlreadyExistsError:
        return CreateOrderResult(ok=False, error_message="ORDER_ALREADY_EXISTS")
    except OrderValidationError as error:
        return CreateOrderResult(ok=False, error_message=f"INVALID_{error.field.upper()}")
    except Exception as error:
        logger.error("Error creating order", exc_info=error)
        return CreateOrderResult(ok=False, error_message="INTERNAL_ERROR")
    return CreateOrderResult(ok=True, order_id=order.order_id)

# adapter — wrap infrastructure errors in domain exceptions
class PostgresOrderStorageAdapter(OrderStoragePort):
    async def save(self, order: Order) -> None:
        try:
            await self.client.insert("orders", order.to_dict())
        except DatabaseError as error:
            logger.error("Storage error saving order", exc_info=error)
            raise StorageError("Failed to save order") from error
```

## Anti-patterns to avoid

```python
# Bare except catches SystemExit and KeyboardInterrupt, making the process unkillable
try:
    await order_service.create_order(...)
except:  # BAD
    pass

# Swallowing exceptions silently hides bugs — failures become invisible data corruption
try:
    await order_service.create_order(...)
except Exception:  # BAD
    pass

# Exception: a best-effort fallback parser may use a broad catch WITH logging
async def _parse_retry_after(response) -> float:
    try:
        body = await response.json()
        return float(body.get("retry_after", 1))
    except Exception as error:
        logger.warning("Could not parse retry-after", error=str(error))
        return DEFAULT_WAIT_SECONDS  # safe, explicit fallback

# Domain services should let errors propagate to the boundary layer
class OrderService:
    async def create_order(self, command):
        try:
            ...
        except Exception:  # BAD — domain should not swallow and return None
            return None
```

Always chain when wrapping an exception (`raise StorageError(...) from error`) so the original traceback survives, and log once at the boundary rather than at every layer the error passes through.

## Graceful degradation — narrow scope

Graceful degradation applies only to adapter-level calls for genuinely optional, non-critical features — recommendations, analytics, best-effort enrichment. It does not apply to domain services, core business logic, or any data-mutation path, where a silent fallback hides a bug and a partial write leaves the system in a state that's hard to recover:

```python
async def get_order_with_recommendations(self, order_id: str) -> OrderWithRecommendations:
    order = await self.order_storage_port.get_by_id(order_id)
    if not order:
        raise OrderNotFoundError(f"Order {order_id} not found")

    try:
        recommendations = await self.recommendation_service.get_for_order(order_id)
    except RecommendationServiceError as error:
        logger.warning("Failed to fetch recommendations", exc_info=error)
        recommendations = []  # explicit, documented degradation

    return OrderWithRecommendations(order=order, recommendations=recommendations)
```

## Retry patterns

Retry only transient, idempotent operations, with a bounded attempt count and backoff:

```python
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

class ExternalApiAdapter:
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(TransientError),
    )
    async def call_api(self, request: ApiRequest) -> ApiResponse:
        try:
            response = await self.client.post(self.url, json=request.to_dict())
            response.raise_for_status()
            return ApiResponse.from_dict(response.json())
        except TimeoutException as error:
            raise TransientError("API timeout") from error
        except HttpStatusError as error:
            if error.response.status_code >= 500:
                raise TransientError("API server error") from error
            raise PermanentError(f"API error: {error.response.status_code}") from error
```

## Poison-pill and acknowledgment semantics for queue consumers

A message or task queue handler must distinguish permanent failures from transient ones, because the queue's retry behavior depends on it:

- **Transient failure** (dependency timeout, 5xx from a downstream service): let it raise, or nack the message, so the queue retries with backoff.
- **Permanent failure** (malformed payload, a field that will never parse, a business rule that can never pass): guard the parsing/deserialization step in a `try/except`, log the failure with enough context to replay it manually, and acknowledge (return 2xx / ack) so the queue does not retry a message that can never succeed.

```python
async def handle_order_created(request: Request) -> Response:
    try:
        payload = json.loads(request.body)
        event = OrderCreatedEvent.from_dict(payload)
    except (json.JSONDecodeError, KeyError, ValueError) as error:
        logger.error("Malformed order-created payload, acking to drop", exc_info=error)
        return Response(status=200)  # permanent failure — do not let it retry forever

    await order_service.handle_order_created(event)
    return Response(status=200)
```

Without this guard, a single malformed message can retry indefinitely and either starve the queue or page someone every retry interval — a poison pill. The guard belongs at the boundary handler, not inside the domain service.

## Key conventions

1. Domain exceptions expose a stable, string-typed error identifier (e.g. an `error_code` attribute) that a boundary layer can map directly to an API error code.
2. Exception naming: `{Entity}Error` base, `{Entity}NotFoundError`, `{Entity}AlreadyExistsError`, `Invalid{Entity}StateError`, `{Entity}ValidationError`.
3. Catch at the boundary layer only; domain services raise and propagate.
4. Best-effort fallback parsers may use a broad `except Exception` — but always log a warning before the fallback, never a silent `pass`.
5. When an error path persists a failure status and then publishes an event, wrap the storage call in its own nested `try/except` so a storage failure doesn't block the event publish (and vice versa isn't silently assumed).
6. Always chain with `from e` when wrapping exceptions, to preserve the original traceback.
7. Never bare `except:` — it catches `SystemExit` and `KeyboardInterrupt` and makes the process unkillable.
8. Transform infrastructure exceptions into domain exceptions at the adapter boundary.
9. Guard payload parsing in queue/task handlers and acknowledge on permanent failure so a poison-pill message can't retry forever.
