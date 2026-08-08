#!/usr/bin/env python3
"""Durable state machine for evidence-driven engineering workflows."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
import tempfile
from pathlib import Path
from typing import Any


VERSION = 2
LEGACY_VERSION = 1
STATE_DIRECTORY = ".agentic"
STATE_FILENAME = "workflow-state.json"
ACTIVITY_FILENAME = "workflow-activity.jsonl"
LOCK_FILENAME = "workflow-state.lock"
INITIAL_STATUS = "initialized"
REASON_REQUIRED_STATUSES = {"blocked", "cancelled"}
FORCED_RECOVERY_TARGETS = {
    "researching",
    "planning",
    "plan_review",
    "worktree_ready",
    "implementing",
    "implementation_review",
    "accepting",
}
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
    "blocked": {"cancelled"},
    "complete": set(),
    "cancelled": set(),
}
LEGACY_TRANSITIONS = {
    **{
        status: set(targets)
        for status, targets in TRANSITIONS.items()
        if status != "blocked"
    },
    "blocked": {
        "researching",
        "planning",
        "plan_review",
        "worktree_ready",
        "implementing",
        "implementation_review",
        "accepting",
        "ready_to_ship",
        "committed",
        "cancelled",
    },
}


class StateError(ValueError):
    """Raised when a workflow state cannot be trusted."""


class IllegalTransition(StateError):
    """Raised when a requested lifecycle edge is not declared."""


if os.name == "nt":
    import msvcrt
else:
    import fcntl


def _utc_timestamp() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def state_path(repository: Path) -> Path:
    return repository / STATE_DIRECTORY / STATE_FILENAME


def _agentic_directory(repository: Path) -> Path:
    directory = repository / STATE_DIRECTORY
    if directory.is_symlink():
        raise StateError("state storage directory must not be a symbolic link")
    return directory


def _assert_regular_storage_path(path: Path) -> None:
    if path.is_symlink():
        raise StateError(f"state storage file must not be a symbolic link: {path}")


@contextmanager
def _state_lock(repository: Path) -> Iterator[None]:
    directory = _agentic_directory(repository)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / LOCK_FILENAME
    _assert_regular_storage_path(path)
    with path.open("a+b") as handle:
        if os.name == "nt":
            handle.seek(0)
            if not handle.read(1):
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise StateError("history timestamp must be a UTC string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise StateError("history timestamp is invalid") from error
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise StateError("history timestamp must use UTC")
    return parsed


def _validate_history(history: object, status: str) -> list[dict[str, Any]]:
    if not isinstance(history, list) or not history:
        raise StateError("history must be a non-empty list of transition records")
    records: list[dict[str, Any]] = []
    previous = None
    previous_timestamp: datetime | None = None
    for index, record in enumerate(history):
        if not isinstance(record, dict):
            raise StateError("history records must be objects")
        allowed_keys = {"from", "to", "timestamp", "forced", "reason"}
        if set(record) - allowed_keys or not {
            "from",
            "to",
            "timestamp",
            "forced",
        }.issubset(record):
            raise StateError("history record has an invalid shape")
        source, target = record["from"], record["to"]
        if source is not None and (
            not isinstance(source, str) or source not in TRANSITIONS
        ):
            raise StateError("history source is not a known workflow status")
        if not isinstance(target, str) or target not in TRANSITIONS:
            raise StateError("history target is not a known workflow status")
        if not isinstance(record["forced"], bool):
            raise StateError("history forced must be boolean")
        if "reason" in record and (
            not isinstance(record["reason"], str) or not record["reason"].strip()
        ):
            raise StateError("history reason must be a non-empty string when present")
        timestamp = _parse_timestamp(record["timestamp"])
        if previous_timestamp is not None and timestamp < previous_timestamp:
            raise StateError("history timestamps must be nondecreasing")
        if index == 0:
            if source is not None or target != INITIAL_STATUS or record["forced"]:
                raise StateError(
                    "history must begin with an unforced initialized record"
                )
        else:
            if source != previous:
                raise StateError(
                    "history records must form a continuous transition chain"
                )
            if not record["forced"] and target not in allowed_transitions_for_status(
                previous, records
            ):
                raise StateError(f"invalid recorded transition: {source} -> {target}")
            if record["forced"] and (
                source != "blocked" or target not in FORCED_RECOVERY_TARGETS
            ):
                raise StateError(
                    "forced history records must describe a blocked non-delivery recovery"
                )
            needs_reason = record["forced"] or target in REASON_REQUIRED_STATUSES
            if needs_reason and "reason" not in record:
                raise StateError(
                    "forced, blocked, and cancelled history records require a reason"
                )
            if not needs_reason and "reason" in record:
                raise StateError(
                    "history reason is only valid for forced, blocked, or cancelled transitions"
                )
        records.append(dict(record))
        previous = target
        previous_timestamp = timestamp
    if previous != status:
        raise StateError("history must end at status")
    return records


def validate_state(data: object) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != {"version", "status", "history"}:
        raise StateError("state must contain only version, status, and history")
    if data["version"] != VERSION:
        raise StateError(f"unsupported workflow-state version: {data['version']!r}")
    status = data["status"]
    if not isinstance(status, str) or status not in TRANSITIONS:
        raise StateError("status is not a known workflow status")
    return {
        "version": VERSION,
        "status": status,
        "history": _validate_history(data["history"], status),
    }


def _migrate_legacy_state(data: object, timestamp: str) -> dict[str, Any]:
    if not isinstance(data, dict) or set(data) != {"version", "status", "history"}:
        raise StateError("legacy state must contain only version, status, and history")
    if type(data["version"]) is not int or data["version"] != LEGACY_VERSION:
        raise StateError(f"unsupported workflow-state version: {data['version']!r}")
    status = data["status"]
    history = data["history"]
    if not isinstance(status, str) or status not in LEGACY_TRANSITIONS:
        raise StateError("legacy status is not a known workflow status")
    if (
        not isinstance(history, list)
        or not history
        or any(not isinstance(item, str) for item in history)
    ):
        raise StateError("legacy history must be a non-empty list of statuses")
    if history[0] != INITIAL_STATUS or history[-1] != status:
        raise StateError("legacy history must start at initialized and end at status")
    records: list[dict[str, Any]] = [
        {"from": None, "to": INITIAL_STATUS, "timestamp": timestamp, "forced": False}
    ]
    for source, target in zip(history, history[1:]):
        if source not in LEGACY_TRANSITIONS or target not in LEGACY_TRANSITIONS[source]:
            raise StateError(f"invalid legacy transition: {source} -> {target}")
        forced = target not in allowed_transitions_for_status(source, records)
        record: dict[str, Any] = {
            "from": source,
            "to": target,
            "timestamp": timestamp,
            "forced": forced,
        }
        if forced or target in REASON_REQUIRED_STATUSES:
            record["reason"] = "migrated from workflow-state version 1"
        records.append(record)
    return validate_state({"version": VERSION, "status": status, "history": records})


def read_state(repository: Path) -> dict[str, Any]:
    _agentic_directory(repository)
    path = state_path(repository)
    _assert_regular_storage_path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise StateError(f"workflow state does not exist: {path}") from error
    except (OSError, json.JSONDecodeError) as error:
        raise StateError(f"workflow state is unreadable: {path}") from error
    if isinstance(data, dict) and data.get("version") == LEGACY_VERSION:
        try:
            modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        except OSError as error:
            raise StateError(
                f"workflow state metadata is unreadable: {path}"
            ) from error
        timestamp = modified.isoformat(timespec="microseconds").replace("+00:00", "Z")
        return _migrate_legacy_state(data, timestamp)
    return validate_state(data)


def _atomic_write(path: Path, payload: bytes) -> None:
    if path.parent.is_symlink() or path.is_symlink():
        raise StateError("refusing symbolic-link state storage")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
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


def _write_state_unlocked(repository: Path, state: object) -> dict[str, Any]:
    _agentic_directory(repository)
    validated = validate_state(state)
    payload = (
        json.dumps(validated, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")
    _atomic_write(state_path(repository), payload)
    return validated


def write_state(repository: Path, state: object) -> dict[str, Any]:
    with _state_lock(repository):
        return _write_state_unlocked(repository, state)


def initialize_state(repository: Path) -> dict[str, Any]:
    with _state_lock(repository):
        path = state_path(repository)
        _assert_regular_storage_path(path)
        if path.exists():
            return read_state(repository)
        record = {
            "from": None,
            "to": INITIAL_STATUS,
            "timestamp": _utc_timestamp(),
            "forced": False,
        }
        return _write_state_unlocked(
            repository,
            {"version": VERSION, "status": INITIAL_STATUS, "history": [record]},
        )


def allowed_transitions_for_status(
    status: str, history: list[dict[str, Any]] | None = None
) -> set[str]:
    if status not in TRANSITIONS:
        raise StateError("status is not a known workflow status")
    allowed = set(TRANSITIONS[status])
    if status == "blocked" and history:
        previous = history[-1].get("from")
        if isinstance(previous, str):
            allowed.add(previous)
    return allowed


def transition_state(
    repository: Path, target: str, *, force: bool = False, reason: str | None = None
) -> dict[str, Any]:
    normalized_reason = reason.strip() if isinstance(reason, str) else ""
    needs_reason = force or target in REASON_REQUIRED_STATUSES
    if needs_reason and not normalized_reason:
        raise StateError(
            "forced, blocked, and cancelled transitions require a non-empty reason"
        )
    if normalized_reason and not needs_reason:
        raise StateError(
            "a reason is only valid for forced, blocked, or cancelled transitions"
        )
    with _state_lock(repository):
        state = read_state(repository)
        source = state["status"]
        if target not in TRANSITIONS:
            raise StateError("target is not a known workflow status")
        if force and (source != "blocked" or target not in FORCED_RECOVERY_TARGETS):
            raise IllegalTransition(
                "--force is only allowed from blocked to a non-delivery recovery phase"
            )
        if (
            target not in allowed_transitions_for_status(source, state["history"])
            and not force
        ):
            allowed = (
                ", ".join(
                    sorted(allowed_transitions_for_status(source, state["history"]))
                )
                or "none"
            )
            raise IllegalTransition(
                f"transition is not allowed: {source} -> {target} (allowed: {allowed})"
            )
        record: dict[str, Any] = {
            "from": source,
            "to": target,
            "timestamp": _utc_timestamp(),
            "forced": force,
        }
        if normalized_reason:
            record["reason"] = normalized_reason
        result = _write_state_unlocked(
            repository,
            {**state, "status": target, "history": [*state["history"], record]},
        )
        _append_activity_event(repository, record)
        return result


def _append_activity_event(repository: Path, record: dict[str, Any]) -> None:
    """Best-effort event journal; a journal failure never invalidates persisted state."""
    try:
        directory = _agentic_directory(repository)
        path = directory / ACTIVITY_FILENAME
        _assert_regular_storage_path(path)
        event = {"event": "transition", **record}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
            )
            handle.flush()
            os.fsync(handle.fileno())
    except (OSError, StateError):
        print(
            "workflow-state: warning: activity event could not be recorded",
            file=os.sys.stderr,
        )
        return


def transitions_payload(
    status: str | None = None,
    history: list[dict[str, Any]] | None = None,
) -> dict[str, list[str]]:
    if status is not None:
        if status not in TRANSITIONS:
            raise StateError("status is not a known workflow status")
        return {status: sorted(allowed_transitions_for_status(status, history))}
    return {name: sorted(targets) for name, targets in sorted(TRANSITIONS.items())}


def _validate_repository(repository: Path) -> Path:
    resolved = repository.resolve(strict=True)
    dot_git = resolved / ".git"
    if not dot_git.exists() or dot_git.is_symlink():
        raise StateError("repository must have a non-symlink .git entry")
    return resolved


def _safe_destination_path(repository: Path, relative_path: Path) -> Path:
    agentic_directory = _agentic_directory(repository)
    target = repository / relative_path
    if target.exists() or target.is_symlink():
        raise StateError(f"destination already exists: {target}")
    if agentic_directory.is_symlink():
        raise StateError("destination .agentic directory must not be a symbolic link")
    return target


def transfer_state(repository: Path, destination: Path) -> dict[str, Any]:
    source_repository = _validate_repository(repository)
    destination_repository = _validate_repository(destination)
    if source_repository == destination_repository:
        raise StateError("source and destination repositories must differ")
    state = read_state(source_repository)
    artifacts = [Path(STATE_DIRECTORY) / STATE_FILENAME]
    artifacts.extend(
        Path(STATE_DIRECTORY) / f"{name}.md"
        for name in ("task", "research", "plan", "acceptance")
    )
    available: list[tuple[Path, bytes]] = []
    for relative_path in artifacts:
        source = source_repository / relative_path
        if source.exists():
            if source.is_symlink() or not source.is_file():
                raise StateError(f"source artifact must be a regular file: {source}")
            available.append((relative_path, source.read_bytes()))
    targets = [
        _safe_destination_path(destination_repository, relative_path)
        for relative_path, _ in available
    ]
    try:
        for (relative_path, content), target in zip(available, targets):
            if relative_path.name == STATE_FILENAME:
                content = (
                    json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n"
                ).encode("utf-8")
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
    transitions_parser = subparsers.add_parser("transitions")
    transitions_parser.add_argument("status", nargs="?", choices=sorted(TRANSITIONS))
    transition_parser = subparsers.add_parser("transition")
    transition_parser.add_argument("status", choices=sorted(TRANSITIONS))
    transition_parser.add_argument("--force", action="store_true")
    transition_parser.add_argument("--reason")
    transfer_parser = subparsers.add_parser("transfer")
    transfer_parser.add_argument("--to", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "transitions":
            history = None
            repository = args.repo.resolve()
            path = state_path(repository)
            if args.status == "blocked" and (path.exists() or path.is_symlink()):
                state = read_state(repository)
                if state["status"] == "blocked":
                    history = state["history"]
            print(json.dumps(transitions_payload(args.status, history), sort_keys=True))
            return 0
        repository = args.repo.resolve()
        if args.command == "init":
            result = initialize_state(repository)
        elif args.command == "transition":
            result = transition_state(
                repository, args.status, force=args.force, reason=args.reason
            )
        elif args.command == "transfer":
            result = transfer_state(repository, args.to)
        else:
            result = read_state(repository)
    except IllegalTransition as error:
        print(f"workflow-state: {error}", file=os.sys.stderr)
        return 5
    except StateError as error:
        print(f"workflow-state: {error}", file=os.sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
