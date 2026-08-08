#!/usr/bin/env python3

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from install import (
    InstallError,
    MANIFEST_NAME,
    _destination_path,
    _verify_owned_file,
    default_target_root,
    load_manifest,
)

__all__ = ["main", "uninstall"]


def uninstall(target_root: Path, *, dry_run: bool = False) -> list[str]:
    expanded_target = target_root.expanduser()
    if expanded_target.is_symlink():
        raise InstallError(f"target root must not be a symbolic link: {expanded_target}")
    resolved_target = expanded_target.resolve(strict=False)
    if not resolved_target.is_dir():
        raise InstallError(f"target root is not a directory: {resolved_target}")
    manifest = load_manifest(resolved_target, required=True)
    if manifest is None:
        raise InstallError("installation manifest is required")
    for relative_path, expected_checksum in manifest.files.items():
        _verify_owned_file(resolved_target, relative_path, expected_checksum)
    messages = [
        f"remove: {_destination_path(resolved_target, relative_path)}" for relative_path in sorted(manifest.files)
    ]
    messages.append(f"remove manifest: {resolved_target / MANIFEST_NAME}")
    if dry_run:
        return messages
    for relative_path in sorted(manifest.files):
        destination = _destination_path(resolved_target, relative_path)
        if destination.exists():
            destination.unlink()
    (resolved_target / MANIFEST_NAME).unlink()
    return messages


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Safely remove files owned by Agentic Engineering Kit.")
    parser.add_argument("--target-root", type=Path, default=default_target_root(), help="installed plugin directory")
    parser.add_argument("--dry-run", action="store_true", help="show removals without changing files")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    try:
        messages = uninstall(arguments.target_root, dry_run=arguments.dry_run)
    except InstallError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    prefix = "dry-run" if arguments.dry_run else "done"
    for message in messages:
        print(f"{prefix}: {message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
