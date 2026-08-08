---
description: Inspect and safely prepare an isolated worktree
argument-hint: "[task-id] [--repo <path>] [--branch <name>] [--dry-run]"
allowed-tools: Read, Glob, Grep, Write, Edit, Bash(git:*), Bash(python3:*)
---

# /worktree

Prepare an isolated worktree for `$ARGUMENTS`. Default to inspection and dry-run; creation requires an explicit `--branch <name>`.

1. Validate task ID, repository, and branch name. Reject unknown flags, branch names that are `main` or `master`, unsafe paths, parent traversal, and any branch that already has an active worktree unless the user explicitly selects that existing worktree.
2. Inspect state with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" status`, then immediately before every transition re-read `status` and query `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transitions "$STATUS"`. Never use `--force`; exit code 5 means re-read state and route from the returned phase, never bypass it. For a new worktree, require source status exactly `plan_review` and `worktree_ready` as a legal destination before any side effect. If the user selected an existing worktree already at `worktree_ready`, return that path without applying, transferring, or transitioning anything. Inspect only: repository root, current branch, default branch, worktree list, branch list, working-tree status, and whether the target directory exists. Call `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/worktree_guard.py" --repo "$REPO" --branch "$BRANCH" --path "$WORKTREE_PATH"` in plan mode first. Require its tracked `.agentic` preflight to pass, and show the complete result before creating anything.
3. Refuse any operation that checks out, creates, deletes, merges into, resets, or otherwise mutates `main` or `master`. Refuse to use a dirty primary checkout as the source of a new worktree.
4. With `--dry-run`, return the inspection result and make no changes.
5. Without `--dry-run`, request explicit user approval only after the plan-mode result and tracked `.agentic` preflight pass. Only then call `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/worktree_guard.py" --repo "$REPO" --branch "$BRANCH" --path "$WORKTREE_PATH" --apply`. Do not delete worktrees, force branch operations, modify source code, install dependencies, or copy credentials.
6. After successful creation, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transfer --to "$WORKTREE_PATH"`. This transfers durable state and known `.agentic` artifacts to the worktree. If transfer fails, report the created orphan worktree path, branch, and exact failure; do not retry, overwrite artifacts, or claim `worktree_ready`. After successful transfer, use `$WORKTREE_PATH` as `--repo` for every future state transition; never transition state in the base repository. Query legal destinations for `plan_review` in the worktree, then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$WORKTREE_PATH" transition worktree_ready`, and preserve worktree details in `.agentic/task.md` rather than claiming an unstated state-file schema.

Return exact paths and branch names. If a safe precondition fails, stop without side effects and explain it.
