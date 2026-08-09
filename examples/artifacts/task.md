# Task

**Repository:** widget-catalog-service (fictional example service)
**Requested by:** product engineering
**Intake date:** 2026-02-03

## Request

`GET /v1/widgets` returns the full widget table in one response. The catalog has
grown past 40,000 rows and the endpoint now regularly times out for large
tenants. Add pagination so callers can page through results instead of
receiving everything at once.

## Constraints stated at intake

- The endpoint is used by two known callers: the internal admin dashboard and
  a partner integration. Both currently assume an array response body — the
  response shape change must be additive (wrap the array, do not replace it)
  or both callers break without warning.
- No breaking change to `GET /v1/widgets/{id}` (single-resource fetch is out
  of scope).
- Existing sort order (`created_at` ascending) must be preserved across pages;
  a widget inserted mid-page-walk must not cause a duplicate or a skip for
  pages already fetched.
- Response time budget: p95 under 300ms for a page of 50 at current table
  size.

## Open questions at intake (for research/plan to resolve)

- Offset-based vs. cursor-based pagination — offset breaks under concurrent
  inserts per the ordering constraint above; cursor needs an index-backed,
  monotonic cursor field.
- Default and maximum page size.
- Whether the partner integration's client library needs a corresponding
  changelog entry (tracked separately, not blocking this change).

## Definition of done

- `GET /v1/widgets` accepts `page_size` and `cursor` query parameters.
- Response body adds `items` and `next_cursor` fields; existing consumers
  that read the old bare-array shape get a documented migration window (the
  old shape is not the immediate output of this ticket — see plan for the
  chosen compatibility approach).
- No duplicate or skipped widget across a full page-walk while inserts occur
  concurrently.
- p95 latency budget holds at current table size, verified with the existing
  load-test harness.
