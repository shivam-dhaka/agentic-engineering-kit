---
name: careful
description: Guard a session against destructive command execution by validating shell, Git, filesystem, container, cloud, cluster, and infrastructure-as-code commands before they run. Use when touching valuable data, production-like environments, repositories with local changes, deletion operations, force operations, or risky administrative workflows.
---

# Careful

Treat destructive operations as blocked for the current session. Continue with read-only inspection and reversible alternatives.

## When to invoke

Activate this skill before starting work that touches anything expensive to lose: production or production-like data, a database, a repository with uncommitted or unpushed local changes, a shared cloud project, or a Kubernetes cluster with live workloads. It is a deliberate friction device — invoke it precisely because the task ahead has a plausible path to an irreversible mistake, not as a default for routine local work.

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

The validator parses compound shell commands (`;`, `&&`, `||`, pipes, subshells, command substitution) and recursively inspects common wrappers such as `sh -c`, `bash -lc`, `sudo`, `env`, `command`, `eval`, `ssh`, `xargs`, `nice`, `timeout`, `busybox`, `time`, and `stdbuf`. It blocks destructive filesystem actions (`rm`, `shred`, `truncate`, `find -delete`, an overwriting `>` redirect, `dd` with an output target, `tee` without append), destructive Git operations (`reset`, `checkout` that discards changes, `clean`, force/deleting `push`, branch/tag/stash/reflog/worktree deletion), and common infrastructure deletion or destruction commands across Terraform/OpenTofu, kubectl, Helm, Docker/Podman, Pulumi, and the major cloud CLIs. It never executes the inspected command — it only parses and reports.

Scope: the validator reasons about the shell command string you hand it. It does not intercept structured file-mutation tool calls (Write/Edit-style tools) — pair this skill with the `freeze` skill if you also need to constrain which directory those tools can touch.

## Working rules

- Resolve targets with read-only commands before proposing a mutation — `git status`, `git diff --stat`, `terraform plan`, `kubectl get` before anything that changes state.
- Prefer previews, plans, dry runs, backups, trash, and additive changes over destructive equivalents.
- Do not weaken or bypass the guard to finish a task — a blocked command is a signal to slow down, not an obstacle to route around.
- If a blocked operation is genuinely required, stop and ask the user to end careful mode or explicitly authorize that exact action. Never reinterpret a standing "be careful" instruction as authorization for one specific destructive command.
- Treat an unrecognized high-impact command (one that doesn't match a known destructive pattern but still looks capable of doing damage) as unsafe and request review rather than assuming the absence of a match means it's safe.

## Gotchas

- The validator only sees what you pass it. A destructive command run directly, without being handed to the validator first, is not caught — the discipline of invoking it before every command is what makes this skill work, not a background hook.
- A command that reads as harmless in isolation but is destructive once expanded (a variable holding `rm -rf`, a script invoked positionally) may not be visible to static parsing — treat unfamiliar scripts and indirect invocations with the same suspicion as a literal destructive command.
- Blocking is binary per command; there's no partial-allow. If a compound command has one destructive segment and nine safe ones, the whole line is blocked — split it and run the safe parts separately.
