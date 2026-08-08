---
description: Implement an approved plan in an isolated worktree
argument-hint: "[workflow-record or plan] [--worktree <path>]"
allowed-tools: Read, Glob, Grep, Write, Edit, Bash(git:*), Bash(make:*), Bash(npm:*), Bash(pnpm:*), Bash(uv:*), Bash(python3:*)
---

# /work

Implement the approved plan in `$ARGUMENTS`.

1. Validate `.agentic/task.md`, `.agentic/research.md`, `.agentic/plan.md`, and `.agentic/acceptance.md`, plus durable state. Require an independent plan review, defined acceptance criteria, and an isolated worktree. Refuse to implement in a repository root on `main` or `master`. Before every transition, query `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transitions "$STATUS"` and transition only to a listed target. Never use `--force`; exit code 5 means re-read state and route from the returned phase, never bypass it. From `worktree_ready`, transition to `implementing` and continue at Step 2. From `implementing`, continue at Step 2 without another transition. From `implementation_review`, skip implementation and continue at Step 5. From `accepting`, skip implementation and review and continue at Step 6. For every other status, stop and return the matching command route.
2. Re-read the plan evidence and relevant code before editing. Confirm the worktree revision and check for unrelated dirty files; preserve them and do not overwrite them.
3. Invoke the named `implementation-worker` agent to make the smallest complete change that satisfies the approved scope. Follow observed repository patterns. Do not add speculative features, unrelated refactors, credentials, or generated artifacts unless the plan requires them.
4. Add or update tests for changed behavior. Run the plan's relevant checks and then the repository's applicable lint, type, build, and test commands when available. Record exact commands, exit statuses, and material output.
5. Query legal destinations before transitioning with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition implementation_review` and run existing `/review` on the local diff. For confirmed issues, query legal destinations before `transition implementing`, fix them, rerun affected checks, then query legal destinations before `transition implementation_review` and re-review. Escalate unresolved high-severity findings or failed checks with `transition blocked --reason "unresolved review finding or failed verification"`.
6. Query legal destinations before transitioning with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition accepting`, invoke named `acceptance-checker`, and evaluate each criterion against observed evidence in `.agentic/acceptance.md`. Mark a criterion passed only with a named test or observed verification; otherwise leave it unmet. For an acceptance gap, query legal destinations before `transition implementing`, correct the gap, then repeat the explicit implementation-review and acceptance transitions before re-evaluating.
7. Invoke `workflow-auditor` before ready-to-ship. It must reject missing evidence by default. Only when all required checks pass, the review is complete, acceptance evidence is complete, and the audit passes, query legal destinations then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition ready_to_ship`.

Do not commit, push, create a pull request, merge, deploy, or alter `main`/`master`. Route only a fully evidenced result to `/ship`.
