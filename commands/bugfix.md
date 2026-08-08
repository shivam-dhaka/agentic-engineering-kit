---
description: Diagnose and fix a bug through a failing test and independent review
argument-hint: "[bug description or issue reference] [--repo <path>]"
allowed-tools: Read, Glob, Grep, Write, Edit, Bash(git:*), Bash(make:*), Bash(npm:*), Bash(pnpm:*), Bash(uv:*), Bash(python3:*)
---

# /bugfix

Fix `$ARGUMENTS` using a test-first, evidence-backed workflow.

1. Validate the bug description and repository. Work only in an isolated feature worktree; refuse implementation on `main` or `master`. Initialize absent durable state with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" init`. Before every transition, query `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transitions "$STATUS"` and transition only to a listed target. Never use `--force`; exit code 5 means re-read state and route from the returned phase, never bypass it. From `initialized` or `worktree_ready`, continue at Step 2. From `implementing`, continue at Step 2 without another transition. From `implementation_review`, skip implementation and continue at Step 6. From `accepting`, skip implementation and review and continue at Step 7. For every other status, stop and return the matching route.
2. From `initialized` or `worktree_ready`, query legal destinations then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementing`; from `implementing`, do not transition. Reproduce the reported behavior or state precisely why reproduction is not yet possible. Record environment, input, observed result, expected result, and relevant revision.
3. Write or identify a focused test that fails for the reported defect before changing production code. If no reliable test can be created, escalate with the evidence and proposed verification method.
4. Invoke `implementation-worker` to trace the failure to its origin, then make the smallest corrective change. Do not hide the symptom with unrelated guards or broad refactors.
5. Run the focused failing test until it passes, then run applicable regression, lint, type, build, and test checks. Record commands and results.
6. Query legal destinations then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementation_review`, evaluate bug-specific acceptance criteria, and run `/review --local`. For confirmed review issues, query legal destinations then transition to `implementing`, invoke `implementation-worker` to fix them, rerun impacted verification, then query legal destinations and transition to `implementation_review` before re-reviewing.
7. Query legal destinations then transition to `accepting`; invoke `acceptance-checker`, then persist reproduction evidence, failing-test evidence, root cause, changed files, verification, acceptance, and review result in the `.agentic` artifacts. For an acceptance gap, query legal destinations then transition to `implementing`, invoke `implementation-worker` to correct it, then repeat the explicit implementation-review and acceptance transitions. With complete evidence, invoke `workflow-auditor`; it must reject missing evidence by default. Only after the audit passes, query legal destinations then transition to `ready_to_ship`. For incomplete reproduction, verification, review, or acceptance, query legal destinations then transition `blocked --reason "bugfix evidence or review is incomplete"` and escalate.

Do not commit, push, create a pull request, merge, deploy, or change `main`/`master`. If reproduction, verification, or review remains incomplete, escalate rather than claiming a fix.
