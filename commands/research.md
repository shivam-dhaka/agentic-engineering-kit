---
description: Gather read-only repository evidence for a task
argument-hint: "[task description] [--repo <path>] [--state <workflow-record>]"
allowed-tools: Read, Glob, Grep, Write, Edit, Bash(git:*), Bash(python3:*)
---

# /research

Research `$ARGUMENTS` without changing repository or external state.

1. Validate the task and optional repository/state paths. Reject unknown flags, unsafe paths, parent traversal, and paths outside the repository.
2. If `.agentic/workflow-state.json` is absent, initialize it with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" init`. Inspect state with `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" status`, then immediately before every transition re-read `status` and query `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transitions "$STATUS"`. Never use `--force`; exit code 5 means re-read state and route from the returned phase, never bypass it. When status is `initialized` and `researching` is legal, run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition researching`. When status is `researching`, proceed without a transition. For every other status, stop and report the valid state precondition without writing artifacts or mutating state.
3. Confirm the repository root, current revision, default branch, and working-tree status using read-only Git operations only. Never fetch, switch branches, alter files, create worktrees, run generators, install dependencies, or contact external services.
4. Read the smallest relevant set of files. Find analogous behavior, public interfaces, tests, configuration, and dependency boundaries. Ground every conclusion in current file paths and line numbers.
5. Invoke the named `repository-researcher` agent in read-only mode. When the task spans multiple independent areas, invoke it concurrently once per area in a single batch rather than one call after another, then reconcile the returned evidence yourself — parallel fan-out only saves time if nothing downstream blocks on it. Its output is evidence, not authority: verify cited files and reject unsupported conclusions. Stop reading once additional files stop changing your conclusions; more reading past that point is not more accuracy, it delays the report.
6. Report: desired outcome, observed behavior, likely change locations, existing patterns, relevant tests, constraints, risks, assumptions, and open questions. Separate confirmed observations from inferences.
7. Save the verified report to `.agentic/research.md`, query legal destinations for `researching`, then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/workflow_state.py" --repo "$REPO" transition planning`.

Finish with a compact evidence table. Apart from the ignored research artifact and state transition, do not modify files or present a proposed change as implemented.
