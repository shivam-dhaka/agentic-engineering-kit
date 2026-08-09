---
name: architecture
description: Design or review software architecture, module boundaries, dependency direction, data flow, deployment shape, and cross-cutting system decisions. Use for new subsystems, structural refactors, service decomposition, component ownership, integration boundaries, or architecture decision records.
---

# Architecture

Design the smallest structure that satisfies the current constraints and remains easy to change.

## Workflow

1. Define the outcome, constraints, quality attributes, and riskiest assumption.
2. Read the current system and find established patterns before proposing new ones.
3. Map responsibilities, data ownership, callers, dependencies, and failure boundaries.
4. Compare two or three viable approaches by simplicity, coupling, reversibility, operational cost, and pattern fit.
5. Recommend one approach and state why it wins for this context.
6. Describe boundaries, dependency direction, contracts, data flow, failure behavior, migration, and rollback.
7. Identify the smallest implementation slices and the verification for each slice.
8. Refute the design with likely change, scale, outage, and partial-migration scenarios.

## Guardrails

- Keep domain policy independent of transport, storage, and vendor SDKs.
- Give each source of truth one clear owner.
- Prefer explicit interfaces at volatile or external boundaries.
- Avoid layers, services, queues, caches, and configuration that solve no current requirement.
- Keep synchronous paths short; make asynchronous delivery semantics explicit.
- Treat observability, security, migrations, and rollback as part of the design.
- Mark facts as observed, inferred, or unknown.

## Hexagonal architecture (ports and adapters)

Infrastructure (REST, GraphQL, CLI, scheduled jobs) calls into application services, which orchestrate domain logic. The domain layer never imports infrastructure — it defines the interfaces (ports) it needs, and infrastructure supplies the implementations (adapters):

```python
# domain defines the interface
# domain/orders/ports/order_storage_port.py
class OrderStoragePort(ABC):
    @abstractmethod
    async def save(self, order: Order) -> None: ...

# infrastructure implements it
# infrastructure/adapters/order_storage/postgres_adapter.py
class PostgresOrderStorageAdapter(OrderStoragePort):
    async def save(self, order: Order) -> None:
        ...  # storage-specific implementation
```

```python
# WRONG: domain importing infrastructure directly
from infrastructure.adapters.postgres import PostgresClient  # NO
```

Dependencies flow inward only — infrastructure depends on the domain, never the reverse. This is what keeps the domain testable without a database, a queue, or an external API running, and what keeps business logic from being silently coupled to one vendor's SDK.

| Layer | Responsibility | Contains |
|---|---|---|
| Domain | Business logic, rules, entities | Models, services, ports, events, commands, exceptions |
| Application | Use case orchestration, transactions | Application services, DTOs |
| Infrastructure | External world integration | Adapters, GraphQL/REST, database clients |

## Illustrative structure (generic)

```
src/
├── domain/                      # Business logic, pure — no framework imports
│   └── <module>/
│       ├── models/              # Entities, value objects
│       ├── ports/                # Interfaces (ABC classes)
│       ├── events/               # Domain events
│       ├── commands/             # Command objects
│       ├── exceptions.py         # Domain exceptions
│       └── <module>_service.py   # Domain service
│
├── infrastructure/               # External integrations
│   ├── adapters/                 # Port implementations
│   │   └── <adapter_name>/
│   │       ├── <tech>_adapter.py
│   │       ├── mock_adapter.py
│   │       └── tests/
│   ├── graphql/
│   │   ├── mutations/
│   │   └── queries/
│   └── endpoints/                 # REST endpoints
│
├── application/                   # Use-case orchestration (optional layer)
│   └── <use_case>/
│
└── shared/                        # Cross-cutting concerns
    ├── utils/
    └── types/
```

Adapt the tree to the language and framework in use — the invariant that matters is the dependency direction, not this exact folder layout.

## When to create a new module

Create a new domain module when it represents a distinct business concept, has its own lifecycle and rules, and could plausibly become a separate service later:

```
src/domain/
├── users/           # identity and profile
├── orders/          # order processing
├── billing/         # invoicing and payment
└── notifications/   # notification delivery
```

