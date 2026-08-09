# A captured run

This file is not written by hand. It is produced by running

```bash
python3 examples/capture_demo.py
```

from the repository root, which drives the real `scripts/workflow_state.py`
against a throwaway git repository in a temporary directory and records the
verbatim command, stdout, stderr, and exit code of every step below. The
only editing applied afterward is path scrubbing: the temporary directory's
absolute path is replaced with `/workspace/demo` everywhere it appears, and
the generator asserts that neither that path, the machine's real home
directory, nor the current username survive into this file. Every UTC
timestamp below is real — it is when the capture run executed each
transition, not a fictional date.

The scenario is the same fictional one used in [README.md](README.md):
cursor pagination for `GET /v1/widgets` in an imaginary
`widget-catalog-service`. Unlike that narrative, nothing here is condensed
or paraphrased — the output is the star.

## 1. Step (a) — `init`, then `status`

Creates the version 2 workflow record and reads it back. A fresh repository starts in `initialized` with a single unforced history record.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service init
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}], "status": "initialized", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service status
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}], "status": "initialized", "version": 2}
```

## 2. Step (b) — Illegal-edge refusal from `initialized`

`ready_to_ship` is not a declared target of `initialized`, so the runtime refuses the transition and exits 5 without touching the state file. The follow-up `status` call proves that: still `initialized`, still one history record.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition ready_to_ship
workflow-state: transition is not allowed: initialized -> ready_to_ship (allowed: blocked, cancelled, implementing, researching)
exit code: 5
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service status
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}], "status": "initialized", "version": 2}
```

## 3. Step (c) — Querying transitions, then the legal walk to `implementing`

`transitions initialized` lists the declared targets before walking them for real: researching, planning, plan_review, worktree_ready, implementing.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transitions initialized
{"initialized": ["blocked", "cancelled", "implementing", "researching"]}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition researching
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}], "status": "researching", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition planning
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}], "status": "planning", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition plan_review
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}], "status": "plan_review", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition worktree_ready
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}], "status": "worktree_ready", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition implementing
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}], "status": "implementing", "version": 2}
```

## 4. Step (d) — Second refusal, mid-flight

`accepting` is not a declared target of `implementing` either. Same refusal shape as step b, from a deeper point in the graph.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition accepting
workflow-state: transition is not allowed: implementing -> accepting (allowed: blocked, cancelled, implementation_review)
exit code: 5
```

## 5. Step (e) — Reason enforcement entering `blocked`

`blocked` is a reason-required status. Omitting `--reason` is rejected before any write happens (exit 2, a `StateError`, not an `IllegalTransition`); supplying one succeeds.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition blocked
workflow-state: forced, blocked, and cancelled transitions require a non-empty reason
exit code: 2
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition blocked --reason "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision"
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}], "status": "blocked", "version": 2}
```

## 6. Step (f) — Recovery options from `blocked`, then the unforced return

`transitions blocked` reads this repository's actual history to add the one predecessor-recovery target on top of `cancelled`: whatever phase was active immediately before `blocked`, here `implementing`. Returning to it needs no `--force` and no `--reason`.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transitions blocked
{"blocked": ["cancelled", "implementing"]}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition implementing
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}], "status": "implementing", "version": 2}
```

## 7. Step (g) — implementation_review, a second block, and `--force` discipline

