---
name: careful
description: Guard a session against destructive command execution by validating shell, Git, filesystem, container, cloud, cluster, and infrastructure-as-code commands before they run. Use when touching valuable data, production-like environments, repositories with local changes, deletion operations, force operations, or risky administrative workflows.
---

# Careful

Treat destructive operations as blocked for the current session. Continue with read-only inspection and reversible alternatives.

## Use the validator

Run the validator bundled with this plugin before each shell command while this skill is active:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/careful/scripts/validate_command.py" -- git status
python3 "${CLAUDE_PLUGIN_ROOT}/skills/careful/scripts/validate_command.py" -- bash -lc "terraform plan"
```

The script also accepts a hook-style JSON object on standard input. It reads `command` or `cmd` from the object or its `tool_input` object.

Exit codes:

- `0`: allow the command.
- `2`: block a destructive command and print the reason.
- `64`: reject malformed validator input.

The validator parses compound shell commands and recursively inspects common wrappers such as `sh -c`, `bash -lc`, `sudo`, `env`, `command`, `eval`, `ssh`, and `xargs`. It blocks destructive filesystem actions, destructive Git operations, and common infrastructure deletion or destruction commands. It never executes the inspected command.

## Working rules

- Resolve targets with read-only commands before proposing a mutation.
- Prefer previews, plans, dry runs, backups, trash, and additive changes.
- Do not weaken or bypass the guard to finish a task.
- If a blocked operation is genuinely required, stop and ask the user to end careful mode or explicitly authorize that exact action.
- Treat an unrecognized high-impact command as unsafe and request review.