Don't split a module purely along technical lines (e.g. a "validators" module with no cohesive domain concept) — that's an organizational smell, not a boundary.

## Module communication

Modules communicate through:

1. **Domain events** — loose coupling, asynchronous.
2. **Direct service calls** — when the caller genuinely needs the result synchronously.
3. **Shared ports** — a common interface two modules both depend on.

```python
# module A publishes an event
await events_port.publish(OrderCreatedEvent(order_id=order.order_id))

# module B subscribes and reacts
class InventoryEventHandler:
    async def handle_order_created(self, event: OrderCreatedEvent) -> None:
        await inventory_service.reserve_items(event.order_id)
```

Prefer events when the caller doesn't need the result to proceed and when the receiving module's failure shouldn't block the sender. Prefer a direct call when the caller needs the outcome before it can continue, or when eventual consistency would create a confusing user-facing gap.

## Bounded contexts and anti-corruption layers

Bounded contexts partition a large domain along the seams where the same word means different things to different teams (e.g. "customer" in billing vs. support). Map context relationships explicitly rather than letting one context's model leak into another's.

When integrating with a legacy system or an external vendor, wrap it in an anti-corruption layer that translates their shape into your domain model at the boundary — never let a foreign field name or a foreign invariant propagate past the adapter:

```python
class LegacyCustomerAdapter(CustomerStoragePort):
    def __init__(self, legacy_client: LegacyClient):
        self.legacy_client = legacy_client

    async def get_by_id(self, customer_id: str) -> Customer | None:
        legacy_data = await self.legacy_client.fetch_customer(customer_id)
        if not legacy_data:
            return None
        return Customer(
            customer_id=legacy_data["uid"],           # different field name
            email=legacy_data["email_address"],        # different field name
            name=self._parse_legacy_name(legacy_data),  # structural transform
        )
```

## Service design

Each service should have one reason to change — this keeps services small enough to understand, test, and deploy independently:

```python
# GOOD: focused services
class AuthenticationService:
    async def authenticate(self, credentials: Credentials) -> AuthToken: ...

class CustomerProfileService:
    async def update_profile(self, customer_id: str, data: ProfileData) -> Customer: ...

# BAD: god service mixing unrelated responsibilities
class CustomerService:
    async def authenticate(self, ...): ...
    async def update_profile(self, ...): ...
    async def send_notification(self, ...): ...  # wrong responsibility
    async def process_payment(self, ...): ...     # wrong responsibility
```

Prefer composition over inheritance for assembling behavior — inject collaborators rather than building a mixin chain:

```python
# GOOD: composed dependencies
class OrderProcessingService:
    def __init__(
        self,
        order_storage_port: OrderStoragePort,
        inventory_service: InventoryService,
        payment_service: PaymentService,
    ):
        self.order_storage_port = order_storage_port
        self.inventory_service = inventory_service
        self.payment_service = payment_service

# AVOID: inheritance chain for unrelated capabilities
class OrderService(BaseService, PaymentMixin, InventoryMixin):
    pass
```

## Judgment

- For structural decisions (new module, event-driven vs. synchronous, layer placement), compare 2-3 genuinely different options against simplicity, blast radius, reversibility, and fit with the existing codebase.
- End with one recommendation and its rationale — never an unranked survey. Record rejected options in one line each so the decision isn't re-litigated later.

## Deliverable

Lead with the recommendation. Include a compact context map, key decisions and rejected alternatives, interface and data-flow details, risks, rollout steps, and executable verification.

## Key conventions

1. Dependency direction is always inward (infrastructure → domain).
2. Domain purity — no framework imports in the domain layer.
3. Domain defines port interfaces; infrastructure implements them as adapters.
4. Group modules by business capability, not by technical layer.
5. Keep boundaries between modules explicit — a shared port or an event, never an ad hoc import.
6. Prefer events for cross-module communication when the caller doesn't need a synchronous result.
7. Protect the domain from external data shapes with an anti-corruption layer.
8. One reason to change per service — split god services along real seams.