A second, unrelated block from `implementation_review`, then two `--force` calls back to back: the first tries to force into `committed`, a delivery phase, and is refused (exit 5, `--force` never reaches shipping phases); the second forces into `planning`, a declared non-delivery recovery target, and succeeds with `forced: true` recorded in history.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition implementation_review
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}], "status": "implementation_review", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition blocked --reason "review found the plan's index assumption wrong; needs re-planning"
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}], "status": "blocked", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition committed --force --reason "ship it"
workflow-state: --force is only allowed from blocked to a non-delivery recovery phase
exit code: 5
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition planning --force --reason "re-plan around the corrected index reality"
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}], "status": "planning", "version": 2}
```

## 8. Step (h) — Re-walk to completion

From the forced `planning` recovery, the legal path runs all the way to `complete`: plan_review, worktree_ready, implementing, implementation_review, accepting, ready_to_ship, committed, complete.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition plan_review
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}], "status": "plan_review", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition worktree_ready
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}], "status": "worktree_ready", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition implementing
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.612572Z", "to": "implementing"}], "status": "implementing", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition implementation_review
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.612572Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.658326Z", "to": "implementation_review"}], "status": "implementation_review", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition accepting
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.612572Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.658326Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "timestamp": "2026-08-09T14:02:56.702230Z", "to": "accepting"}], "status": "accepting", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition ready_to_ship
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.612572Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.658326Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "timestamp": "2026-08-09T14:02:56.702230Z", "to": "accepting"}, {"forced": false, "from": "accepting", "timestamp": "2026-08-09T14:02:56.744194Z", "to": "ready_to_ship"}], "status": "ready_to_ship", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition committed
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.612572Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.658326Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "timestamp": "2026-08-09T14:02:56.702230Z", "to": "accepting"}, {"forced": false, "from": "accepting", "timestamp": "2026-08-09T14:02:56.744194Z", "to": "ready_to_ship"}, {"forced": false, "from": "ready_to_ship", "timestamp": "2026-08-09T14:02:56.787934Z", "to": "committed"}], "status": "committed", "version": 2}
```

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition complete
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.612572Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.658326Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "timestamp": "2026-08-09T14:02:56.702230Z", "to": "accepting"}, {"forced": false, "from": "accepting", "timestamp": "2026-08-09T14:02:56.744194Z", "to": "ready_to_ship"}, {"forced": false, "from": "ready_to_ship", "timestamp": "2026-08-09T14:02:56.787934Z", "to": "committed"}, {"forced": false, "from": "committed", "timestamp": "2026-08-09T14:02:56.832653Z", "to": "complete"}], "status": "complete", "version": 2}
```

## 9. Step (i) — Terminal proof

`complete` declares no outgoing targets at all. The refusal message reports `allowed: none`.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service transition implementing
workflow-state: transition is not allowed: complete -> implementing (allowed: none)
exit code: 5
```

## 10. Step (j) — Final status and the persisted records

The final `status` call, followed by the byte-for-byte contents of the two files `workflow_state.py` actually wrote to disk: the compact, sorted-key state record, and the full best-effort activity journal — one JSON line per accepted transition.

```console
$ python3 scripts/workflow_state.py --repo widget-catalog-service status
{"history": [{"forced": false, "from": null, "timestamp": "2026-08-09T14:02:55.661564Z", "to": "initialized"}, {"forced": false, "from": "initialized", "timestamp": "2026-08-09T14:02:55.878068Z", "to": "researching"}, {"forced": false, "from": "researching", "timestamp": "2026-08-09T14:02:55.922724Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:55.967247Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.012195Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.055430Z", "to": "implementing"}, {"forced": false, "from": "implementing", "reason": "cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision", "timestamp": "2026-08-09T14:02:56.184022Z", "to": "blocked"}, {"forced": false, "from": "blocked", "timestamp": "2026-08-09T14:02:56.269249Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.314647Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "reason": "review found the plan's index assumption wrong; needs re-planning", "timestamp": "2026-08-09T14:02:56.360354Z", "to": "blocked"}, {"forced": true, "from": "blocked", "reason": "re-plan around the corrected index reality", "timestamp": "2026-08-09T14:02:56.465674Z", "to": "planning"}, {"forced": false, "from": "planning", "timestamp": "2026-08-09T14:02:56.525162Z", "to": "plan_review"}, {"forced": false, "from": "plan_review", "timestamp": "2026-08-09T14:02:56.569411Z", "to": "worktree_ready"}, {"forced": false, "from": "worktree_ready", "timestamp": "2026-08-09T14:02:56.612572Z", "to": "implementing"}, {"forced": false, "from": "implementing", "timestamp": "2026-08-09T14:02:56.658326Z", "to": "implementation_review"}, {"forced": false, "from": "implementation_review", "timestamp": "2026-08-09T14:02:56.702230Z", "to": "accepting"}, {"forced": false, "from": "accepting", "timestamp": "2026-08-09T14:02:56.744194Z", "to": "ready_to_ship"}, {"forced": false, "from": "ready_to_ship", "timestamp": "2026-08-09T14:02:56.787934Z", "to": "committed"}, {"forced": false, "from": "committed", "timestamp": "2026-08-09T14:02:56.832653Z", "to": "complete"}], "status": "complete", "version": 2}
```

## State file: `.agentic/workflow-state.json`

Byte-for-byte contents after the sequence above completes:

