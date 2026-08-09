# Research

**Scope:** read-only. No files changed while producing this document.

## Where the endpoint lives

- `src/widgets/http/list_widgets.py` — the handler for `GET /v1/widgets`.
  Currently builds one unbounded query and serializes the full result set.
- `src/widgets/repository.py` — `WidgetRepository.list_all()` issues the
  unbounded `SELECT ... ORDER BY created_at ASC` that the handler consumes
  directly. No existing method takes a page size or a starting point.
- `src/widgets/schema.py` — the response serializer (`WidgetListSchema`)
  dumps a bare JSON array. No envelope object exists anywhere in this
  service's HTTP layer today.

## Existing pagination precedent in this codebase

- `src/orders/http/list_orders.py` already paginates, and it is the closest
  in-repo precedent: cursor-based, using a base64-encoded opaque cursor that
  wraps `(created_at, id)` as a compound tiebreaker. That tiebreaker is what
  keeps the walk stable under concurrent inserts with same-timestamp
  collisions — worth reusing rather than reinventing.
- `src/orders/repository.py` `OrderRepository.list_page(cursor, page_size)`
  is the method to model `WidgetRepository`'s new method on. It uses a
  keyset predicate (`WHERE (created_at, id) > (:cursor_created_at,
  :cursor_id)`), not `OFFSET`, which is exactly the property the task's
  ordering constraint needs.

## Index status

- `widgets` has an index on `created_at` alone, not on `(created_at, id)`.
  The orders table's compound index (`idx_orders_created_at_id`) is what
  makes its keyset query sargable. Widgets will need the equivalent
  compound index or the new query will fall back to a sort, defeating the
  latency goal — this is a plan-level decision, not just an implementation
  detail.

## Response shape precedent

- `src/orders/schema.py` `OrderListSchema` wraps results as `{"items": [...],
  "next_cursor": "..." | null}`. Reusing that exact envelope shape keeps the
  service internally consistent and gives the plan a concrete shape to
  propose for widgets, rather than inventing a new envelope convention.

## Existing test conventions

- `tests/orders/test_list_orders.py` has the closest test pattern: seeds N
  rows, walks pages via the returned cursor until `next_cursor` is null,
  asserts the concatenated pages equal the expected full ordering, and has a
  dedicated case for a same-timestamp collision. `tests/widgets/` has no
  pagination tests yet — this file is the template.
- `tests/load/` contains the existing load-test harness referenced in the
  task's latency budget; it already has a widgets scenario that will need a
  page-size parameter added rather than a new scenario.

## Open question resolved by research

- The offset-vs-cursor question from the task is effectively settled by
  precedent: the repository already has one cursor-based, keyset-indexed
  pagination implementation, and the ordering constraint in the task rules
  out offset regardless. The plan should reuse the orders pattern rather
  than opening a new design question.
