#!/usr/bin/env python3
"""Persist SHA-bound review and acceptance evidence outside the worktree."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import re
from pathlib import Path
from typing import Any


VERSION = 1
KINDS = {"review", "acceptance"}
SHA_PATTERN = re.compile(r"^[0-9a-f]{40,64}$")
MAX_EVIDENCE_LENGTH = 10_000


class EvidenceError(ValueError):
    pass


def _is_git_directory(path: Path) -> bool:
    return path.is_dir() and (path / "HEAD").is_file() and ((path / "objects").is_dir() or (path / "commondir").is_file())


def git_directory(repository: Path) -> Path:
    if not repository.is_dir():
        raise EvidenceError("repository must be a directory")
    dot_git = repository / ".git"
    if dot_git.is_symlink():
        raise EvidenceError("repository .git entry must not be a symbolic link")
    if dot_git.is_file():
        line = dot_git.read_text(encoding="utf-8").strip()
        if line.startswith("gitdir: "):
            candidate = Path(line.removeprefix("gitdir: "))
            candidate = candidate if candidate.is_absolute() else repository / candidate
            try:
                candidate = candidate.resolve(strict=True)
            except OSError as error:
                raise EvidenceError("gitdir points to an unreadable directory") from error
            if _is_git_directory(candidate):
                return candidate
            raise EvidenceError("gitdir is not a valid git directory")
    if _is_git_directory(dot_git):
        return dot_git
    raise EvidenceError("repository does not have a readable .git directory")


def marker_path(repository: Path, kind: str) -> Path:
    if kind not in KINDS:
        raise EvidenceError("marker kind must be review or acceptance")
    return git_directory(repository) / "agentic-engineering-kit" / f"{kind}.json"


def _validate(marker: object, kind: str, sha: str | None = None) -> dict[str, Any]:
    if not isinstance(marker, dict) or set(marker) != {"version", "kind", "sha", "evidence"}:
        raise EvidenceError("marker has an invalid schema")
    if marker["version"] != VERSION or marker["kind"] != kind:
        raise EvidenceError("marker has an invalid version or kind")
    if not isinstance(marker["sha"], str) or not SHA_PATTERN.fullmatch(marker["sha"]):
        raise EvidenceError("marker SHA must be a full lowercase hexadecimal git SHA")
    if sha is not None and marker["sha"] != sha:
        raise EvidenceError("marker SHA does not match HEAD")
    evidence = marker["evidence"]
    if not isinstance(evidence, str) or not evidence.strip():
        raise EvidenceError("marker evidence must be text")
    if len(evidence) > MAX_EVIDENCE_LENGTH or any(ord(character) < 32 or ord(character) == 127 for character in evidence):
        raise EvidenceError("marker evidence contains unsafe characters or is too long")
    return marker


def _atomic_write(path: Path, content: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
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


def write_marker(repository: Path, kind: str, sha: str, evidence: str = "") -> dict[str, Any]:
    marker = _validate({"version": VERSION, "kind": kind, "sha": sha, "evidence": evidence}, kind)
    _atomic_write(marker_path(repository, kind), (json.dumps(marker, sort_keys=True, separators=(",", ":")) + "\n").encode())
    return marker


def read_marker(repository: Path, kind: str, sha: str | None = None) -> dict[str, Any]:
    path = marker_path(repository, kind)
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise EvidenceError(f"marker is unreadable: {path}") from error
    return _validate(marker, kind, sha)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    subparsers = parser.add_subparsers(dest="command", required=True)
    write = subparsers.add_parser("write")
    write.add_argument("kind", choices=sorted(KINDS))
    write.add_argument("--sha", required=True)
    write.add_argument("--evidence", default="")
    read = subparsers.add_parser("read")
    read.add_argument("kind", choices=sorted(KINDS))
    read.add_argument("--sha")
    args = parser.parse_args(argv)
    try:
        marker = write_marker(args.repo, args.kind, args.sha, args.evidence) if args.command == "write" else read_marker(args.repo, args.kind, args.sha)
    except EvidenceError as error:
        print(f"evidence-marker: {error}", file=os.sys.stderr)
        return 2
    print(json.dumps(marker, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
