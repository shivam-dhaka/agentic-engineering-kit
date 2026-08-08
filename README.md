# Agentic Engineering Kit

Agentic Engineering Kit is a from-scratch Claude Code plugin containing broadly applicable commands, agents, skills, and a provider-independent review core for disciplined software delivery. It emphasizes small changes, explicit evidence, independent review, and safe local installation.

The repository is intentionally readable. Commands describe repeatable workflows, agents separate implementation from review, and skills hold reusable engineering guidance. Optional hooks are packaged separately and are never enabled by the installer unless requested.

## What is included

- `commands/`: user-invoked engineering workflows
- `agents/`: focused implementation and review roles
- `skills/`: reusable practices loaded by the workflows
- `src/`: dependency-free runtime used by the review workflow
- `hooks/`: optional host hook configuration
- `.claude-plugin/plugin.json`: plugin metadata
- `scripts/`: dependency-free installation and removal tools

## Delivery workflows

The plugin includes a complete path from task intake to a reviewed pull request:

- `/kickoff`: validate a task, collect repository evidence, review a plan, prepare an isolated worktree, and select the standard or dual-loop route.
- `/research` and `/plan`: produce read-only research and an independently challenged implementation plan.
- `/worktree`: preflight and, only after explicit approval, create a non-main feature worktree.
- `/work`: implement an approved plan, run verification, check acceptance criteria, and review the local diff.
- `/dual-loop`: alternate independent planning, implementation, and review roles with a strict iteration limit.
- `/bugfix`: reproduce a defect, add a failing test, make the smallest fix, and verify it independently.
- `/review`: run the six-lens review pipeline already included in the kit.
- `/ship`: prepare commit, push, and pull-request actions as separate approval-gated steps. It never merges.

Workflow artifacts live under the selected repository's `.agentic/` directory and must remain uncommitted. The bundled state helper records a queryable lifecycle graph, enforces only declared transitions, serializes concurrent writers with a local advisory lock, and uses same-directory atomic writes. Use `workflow_state.py transitions` to inspect the graph or the allowed next phases from a recorded phase. Each accepted transition adds structured local history to the workflow record. A best-effort local activity log may also record completed phase changes for troubleshooting; it is not approval evidence and a logging failure must not turn a completed state write into a failed workflow.

The resume route is driven by the recorded phase and the declared graph, rather than by reconstructing progress from conversation history. Recovery is explicit: commands must select a legal recovery transition and record why. The `--force` option exists only for carefully reviewed recovery from an already recorded `blocked` phase into a non-delivery phase; it cannot reopen completed or cancelled work or jump into shipping. It records that exceptional choice in local history. Commands must not use `--force` as a shortcut around evidence, review, acceptance, or delivery safeguards.

Version 2 workflow records use structured transition history. The runtime can still read compatible version 1 records created by earlier kit versions and normalizes them in memory; the next successful transition writes the record in version 2 format. Legacy recovery jumps that would bypass the current delivery safeguards are rejected for manual inspection.

State transfer into a worktree is a snapshot handoff. After it succeeds, workflow commands treat only the worktree copy as active and must not advance the source copy.

The supporting agents keep repository research, planning, plan review, implementation, acceptance, and workflow audit as distinct roles. Their reports are evidence for the orchestrating command, not automatic approval.

## Install

Python 3.10 or newer is required. The installer uses only the Python standard library.

Preview the default installation first:

```bash
python3 scripts/install.py --dry-run
```

Install into the default dedicated plugin directory:

```bash
python3 scripts/install.py
```

Start Claude Code with the installed plugin directory:

```bash
claude --plugin-dir "${HOME}/.claude/plugins/agentic-engineering-kit"
```

Installing files does not edit shared settings and does not enable the plugin globally. Pass `--plugin-dir` when starting a session, or add the repository through a plugin marketplace after publishing it.

Choose another plugin directory when the host uses a custom location:

```bash
python3 scripts/install.py --target-root /absolute/path/to/agentic-engineering-kit
```

Use that same absolute path with `claude --plugin-dir`.

Hooks are opt-in. A later reinstall preserves the previous hook choice unless it is explicitly changed:

```bash
python3 scripts/install.py --with-hooks
python3 scripts/install.py --without-hooks
```

The optional pre-tool hook blocks recognized `gh pr create` commands unless both review and acceptance evidence match the current commit. It does not merge, approve, push, or alter repository settings. Restart the host after changing hook installation so its hook registry is reloaded.

The installer records SHA-256 checksums in `.agentic-engineering-kit-install.json`. It refuses to overwrite files it does not own and refuses to replace or remove owned files that were modified after installation. It also rejects unsafe manifest paths and symbolic-link destinations.

The workflow runtime, including the lifecycle graph helper, is installed automatically with every standard installation. Hooks remain optional.

## Uninstall

Preview removal:

```bash
python3 scripts/uninstall.py --dry-run
```

Remove the default installation:

```bash
python3 scripts/uninstall.py
```

Use the same custom root that was passed during installation:

```bash
python3 scripts/uninstall.py --target-root /absolute/path/to/agentic-engineering-kit
```

Uninstall removes only files listed in the ownership manifest whose current checksums still match. It leaves unrelated files and all directories untouched.

## Review architecture

The kit treats implementation and review as separate responsibilities:

1. A workflow frames the outcome and identifies risky assumptions.
2. An implementation role makes the smallest complete change and records verification evidence.
3. An independent review role tries to refute the result, checks contracts and tests, and returns concrete findings.
4. The workflow resolves findings before the change is considered ready.

These repository files provide process guidance; they do not grant or enforce repository approval. Required reviewers, protected branches, merge restrictions, and approval counts must be configured with GitHub branch rules.

## Tests and CI policy

Local verification requires Python 3.10 or newer, Node.js 22, and Make.

Run the full local check before opening or updating a pull request:

```bash
make check
```

Pull requests do **not** start CI in this repository. The workflow in `.github/workflows/ci.yml` supports `workflow_dispatch` only so that hosted runner usage is always an explicit choice. Contributors are responsible for running the tests locally and including the result in their pull request.

To run the checks individually:

```bash
make lint
make test
make audit
```

`make audit` scans the repository for secret-shaped content, private home paths, symbolic links, binaries, sensitive file types, and oversized artifacts. For organization-specific terms, keep a private regular-expression list outside the repository and run `python3 scripts/release_audit.py . --deny-pattern-file /absolute/path/to/private-patterns.txt`.

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution checklist and [SECURITY.md](SECURITY.md) for responsible vulnerability reporting.

## License

MIT. See [LICENSE](LICENSE).
