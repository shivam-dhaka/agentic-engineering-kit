---
description: Prepare a reviewed and accepted change for an explicitly approved commit, push, or pull request
argument-hint: "[workflow-record] [--commit] [--push] [--pr]"
allowed-tools: Read, Glob, Grep, Write, Edit, Bash(git:*), Bash(gh:*), Bash(python3:*)
---

# /ship

Prepare `$ARGUMENTS` for delivery without merging.

1. Validate the workflow record, selected flags, repository, current branch, and working-tree status. Refuse on `main` or `master`, and refuse unknown flags, unsafe paths, or a missing feature branch. Inspect status and before every transition query `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transitions "$STATUS"`; transition only to a listed target. Never use `--force`; exit code 5 means re-read state and route from the returned phase, never bypass it. Accept only durable state `ready_to_ship` or `committed`.
2. Invoke `workflow-auditor` before any action. It must reject missing evidence by default. Produce a dry-run summary: current SHA, branch, changed files, verification evidence, acceptance status, review status, proposed commit message, push destination, and pull-request title/body. Never merge or approve a pull request.
3. If state is `ready_to_ship`, ask for explicit current-turn approval to commit. Approval for one action does not authorize another. If approval is absent, return the dry-run summary with no side effects. On approval, stage only reviewed intended files, excluding `.agentic` workflow artifacts, credentials, and unrelated changes. Commit, query legal destinations, and run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition committed`.
4. If state is `committed`, skip committing. For either path, re-run existing `/review` and the named `acceptance-checker` against the exact committed SHA, or directly read both exact-SHA markers when they already exist. Before any push or pull request, require valid review and acceptance evidence; when re-running, write markers with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/evidence_marker.py" --repo "$REPO" write review --sha "$HEAD" --evidence "$REVIEW_EVIDENCE"` and the corresponding `acceptance` command, then verify both with the script's `read` operation.
5. Ask separately for explicit current-turn push approval; before an approved push, verify the branch is not `main` or `master`, then push only the named feature branch. Ask separately again for explicit pull-request approval; before an approved pull request, directly verify both markers with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/evidence_marker.py" --repo "$REPO" read review --sha "$HEAD"` and the corresponding `acceptance` command. Rely on the optional host `pre_pr_gate.py` hook for an additional enforcement check, then create only from the named feature branch.
6. Never merge, auto-merge, approve, deploy, delete a branch, or bypass markers. Record action outcomes in `.agentic/task.md`; query legal destinations, then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition complete` after the user-approved delivery actions succeed. If delivery evidence becomes unavailable or contradictory, query legal destinations then transition `blocked --reason "delivery evidence is unavailable or contradictory"` and request direction.

Never merge, rebase, force-push, push `main`/`master`, deploy, delete branches, or bypass required review and acceptance evidence.
