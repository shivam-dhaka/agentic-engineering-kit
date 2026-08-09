# Plan

## Approaches considered

1. **Offset pagination (`?offset=&limit=`).** Rejected: fails the task's
   ordering constraint outright — a widget inserted before the current
   offset shifts every later page by one row, producing skips or
   duplicates during a concurrent page-walk.
2. **Cursor pagination reusing the orders pattern (`src/orders/repository.py`
   `list_page`), with a compound `(created_at, id)` keyset index.** Matches
   an existing, tested precedent in this repository. Chosen.
3. **Cursor pagination with a bespoke widgets-only cursor encoding.**
   Rejected: no reason found in research for widgets to diverge from the
   orders precedent; a second cursor format is an unforced inconsistency
   with no offsetting benefit.

Approach 2 is smallest-correct-change relative to the codebase: it extends an
existing, proven pattern instead of introducing a new one.

## Backward compatibility

Task intake requires the change to be additive — two known callers assume a
bare-array response body. Chosen approach: the new `items`/`next_cursor`
envelope is returned **only when the caller supplies `page_size` or
`cursor`**. A request with neither parameter continues to receive the bare
array, now capped at 500 rows (the largest tenant catalog observed today) so
the timeout risk is bounded even for unmigrated callers, with a
`Deprecation: true` response header added to that legacy path. This avoids a
breaking change while giving both known callers a working migration path.

## Steps

1. Add a compound index migration: `idx_widgets_created_at_id` on
   `widgets(created_at, id)`, modeled on `idx_orders_created_at_id`.
2. `src/widgets/repository.py`: add `WidgetRepository.list_page(cursor,
   page_size)`, implemented as a keyset query
   (`WHERE (created_at, id) > (:cursor_created_at, :cursor_id)`), mirroring
   `OrderRepository.list_page`. Leave `list_all()` in place for the legacy
   path, capped at 500 rows via `LIMIT`.
3. `src/widgets/schema.py`: add `WidgetPageSchema` (`items`, `next_cursor`),
   mirroring `OrderListSchema`. Cursor encoding reuses the shared helper
   `src/shared/cursor.py` already used by orders — no new encoding scheme.
4. `src/widgets/http/list_widgets.py`: read `page_size` (default 50, max
   200) and `cursor` from the query string. If either is present, call
   `list_page` and serialize with `WidgetPageSchema`. If neither is present,
   call the existing `list_all()` capped at 500 and add the `Deprecation`
   header. Reject `page_size` outside `[1, 200]` with `400`.
5. Update `tests/widgets/` with a pagination test file modeled on
   `tests/orders/test_list_orders.py`: full-walk equivalence, a
   same-timestamp collision case, an invalid-`page_size` case, and a case
   asserting the legacy bare-array path is unchanged when no pagination
   parameters are supplied.
6. Add a `page_size`-parameterized run of the existing `tests/load/` widgets
   scenario to verify the p95 budget from the task at current table size.

## Edge cases

- Same-`created_at` collisions: covered by the compound keyset predicate
  and the dedicated test case ported from the orders precedent.
- `page_size` out of range: `400`, no partial page returned.
- Empty result page (cursor past the end): `items: []`, `next_cursor: null`.
- Legacy bare-array callers: unaffected in shape, bounded at 500 rows,
  flagged via `Deprecation` header rather than broken silently.

## Verification

- `tests/widgets/test_list_widgets_pagination.py` (new) — behavioral
  coverage for the steps above.
- `tests/load/` widgets scenario, parameterized run — the latency evidence
  for the task's p95 budget.
- Full acceptance mapping in `acceptance.md`.
