# Contributing

Thank you for improving Agentic Engineering Kit.

## Before changing files

1. Open an issue for substantial behavior or architecture changes.
2. Keep the change focused on one problem.
3. Find the closest existing command, agent, or skill and follow its structure.
4. Do not add secrets, organization-specific identifiers, private URLs, or generated attribution.

## Local verification

Python 3.10 or newer, Node.js 22, and Make are required. Run:

```bash
make check
```

The check includes a whole-tree publication audit. Maintainers can add a private, uncommitted deny-pattern file for organization-specific release checks with `python3 scripts/release_audit.py . --deny-pattern-file /absolute/path/to/private-patterns.txt`.

Pull requests do not run hosted CI automatically. The repository workflow is manual-only (`workflow_dispatch`) to avoid consuming runner time without an explicit request. Include the local command and its result in the pull request description. A maintainer may manually dispatch the workflow when additional verification is useful.

Changes to installation behavior must include tests for conflicts, modified owned files, unsafe paths, dry runs, and round-trip removal where applicable.

Workflow changes must keep command, agent, state-machine, and evidence-marker contracts aligned. Add regression coverage for rejected lifecycle transitions, unsafe worktree inputs, stale evidence, and pull-request command parser variants.

## Pull requests

- Explain the user-visible outcome and the reason for the change.
- List the verification performed.
- Call out security or compatibility trade-offs.
- Keep generated files and local installation manifests out of commits.
- Address review findings with follow-up commits rather than hiding failures.

Repository approval and merge requirements are enforced through GitHub branch rules, not by scripts in this repository. Maintainers should configure protected branches, required approving reviews, and merge restrictions in repository settings.

By contributing, you agree that your contribution is licensed under the MIT License.