```json
{"history":[{"forced":false,"from":null,"timestamp":"2026-08-09T14:02:55.661564Z","to":"initialized"},{"forced":false,"from":"initialized","timestamp":"2026-08-09T14:02:55.878068Z","to":"researching"},{"forced":false,"from":"researching","timestamp":"2026-08-09T14:02:55.922724Z","to":"planning"},{"forced":false,"from":"planning","timestamp":"2026-08-09T14:02:55.967247Z","to":"plan_review"},{"forced":false,"from":"plan_review","timestamp":"2026-08-09T14:02:56.012195Z","to":"worktree_ready"},{"forced":false,"from":"worktree_ready","timestamp":"2026-08-09T14:02:56.055430Z","to":"implementing"},{"forced":false,"from":"implementing","reason":"cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision","timestamp":"2026-08-09T14:02:56.184022Z","to":"blocked"},{"forced":false,"from":"blocked","timestamp":"2026-08-09T14:02:56.269249Z","to":"implementing"},{"forced":false,"from":"implementing","timestamp":"2026-08-09T14:02:56.314647Z","to":"implementation_review"},{"forced":false,"from":"implementation_review","reason":"review found the plan's index assumption wrong; needs re-planning","timestamp":"2026-08-09T14:02:56.360354Z","to":"blocked"},{"forced":true,"from":"blocked","reason":"re-plan around the corrected index reality","timestamp":"2026-08-09T14:02:56.465674Z","to":"planning"},{"forced":false,"from":"planning","timestamp":"2026-08-09T14:02:56.525162Z","to":"plan_review"},{"forced":false,"from":"plan_review","timestamp":"2026-08-09T14:02:56.569411Z","to":"worktree_ready"},{"forced":false,"from":"worktree_ready","timestamp":"2026-08-09T14:02:56.612572Z","to":"implementing"},{"forced":false,"from":"implementing","timestamp":"2026-08-09T14:02:56.658326Z","to":"implementation_review"},{"forced":false,"from":"implementation_review","timestamp":"2026-08-09T14:02:56.702230Z","to":"accepting"},{"forced":false,"from":"accepting","timestamp":"2026-08-09T14:02:56.744194Z","to":"ready_to_ship"},{"forced":false,"from":"ready_to_ship","timestamp":"2026-08-09T14:02:56.787934Z","to":"committed"},{"forced":false,"from":"committed","timestamp":"2026-08-09T14:02:56.832653Z","to":"complete"}],"status":"complete","version":2}
```

## Activity journal: `.agentic/workflow-activity.jsonl`

The full best-effort activity log — one JSON line per accepted transition,
appended in order. It is not approval evidence; it exists for
troubleshooting, and a logging failure never invalidates persisted state.

```jsonl
{"event":"transition","forced":false,"from":"initialized","timestamp":"2026-08-09T14:02:55.878068Z","to":"researching"}
{"event":"transition","forced":false,"from":"researching","timestamp":"2026-08-09T14:02:55.922724Z","to":"planning"}
{"event":"transition","forced":false,"from":"planning","timestamp":"2026-08-09T14:02:55.967247Z","to":"plan_review"}
{"event":"transition","forced":false,"from":"plan_review","timestamp":"2026-08-09T14:02:56.012195Z","to":"worktree_ready"}
{"event":"transition","forced":false,"from":"worktree_ready","timestamp":"2026-08-09T14:02:56.055430Z","to":"implementing"}
{"event":"transition","forced":false,"from":"implementing","reason":"cursor contract for GET /v1/widgets is ambiguous; needs an opaque-vs-raw decision","timestamp":"2026-08-09T14:02:56.184022Z","to":"blocked"}
{"event":"transition","forced":false,"from":"blocked","timestamp":"2026-08-09T14:02:56.269249Z","to":"implementing"}
{"event":"transition","forced":false,"from":"implementing","timestamp":"2026-08-09T14:02:56.314647Z","to":"implementation_review"}
{"event":"transition","forced":false,"from":"implementation_review","reason":"review found the plan's index assumption wrong; needs re-planning","timestamp":"2026-08-09T14:02:56.360354Z","to":"blocked"}
{"event":"transition","forced":true,"from":"blocked","reason":"re-plan around the corrected index reality","timestamp":"2026-08-09T14:02:56.465674Z","to":"planning"}
{"event":"transition","forced":false,"from":"planning","timestamp":"2026-08-09T14:02:56.525162Z","to":"plan_review"}
{"event":"transition","forced":false,"from":"plan_review","timestamp":"2026-08-09T14:02:56.569411Z","to":"worktree_ready"}
{"event":"transition","forced":false,"from":"worktree_ready","timestamp":"2026-08-09T14:02:56.612572Z","to":"implementing"}
{"event":"transition","forced":false,"from":"implementing","timestamp":"2026-08-09T14:02:56.658326Z","to":"implementation_review"}
{"event":"transition","forced":false,"from":"implementation_review","timestamp":"2026-08-09T14:02:56.702230Z","to":"accepting"}
{"event":"transition","forced":false,"from":"accepting","timestamp":"2026-08-09T14:02:56.744194Z","to":"ready_to_ship"}
{"event":"transition","forced":false,"from":"ready_to_ship","timestamp":"2026-08-09T14:02:56.787934Z","to":"committed"}
{"event":"transition","forced":false,"from":"committed","timestamp":"2026-08-09T14:02:56.832653Z","to":"complete"}
```
