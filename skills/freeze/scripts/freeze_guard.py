#!/usr/bin/env python3

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


ALLOW = 0
BLOCK = 2
INVALID = 64
PATH_KEYS = {
    "destination",
    "destination_path",
    "file_path",
    "filepath",
    "notebook_path",
    "path",
    "target_path",
}
MUTATION_WORDS = {
    "copy",
    "create",
    "delete",
    "edit",
    "insert",
    "move",
    "patch",
    "remove",
    "rename",
    "replace",
    "save",
    "unlink",
    "update",
    "write",
}
SHELL_WORDS = {"bash", "command", "exec", "execute", "run", "shell", "terminal"}


class GuardError(ValueError):
    pass


def _absolute_path(value: str, label: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise GuardError(f"{label} must be absolute")
    return path


def _state_path(value: str) -> Path:
    return _absolute_path(value, "state path")


def _canonical(value: str | Path, base: Path | None = None) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (base or Path.cwd()) / path
    return path.resolve(strict=False)


def _write_state(state_path: Path, root: Path) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"root": str(root), "version": 1}
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{state_path.name}.", dir=state_path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
        os.chmod(temporary_name, 0o600)
        os.replace(temporary_name, state_path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def _load_root(state_path: Path) -> Path | None:
    if not state_path.exists():
        return None
    try:
        decoded = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GuardError(f"cannot read state: {error}") from error
    if not isinstance(decoded, dict) or decoded.get("version") != 1 or not isinstance(decoded.get("root"), str):
        raise GuardError("state must contain version 1 and an absolute root")
    root = _absolute_path(decoded["root"], "stored root").resolve(strict=False)
    return root


def _tool_words(tool_name: str) -> set[str]:
    separated = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", tool_name)
    return {word for word in re.split(r"[^a-z0-9]+", separated.lower()) if word}


def _is_shell(tool_name: str) -> bool:
    words = _tool_words(tool_name)
    return bool(words & SHELL_WORDS) and not bool(words & MUTATION_WORDS)


def _is_mutation(tool_name: str) -> bool:
    words = _tool_words(tool_name)
    if words & {"goal", "message", "plan", "stdin"}:
        return False
    if words & {"diff", "edit", "editor", "patch", "write"}:
        return True
    return bool(words & {"file", "notebook", "path", "text"}) and bool(words & MUTATION_WORDS)


def _collect_paths(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = key.lower()
            if normalized in PATH_KEYS:
                if isinstance(child, str):
                    found.append(child)
                elif isinstance(child, list):
                    found.extend(item for item in child if isinstance(item, str))
            else:
                found.extend(_collect_paths(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_collect_paths(child))
    return found


def _contained(root: Path, target: Path) -> bool:
    try:
        return os.path.commonpath((str(root), str(target))) == str(root)
    except ValueError:
        return False


def _decode_payload(raw: str) -> dict[str, Any]:
    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError as error:
        raise GuardError(f"payload is not valid JSON: {error.msg}") from error
    if not isinstance(decoded, dict):
        raise GuardError("payload must be a JSON object")
    return decoded


def _read_payload(value: str | None) -> dict[str, Any]:
    raw = value if value is not None else sys.stdin.read()
    if not raw.strip():
        raise GuardError("provide a JSON payload")
    return _decode_payload(raw)


def _check(root: Path, payload: dict[str, Any]) -> tuple[bool, str | None]:
    tool_name = payload.get("tool_name", payload.get("tool", ""))
    if not isinstance(tool_name, str) or not tool_name:
        raise GuardError("payload must contain a string tool_name")
    if _is_shell(tool_name) or not _is_mutation(tool_name):
        return True, None
    tool_input = payload.get("tool_input", payload.get("input", {}))
    if not isinstance(tool_input, dict):
        raise GuardError("tool_input must be an object")
    paths = _collect_paths(tool_input)
    if not paths:
        return False, f"cannot determine a target path for structured mutation tool {tool_name}"
    cwd_value = payload.get("cwd", tool_input.get("cwd"))
    if cwd_value is not None and not isinstance(cwd_value, str):
        raise GuardError("cwd must be a string")
    base = _canonical(cwd_value) if cwd_value else Path.cwd().resolve(strict=False)
    for value in paths:
        target = _canonical(value, base)
        if not _contained(root, target):
            return False, f"target is outside frozen root: {target}"
    return True, None


def main() -> int:
    parser = argparse.ArgumentParser(description="Restrict structured file mutations to one directory")
    subparsers = parser.add_subparsers(dest="action", required=True)

    set_parser = subparsers.add_parser("set")
    set_parser.add_argument("root")
    set_parser.add_argument("--state", required=True)

    clear_parser = subparsers.add_parser("clear")
    clear_parser.add_argument("--state", required=True)

    show_parser = subparsers.add_parser("show")
    show_parser.add_argument("--state", required=True)

    check_parser = subparsers.add_parser("check")
    check_parser.add_argument("--state", required=True)
    check_parser.add_argument("--payload")

    namespace = parser.parse_args()
    try:
        state_path = _state_path(namespace.state)
        if namespace.action == "set":
            root_input = _absolute_path(namespace.root, "root")
            if not root_input.is_dir():
                raise GuardError("root must be an existing directory")
            root = root_input.resolve(strict=True)
            _write_state(state_path, root)
            print(root)
            return ALLOW
        if namespace.action == "clear":
            try:
                state_path.unlink()
            except FileNotFoundError:
                pass
            return ALLOW
        root = _load_root(state_path)
        if namespace.action == "show":
            if root is not None:
                print(root)
            return ALLOW
        if root is None:
            return ALLOW
        payload = _read_payload(namespace.payload)
        allowed, reason = _check(root, payload)
        if not allowed:
            print(f"BLOCKED: {reason}", file=sys.stderr)
            return BLOCK
        return ALLOW
    except GuardError as error:
        print(f"INVALID: {error}", file=sys.stderr)
        return INVALID


if __name__ == "__main__":
    raise SystemExit(main())
