---
description: Diagnose and fix a bug through a failing test and independent review
argument-hint: "[bug description or issue reference] [--repo <path>]"
allowed-tools: Read, Glob, Grep, Write, Edit, Bash(git:*), Bash(make:*), Bash(npm:*), Bash(pnpm:*), Bash(uv:*), Bash(python3:*)
---

# /bugfix

Fix `$ARGUMENTS` using a test-first, evidence-backed workflow.

1. Validate the bug description and repository. Work only in an isolated feature worktree; refuse implementation on `main` or `master`. Require durable state `initialized` or `worktree_ready`; initialize only when state is absent with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" init`.
2. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementing`. Reproduce the reported behavior or state precisely why reproduction is not yet possible. Record environment, input, observed result, expected result, and relevant revision.
3. Write or identify a focused test that fails for the reported defect before changing production code. If no reliable test can be created, escalate with the evidence and proposed verification method.
4. Invoke `implementation-worker` to trace the failure to its origin, then make the smallest corrective change. Do not hide the symptom with unrelated guards or broad refactors.
5. Run the focused failing test until it passes, then run applicable regression, lint, type, build, and test checks. Record commands and results.
6. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementation_review`, evaluate bug-specific acceptance criteria, and run `/review --local`. For confirmed review issues, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementing`, invoke `implementation-worker` to fix them, rerun impacted verification, then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementation_review` before re-reviewing.
7. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition accepting`; invoke `acceptance-checker`, then persist reproduction evidence, failing-test evidence, root cause, changed files, verification, acceptance, and review result in the `.agentic` artifacts. For an acceptance gap, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementing`, invoke `implementation-worker` to correct it, then repeat the explicit implementation-review and acceptance transitions. With complete evidence, invoke `workflow-auditor`; it must reject missing evidence by default. Only after the audit passes, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition ready_to_ship`.

Do not commit, push, create a pull request, merge, deploy, or change `main`/`master`. If reproduction, verification, or review remains incomplete, escalate rather than claiming a fix.
