# Acceptance

Maps every criterion in `task.md`'s Definition of done to a named test or an
observed verification. A criterion with neither is not done.

| # | Criterion | Evidence |
|---|-----------|----------|
| 1 | `GET /v1/widgets` accepts `page_size` and `cursor` query parameters | `tests/widgets/test_list_widgets_pagination.py::test_page_size_and_cursor_are_accepted` |
| 2 | Response body adds `items` and `next_cursor` when pagination parameters are supplied | `tests/widgets/test_list_widgets_pagination.py::test_paginated_response_envelope_shape` |
| 3 | Legacy bare-array shape is unchanged for callers that pass neither parameter | `tests/widgets/test_list_widgets_pagination.py::test_legacy_request_shape_is_unchanged` |
| 4 | No duplicate or skipped widget across a full page-walk during concurrent inserts | `tests/widgets/test_list_widgets_pagination.py::test_full_walk_stable_under_concurrent_insert` |
| 5 | `page_size` outside `[1, 200]` is rejected | `tests/widgets/test_list_widgets_pagination.py::test_invalid_page_size_returns_400` |
| 6 | p95 latency budget (under 300ms at a page of 50, current table size) | Observed: `tests/load/` widgets scenario, parameterized run, `page_size=50` — p95 187ms against the current-size seed dataset, recorded in the implementation-review round |
| 7 | `GET /v1/widgets/{id}` unaffected | `tests/widgets/test_get_widget.py` — full suite re-run unchanged, zero new failures |

## Deferred, not blocking this ticket

- Partner integration client-library changelog entry — task intake marked
  this as tracked separately; not part of this ticket's acceptance surface.
