#!/usr/bin/env python3
"""Small, durable state machine for evidence-driven engineering workflows."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any


VERSION = 1
STATE_DIRECTORY = ".agentic"
STATE_FILENAME = "workflow-state.json"
INITIAL_STATUS = "initialized"
TRANSITIONS = {
    "initialized": {"researching", "implementing", "blocked", "cancelled"},
    "researching": {"planning", "blocked", "cancelled"},
    "planning": {"plan_review", "blocked", "cancelled"},
    "plan_review": {"planning", "worktree_ready", "complete", "blocked", "cancelled"},
    "worktree_ready": {"implementing", "blocked", "cancelled"},
    "implementing": {"implementation_review", "blocked", "cancelled"},
    "implementation_review": {"implementing", "accepting", "blocked", "cancelled"},
    "accepting": {"implementing", "ready_to_ship", "blocked", "cancelled"},
    "ready_to_ship": {"committed", "blocked", "cancelled"},
    "committed": {"complete", "blocked", "cancelled"},
    "blocked": {"researching", "planning", "plan_review", "worktree_ready", "implementing", "implementation_review", "accepting", "ready_to_ship", "committed", "cancelled"},
    "complete": set(),
    "cancelled": set(),
}


class StateError(ValueError):
    """Raised when a workflow state cannot be trusted."""


def state_path(repository: Path) -> Path:
    return repository / STATE_DIRECTORY / STATE_FILENAME


def _validate_history(history: object, status: str) -> list[str]:
    if not isinstance(history, list) or not history or any(not isinstance(item, str) for item in history):
        raise StateError("history must be a non-empty list of statuses")
    if history[0] != INITIAL_STATUS or history[-1] != status:
        raise StateError("history must start at initialized and end at status")
    for source, target in zip(history, history[1:]):
        if target not in TRANSITIONS[source]:
            raise StateError(f"invalid recorded transition: {source} -> {target}")
    return history


def validate_state(data: object) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != {"version", "status", "history"}:
        raise StateError("state must contain only version, status, and history")
    if data["version"] != VERSION:
        raise StateError(f"unsupported workflow-state version: {data['version']!r}")
    status = data["status"]
    if not isinstance(status, str) or status not in TRANSITIONS:
        raise StateError("status is not a known workflow status")
    history = _validate_history(data["history"], status)
    return {"version": VERSION, "status": status, "history": history}


def read_state(repository: Path) -> dict[str, Any]:
    path = state_path(repository)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise StateError(f"workflow state does not exist: {path}") from error
    except (OSError, json.JSONDecodeError) as error:
        raise StateError(f"workflow state is unreadable: {path}") from error
    return validate_state(data)


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
        directory_descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_descriptor)
        finally:
            os.close(directory_descriptor)
    finally:
        try:
            temporary_path.unlink()
        except FileNotFoundError:
            pass


def write_state(repository: Path, state: object) -> dict[str, Any]:
    validated = validate_state(state)
    payload = (json.dumps(validated, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    _atomic_write(state_path(repository), payload)
    return validated


def initialize_state(repository: Path) -> dict[str, Any]:
    path = state_path(repository)
    if path.exists():
        return read_state(repository)
    return write_state(repository, {"version": VERSION, "status": INITIAL_STATUS, "history": [INITIAL_STATUS]})


def transition_state(repository: Path, target: str) -> dict[str, Any]:
    state = read_state(repository)
    if target not in TRANSITIONS.get(state["status"], set()):
        raise StateError(f"transition is not allowed: {state['status']} -> {target}")
    return write_state(repository, {**state, "status": target, "history": [*state["history"], target]})


def _validate_repository(repository: Path) -> Path:
    resolved = repository.resolve(strict=True)
    dot_git = resolved / ".git"
    if not dot_git.exists() or dot_git.is_symlink():
        raise StateError("repository must have a non-symlink .git entry")
    return resolved


def _safe_destination_path(repository: Path, relative_path: Path) -> Path:
    agentic_directory = repository / STATE_DIRECTORY
    if agentic_directory.is_symlink():
        raise StateError("destination .agentic directory must not be a symbolic link")
    target = repository / relative_path
    if target.exists() or target.is_symlink():
        raise StateError(f"destination already exists: {target}")
    return target


def transfer_state(repository: Path, destination: Path) -> dict[str, Any]:
    source_repository = _validate_repository(repository)
    destination_repository = _validate_repository(destination)
    if source_repository == destination_repository:
        raise StateError("source and destination repositories must differ")
    state = read_state(source_repository)
    artifacts = [Path(STATE_DIRECTORY) / STATE_FILENAME]
    artifacts.extend(Path(STATE_DIRECTORY) / f"{name}.md" for name in ("task", "research", "plan", "acceptance"))
    available: list[tuple[Path, bytes]] = []
    for relative_path in artifacts:
        source = source_repository / relative_path
        if source.exists():
            if source.is_symlink() or not source.is_file():
                raise StateError(f"source artifact must be a regular file: {source}")
            available.append((relative_path, source.read_bytes()))
    targets = [_safe_destination_path(destination_repository, relative_path) for relative_path, _ in available]
    try:
        for (relative_path, content), target in zip(available, targets):
            if relative_path.name == STATE_FILENAME:
                content = (json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
            _atomic_write(target, content)
    except OSError as error:
        for target in targets:
            try:
                target.unlink()
            except FileNotFoundError:
                pass
        raise StateError("workflow transfer failed and was rolled back") from error
    return state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init")
    subparsers.add_parser("status")
    transition_parser = subparsers.add_parser("transition")
    transition_parser.add_argument("status", choices=sorted(TRANSITIONS))
    transfer_parser = subparsers.add_parser("transfer")
    transfer_parser.add_argument("--to", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        repository = args.repo.resolve()
        if args.command == "init":
            result = initialize_state(repository)
        elif args.command == "transition":
            result = transition_state(repository, args.status)
        elif args.command == "transfer":
            result = transfer_state(repository, args.to)
        else:
            result = read_state(repository)
    except StateError as error:
        print(f"workflow-state: {error}", file=os.sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
