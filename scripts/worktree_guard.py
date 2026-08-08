#!/usr/bin/env python3
"""Plan safe git worktree creation; execution requires --apply."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


BRANCH_PATTERN = re.compile(r"^(?![-.])(?!.*(?://|\.\.|@\{|[~^:?*\\[\s]))[^/]+(?:/[^/]+)*$")


class WorktreeError(ValueError):
    pass


def validate_branch(branch: str) -> str:
    if branch in {"main", "master"} or not BRANCH_PATTERN.fullmatch(branch) or branch.endswith("/") or branch.endswith("."):
        raise WorktreeError("branch must be a safe non-main branch name")
    return branch


def _has_symlink_component(path: Path) -> bool:
    current = Path(path.anchor)
    for component in path.parts[1:]:
        current /= component
        if current.is_symlink():
            return True
    return False


def validate_path(repository: Path, requested_path: Path) -> Path:
    if any(component == ".." for component in requested_path.parts):
        raise WorktreeError("worktree path must not contain traversal")
    candidate = requested_path if requested_path.is_absolute() else repository.parent / requested_path
    candidate = Path(os.path.abspath(candidate))
    if candidate == repository or repository in candidate.parents:
        raise WorktreeError("worktree path must be outside the repository")
    if candidate.exists() or candidate.is_symlink():
        raise WorktreeError("worktree path must not already exist")
    if _has_symlink_component(candidate.parent):
        raise WorktreeError("worktree path must not pass through a symbolic link")
    return candidate


def _git(repository: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(repository), *arguments], check=True, capture_output=True, text=True)


def _worktree_records(repository: Path) -> list[dict[str, str]]:
    result = _git(repository, "worktree", "list", "--porcelain")
    records: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in result.stdout.splitlines() + [""]:
        if not line:
            if current:
                records.append(current)
                current = {}
        else:
            key, _, value = line.partition(" ")
            current[key] = value
    return records


def _reject_tracked_agentic_paths(repository: Path, revision: str) -> None:
    result = _git(repository, "ls-tree", "-r", "--name-only", revision)
    if any(path == ".agentic" or path.startswith(".agentic/") for path in result.stdout.splitlines()):
        raise WorktreeError("target revision tracks .agentic paths that would block workflow transfer")


def plan_worktree(repository: Path, branch: str, requested_path: Path) -> dict[str, str | bool]:
    resolved_repository = repository.resolve(strict=True)
    try:
        _git(resolved_repository, "rev-parse", "--is-inside-work-tree")
        branch_exists = _git(resolved_repository, "show-ref", "--verify", "--quiet", f"refs/heads/{validate_branch(branch)}").returncode == 0
    except subprocess.CalledProcessError as error:
        if error.returncode != 1:
            raise WorktreeError("repository is not a valid git worktree") from error
        branch_exists = False
    path = validate_path(resolved_repository, requested_path)
    records = _worktree_records(resolved_repository)
    canonical_path = str(path.resolve(strict=False))
    if any(str(Path(record["worktree"]).resolve(strict=False)) == canonical_path for record in records if "worktree" in record):
        raise WorktreeError("target path is already registered as a worktree")
    if branch_exists and any(record.get("branch") == f"refs/heads/{branch}" for record in records):
        raise WorktreeError("branch is already checked out in a worktree")
    _reject_tracked_agentic_paths(resolved_repository, branch if branch_exists else "HEAD")
    return {
        "repository": str(resolved_repository),
        "branch": validate_branch(branch),
        "path": str(path),
        "operation": "git worktree add",
        "branch_exists": branch_exists,
    }


def apply_worktree(plan: dict[str, str | bool]) -> None:
    command = ["git", "-C", str(plan["repository"]), "worktree", "add"]
    if not plan["branch_exists"]:
        command.extend(["-b", str(plan["branch"]), str(plan["path"])])
    else:
        command.extend([str(plan["path"]), str(plan["branch"])])
    subprocess.run(command, check=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--branch", required=True)
    parser.add_argument("--path", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    try:
        plan = plan_worktree(args.repo, args.branch, args.path)
        if args.apply:
            apply_worktree(plan)
    except (OSError, WorktreeError, subprocess.CalledProcessError) as error:
        print(f"worktree-guard: {error}", file=sys.stderr)
        return 2
    print(json.dumps(plan, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
