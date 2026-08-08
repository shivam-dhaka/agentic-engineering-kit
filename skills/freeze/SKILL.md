---
name: freeze
description: Restrict structured file write and edit tools to one allowed directory for the current session. Use during focused debugging, surgical refactors, generated-file updates, or any task where accidental edits outside a declared subtree must be blocked.
---

# Freeze

Restrict structured file mutations to one canonical directory. Keep a distinct absolute state-file path for each active session.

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
- Inspect every path in nested structured write or edit payloads.
- Block structured mutation tools whose target path cannot be determined.
- Permit read-only and unrelated tools.
- Use one state file per session; never share it between concurrent sessions.

This guard deliberately does not inspect shell commands or shell redirections. Pair it with a command guard or avoid shell-based writes when freeze must be enforced. Do not describe freeze as protection against `>`, `tee`, scripts, or other shell-mediated mutations.
