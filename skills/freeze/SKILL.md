---
name: freeze
description: Restrict structured file write and edit tools to one allowed directory for the current session. Use during focused debugging, surgical refactors, generated-file updates, or any task where accidental edits outside a declared subtree must be blocked.
---

# Freeze

Restrict structured file mutations to one canonical directory. Keep a distinct absolute state-file path for each active session.

## When to invoke

Activate this skill whenever a task should only ever touch one subtree and a stray edit outside it would be an actual problem — adding diagnostic logging while investigating a bug, a surgical refactor confined to one module, or regenerating files under a specific output directory. It is a guardrail against scope creep during focused work, not a permissions system — treat a blocked write as a prompt to double-check *why* the edit reached outside the declared root before working around it.

## Activate

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/freeze/scripts/freeze_guard.py" set /workspace/project --state /tmp/aek-session/freeze.json
```

Use `check` as a pre-tool validator for hook-style JSON containing `tool_name` and `tool_input`:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/freeze/scripts/freeze_guard.py" check --state /tmp/aek-session/freeze.json --payload '{"tool_name":"write","tool_input":{"file_path":"/workspace/project/file.txt"}}'
```

Inspect or disable the guard with `show` and `clear`. Exit codes are `0` for allow or success, `2` for a blocked mutation, and `64` for malformed input or state.

## Enforcement model

- Canonicalize the configured root and every target before comparing them.
- Allow a target only when it is the root or is contained by the root after resolving `..` and symlinks.
- Inspect every path in nested structured write or edit payloads — a single tool call with multiple file targets (a multi-edit, a batch write) is checked target by target, and any one target outside the root blocks the whole call.
- Block structured mutation tools whose target path cannot be determined at all, rather than assuming they're safe by default.
- Permit read-only and unrelated tools without inspection.
- Use one state file per session; never share it between concurrent sessions — two sessions pointed at the same state file will race on `set`/`clear` and can silently widen or narrow each other's frozen root.

This guard deliberately does not inspect shell commands or shell redirections. Pair it with the `careful` skill (or avoid shell-based writes entirely) when the freeze must be enforced against `>`, `tee`, `sed -i`, or scripted writers — do not describe freeze as protection against those.

## Working rules

- Set the root to the narrowest directory that still covers the actual task — a whole repository defeats the purpose; a single module or output directory is usually right.
- When a check blocks a legitimate edit, that's a signal the task has grown beyond its original scope — re-scope the frozen root deliberately (re-run `set`) rather than routing the edit around the guard.
- Re-run `show` if you're unsure what's currently frozen before assuming a blocked result is a bug rather than working as intended.
- `clear` the guard once the focused task is done, rather than leaving a stale root active for unrelated follow-up work in the same session.

## Gotchas

- Relative paths in a payload resolve against an explicit `cwd` in the payload when present, and against the guard process's own working directory otherwise — a caller in a different directory than expected can produce a surprising allow or block. Prefer absolute paths in tool payloads when precision matters.
- A symlink inside the frozen root that points outside it is treated as an escape and blocked, by design — don't rely on a symlink to reach outside the root "just this once."
- The state file is written with restrictive permissions and an absolute path is required by design — a relative `--state` argument is rejected rather than silently resolved against the current directory.
