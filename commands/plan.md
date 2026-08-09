---
description: Create and independently review an evidence-backed implementation plan
argument-hint: "[task description] [--research <file>] [--state <workflow-record>]"
allowed-tools: Read, Glob, Grep, Write, Edit, Bash(git:*), Bash(python3:*)
---

# /plan

Create a plan for `$ARGUMENTS` only after validating the task and evidence source.

1. Read supplied research and verify every cited path and revision against the current repository. Inspect current state, and immediately before every transition re-read `status` and query `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transitions "$STATUS"`; transition only to a listed target. Never use `--force`; exit code 5 means re-read state and route from the returned phase, never bypass it. From `planning`, continue at Step 2. From `plan_review`, preserve the existing plan and continue at Step 4 without invoking the planner again. For any other state, stop and return the matching route.
2. Invoke named `implementation-planner` to write an implementation plan to `.agentic/plan.md` and acceptance evidence requirements to `.agentic/acceptance.md`. Include scope, non-goals, assumptions, ordered file-level changes, test strategy, acceptance criteria, rollback considerations, and evidence citations. Run this step only from `planning` or after an explicit review backtrack to `planning`.
3. Keep the plan minimal. For non-trivial choices, compare alternatives by simplicity, blast radius, reversibility, and fit with observed patterns; select one and state why.
4. When current state is `planning`, query legal destinations then transition through `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition plan_review`. Submit the completed plan to the independent named `plan-reviewer` agent that did not author it. The reviewer must verify evidence, seek missing requirements, testability gaps, unsafe assumptions, and unnecessary scope. Record findings with concrete evidence. Do not ask the reviewer to omit, soften, or defer a finding to reach approval — an approval reached that way is not evidence the plan is sound, and a real finding suppressed here becomes a defect discovered later, in code.
5. For every material finding, query legal destinations for `plan_review`, transition explicitly to `planning`, invoke `implementation-planner` to revise the plan or record an explicit user decision, query legal destinations for `planning`, then transition explicitly back to `plan_review` before independent re-review. Escalate unresolved disagreement or missing product decisions to the user.
6. Invoke `workflow-auditor` after plan review and before `/worktree`. It must reject missing or unsupported evidence by default. When the audit passes and the plan, review result, acceptance criteria, and open-question status are recorded, route to `/worktree`. Approval means workflow readiness, not permission to commit, push, or create a pull request.

Return the plan path, review outcome, unresolved decisions, and exact implementation route.
