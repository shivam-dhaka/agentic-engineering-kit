#!/usr/bin/env python3

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Iterable, Mapping, Sequence

__all__ = [
    "InstallError",
    "InstallManifest",
    "KIT_NAME",
    "MANIFEST_NAME",
    "SCHEMA_VERSION",
    "default_target_root",
    "install",
    "load_manifest",
    "main",
    "safe_relative_path",
    "sha256_file",
]

KIT_NAME = "agentic-engineering-kit"
KIT_VERSION = "1.2.0"
SCHEMA_VERSION = 1
MANIFEST_NAME = ".agentic-engineering-kit-install.json"
REQUIRED_FILES = (
    ".claude-plugin/plugin.json",
    "LICENSE",
    "README.md",
    "scripts/install.py",
    "scripts/uninstall.py",
    "scripts/evidence_marker.py",
    "scripts/pre_pr_gate.py",
    "scripts/workflow_state.py",
    "scripts/worktree_guard.py",
)
REQUIRED_DIRECTORIES = ("agents", "commands", "skills", "src")
OPTIONAL_HOOK_DIRECTORY = "hooks"
WINDOWS_RESERVED_NAMES = {
    "AUX",
    "CON",
    "NUL",
    "PRN",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


class InstallError(RuntimeError):
    pass


@dataclass(frozen=True)
class InstallManifest:
    version: str
    hooks_enabled: bool
    files: Mapping[str, str]

    def to_json(self) -> str:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "name": KIT_NAME,
            "version": self.version,
            "hooks_enabled": self.hooks_enabled,
            "files": dict(sorted(self.files.items())),
        }
        return json.dumps(payload, indent=2, sort_keys=True) + "\n"


@dataclass(frozen=True)
class InstallPlan:
    source_files: Mapping[str, Path]
    checksums: Mapping[str, str]
    stale_files: tuple[str, ...]
    hooks_enabled: bool


@dataclass(frozen=True)
class RollbackSnapshot:
    backup_root: Path
    existing_files: frozenset[str]
    manifest_existed: bool
    target_existed: bool


def default_target_root() -> Path:
    return Path.home() / ".claude" / "plugins" / KIT_NAME


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_relative_path(value: str) -> PurePosixPath:
    if not value or "\x00" in value or "\\" in value:
        raise InstallError(f"unsafe relative path: {value!r}")
    posix_path = PurePosixPath(value)
    windows_path = PureWindowsPath(value)
    if posix_path.is_absolute() or windows_path.is_absolute() or windows_path.drive:
        raise InstallError(f"unsafe relative path: {value!r}")
    if any(part in {"", ".", ".."} for part in posix_path.parts):
        raise InstallError(f"unsafe relative path: {value!r}")
    for part in posix_path.parts:
        if ":" in part or any(ord(character) < 32 for character in part):
            raise InstallError(f"unsafe relative path: {value!r}")
        if part.rstrip(" .") != part or part.split(".", 1)[0].upper() in WINDOWS_RESERVED_NAMES:
            raise InstallError(f"non-portable relative path: {value!r}")
    if posix_path.as_posix() != value:
        raise InstallError(f"non-canonical relative path: {value!r}")
    return posix_path


def _validate_checksum(value: object, relative_path: str) -> str:
    if not isinstance(value, str) or len(value) != 64:
        raise InstallError(f"invalid checksum for {relative_path!r}")
    try:
        int(value, 16)
    except ValueError as error:
        raise InstallError(f"invalid checksum for {relative_path!r}") from error
    return value.lower()


def load_manifest(target_root: Path, *, required: bool = False) -> InstallManifest | None:
    manifest_path = target_root / MANIFEST_NAME
    if manifest_path.is_symlink():
        raise InstallError(f"refusing symbolic-link manifest: {manifest_path}")
    if not manifest_path.exists():
        if required:
            raise InstallError(f"installation manifest not found: {manifest_path}")
        return None
    if not manifest_path.is_file():
        raise InstallError(f"installation manifest is not a regular file: {manifest_path}")
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise InstallError(f"cannot read installation manifest: {manifest_path}") from error
    if not isinstance(payload, dict):
        raise InstallError("installation manifest must contain a JSON object")
    if payload.get("schema_version") != SCHEMA_VERSION or payload.get("name") != KIT_NAME:
        raise InstallError("installation manifest has an unsupported owner or schema")
    version = payload.get("version")
    hooks_enabled = payload.get("hooks_enabled")
    raw_files = payload.get("files")
    if not isinstance(version, str) or not version:
        raise InstallError("installation manifest has an invalid version")
    if not isinstance(hooks_enabled, bool):
        raise InstallError("installation manifest has an invalid hooks_enabled value")
    if not isinstance(raw_files, dict):
        raise InstallError("installation manifest has an invalid files mapping")
    files: dict[str, str] = {}
    for raw_path, raw_checksum in raw_files.items():
        if not isinstance(raw_path, str):
            raise InstallError("installation manifest paths must be strings")
        relative_path = safe_relative_path(raw_path).as_posix()
        if relative_path == MANIFEST_NAME:
            raise InstallError("installation manifest cannot own itself")
        files[relative_path] = _validate_checksum(raw_checksum, relative_path)
    return InstallManifest(version=version, hooks_enabled=hooks_enabled, files=files)


def _validate_roots(source_root: Path, target_root: Path) -> tuple[Path, Path]:
    resolved_source = source_root.expanduser().resolve()
    expanded_target = target_root.expanduser()
    if expanded_target.is_symlink():
        raise InstallError(f"target root must not be a symbolic link: {expanded_target}")
    resolved_target = expanded_target.resolve(strict=False)
    if not resolved_source.is_dir():
        raise InstallError(f"source root is not a directory: {resolved_source}")
    if resolved_target.exists() and not resolved_target.is_dir():
        raise InstallError(f"target root is not a directory: {resolved_target}")
    if (
        resolved_source == resolved_target
        or resolved_source in resolved_target.parents
        or resolved_target in resolved_source.parents
    ):
        raise InstallError("source and target roots must not overlap")
    return resolved_source, resolved_target


def _source_files_in(directory: Path, source_root: Path) -> Iterable[tuple[str, Path]]:
    if not directory.is_dir() or directory.is_symlink():
        raise InstallError(f"required source directory is missing or unsafe: {directory}")
    found_file = False
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise InstallError(f"symbolic links are not installable: {path}")
        if path.is_file():
            relative_parts = path.relative_to(source_root).parts
            if "__pycache__" in relative_parts or path.suffix in {".pyc", ".pyo"} or path.name == ".DS_Store":
                continue
            found_file = True
            relative_path = path.relative_to(source_root).as_posix()
            safe_relative_path(relative_path)
            yield relative_path, path
    if not found_file:
        raise InstallError(f"required source directory is empty: {directory}")


def _ensure_portable_path_uniqueness(relative_paths: Iterable[str]) -> None:
    portable_paths: dict[str, str] = {}
    for relative_path in relative_paths:
        portable_key = relative_path.casefold()
        previous_path = portable_paths.get(portable_key)
        if previous_path is not None and previous_path != relative_path:
            paths = f"{previous_path}, {relative_path}"
            raise InstallError(f"source paths collide on case-insensitive filesystems: {paths}")
        portable_paths[portable_key] = relative_path


def _collect_source_files(source_root: Path, hooks_enabled: bool) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for relative_value in REQUIRED_FILES:
        relative_path = safe_relative_path(relative_value)
        source_path = source_root.joinpath(*relative_path.parts)
        if not source_path.is_file() or source_path.is_symlink():
            raise InstallError(f"required source file is missing or unsafe: {source_path}")
        files[relative_path.as_posix()] = source_path
    for directory_name in REQUIRED_DIRECTORIES:
        files.update(_source_files_in(source_root / directory_name, source_root))
    if hooks_enabled:
        files.update(_source_files_in(source_root / OPTIONAL_HOOK_DIRECTORY, source_root))
    _ensure_portable_path_uniqueness(files)
    return dict(sorted(files.items()))


def _destination_path(target_root: Path, relative_value: str) -> Path:
    relative_path = safe_relative_path(relative_value)
    destination = target_root.joinpath(*relative_path.parts)
    current = target_root
    for part in relative_path.parts:
        current = current / part
        if current.is_symlink():
            raise InstallError(f"refusing symbolic-link destination: {current}")
    resolved_destination = destination.resolve(strict=False)
    if resolved_destination != target_root and target_root not in resolved_destination.parents:
        raise InstallError(f"destination escapes target root: {relative_value!r}")
    return destination


def _verify_owned_file(target_root: Path, relative_path: str, expected_checksum: str) -> None:
    destination = _destination_path(target_root, relative_path)
    if not destination.exists():
        return
    if not destination.is_file():
        raise InstallError(f"owned path is not a regular file: {destination}")
    actual_checksum = sha256_file(destination)
    if actual_checksum != expected_checksum:
        raise InstallError(f"owned file was modified; refusing to replace or remove it: {destination}")


def _build_plan(
    source_root: Path,
    target_root: Path,
    hooks_enabled: bool,
    previous_manifest: InstallManifest | None,
) -> InstallPlan:
    source_files = _collect_source_files(source_root, hooks_enabled)
    checksums = {relative_path: sha256_file(path) for relative_path, path in source_files.items()}
    previous_files = previous_manifest.files if previous_manifest else {}
    for relative_path in source_files:
        destination = _destination_path(target_root, relative_path)
        if destination.exists() and relative_path not in previous_files:
            raise InstallError(f"unowned destination already exists; refusing to overwrite it: {destination}")
        if relative_path in previous_files:
            _verify_owned_file(target_root, relative_path, previous_files[relative_path])
    stale_files = tuple(sorted(set(previous_files) - set(source_files)))
    for relative_path in stale_files:
        _verify_owned_file(target_root, relative_path, previous_files[relative_path])
    return InstallPlan(
        source_files=source_files,
        checksums=checksums,
        stale_files=stale_files,
        hooks_enabled=hooks_enabled,
    )


def _atomic_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".aek-", dir=destination.parent, delete=False) as handle:
            temporary_path = Path(handle.name)
            with source.open("rb") as source_handle:
                shutil.copyfileobj(source_handle, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary_path, source.stat().st_mode & 0o777)
        os.replace(temporary_path, destination)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _atomic_write_text(destination: Path, content: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=".aek-",
            dir=destination.parent,
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, destination)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _remove_empty_parent_directories(target_root: Path, relative_paths: Iterable[str]) -> None:
    directories: set[Path] = set()
    for relative_value in relative_paths:
        parent = _destination_path(target_root, relative_value).parent
        while parent != target_root and target_root in parent.parents:
            directories.add(parent)
            parent = parent.parent
    for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass


def _describe_plan(target_root: Path, plan: InstallPlan, previous_manifest: InstallManifest | None) -> list[str]:
    previous_files = previous_manifest.files if previous_manifest else {}
    messages: list[str] = []
    for relative_path, checksum in plan.checksums.items():
        destination = _destination_path(target_root, relative_path)
        if relative_path not in previous_files or not destination.exists():
            action = "install"
        elif previous_files[relative_path] == checksum:
            action = "keep"
        else:
            action = "update"
        messages.append(f"{action}: {destination}")
    for relative_path in plan.stale_files:
        messages.append(f"remove stale: {_destination_path(target_root, relative_path)}")
    messages.append(f"write manifest: {target_root / MANIFEST_NAME}")
    return messages


def _snapshot_installation(
    target_root: Path,
    previous_manifest: InstallManifest | None,
    backup_root: Path,
    target_existed: bool,
) -> RollbackSnapshot:
    existing_files: set[str] = set()
    if previous_manifest is not None:
        for relative_path in previous_manifest.files:
            source = _destination_path(target_root, relative_path)
            if not source.exists():
                continue
            backup = backup_root / "files" / Path(*safe_relative_path(relative_path).parts)
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, backup)
            existing_files.add(relative_path)
        shutil.copy2(target_root / MANIFEST_NAME, backup_root / "manifest.json")
    return RollbackSnapshot(
        backup_root=backup_root,
        existing_files=frozenset(existing_files),
        manifest_existed=previous_manifest is not None,
        target_existed=target_existed,
    )


def _rollback_installation(target_root: Path, plan: InstallPlan, snapshot: RollbackSnapshot) -> None:
    newly_created_paths = set(plan.source_files) - snapshot.existing_files
    for relative_path in newly_created_paths:
        destination = _destination_path(target_root, relative_path)
        if destination.exists():
            if not destination.is_file():
                raise InstallError(f"cannot roll back non-file destination: {destination}")
            destination.unlink()
    for relative_path in snapshot.existing_files:
        backup = snapshot.backup_root / "files" / Path(*safe_relative_path(relative_path).parts)
        destination = _destination_path(target_root, relative_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup, destination)
    manifest_path = target_root / MANIFEST_NAME
    if snapshot.manifest_existed:
        if manifest_path.is_symlink():
            raise InstallError(f"cannot roll back symbolic-link manifest: {manifest_path}")
        shutil.copy2(snapshot.backup_root / "manifest.json", manifest_path)
    elif manifest_path.exists():
        if not manifest_path.is_file() or manifest_path.is_symlink():
            raise InstallError(f"cannot roll back unsafe manifest path: {manifest_path}")
        manifest_path.unlink()
    if not snapshot.target_existed:
        _remove_empty_parent_directories(target_root, newly_created_paths)
        try:
            target_root.rmdir()
        except OSError:
            pass


def install(
    source_root: Path,
    target_root: Path,
    *,
    hooks_enabled: bool | None = None,
    dry_run: bool = False,
) -> list[str]:
    resolved_source, resolved_target = _validate_roots(source_root, target_root)
    previous_manifest = load_manifest(resolved_target)
    effective_hooks_enabled = (
        hooks_enabled
        if hooks_enabled is not None
        else previous_manifest.hooks_enabled
        if previous_manifest is not None
        else False
    )
    plan = _build_plan(resolved_source, resolved_target, effective_hooks_enabled, previous_manifest)
    messages = _describe_plan(resolved_target, plan, previous_manifest)
    if dry_run:
        return messages
    target_existed = resolved_target.exists()
    with tempfile.TemporaryDirectory(prefix="aek-rollback-") as backup_value:
        backup_root = Path(backup_value)
        try:
            snapshot = _snapshot_installation(
                resolved_target,
                previous_manifest,
                backup_root,
                target_existed,
            )
        except OSError as error:
            raise InstallError(f"could not prepare rollback snapshot: {error}") from error
        try:
            resolved_target.mkdir(parents=True, exist_ok=True)
            for relative_path, source_path in plan.source_files.items():
                _atomic_copy(source_path, _destination_path(resolved_target, relative_path))
            for relative_path in plan.stale_files:
                destination = _destination_path(resolved_target, relative_path)
                if destination.exists():
                    destination.unlink()
            manifest = InstallManifest(
                version=KIT_VERSION,
                hooks_enabled=effective_hooks_enabled,
                files=plan.checksums,
            )
            _atomic_write_text(resolved_target / MANIFEST_NAME, manifest.to_json())
        except (InstallError, OSError) as error:
            try:
                _rollback_installation(resolved_target, plan, snapshot)
            except (InstallError, OSError) as rollback_error:
                raise InstallError(
                    f"installation failed ({error}); rollback also failed ({rollback_error})"
                ) from rollback_error
            raise InstallError(f"installation failed and was rolled back: {error}") from error
    return messages


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Safely install Agentic Engineering Kit into a dedicated plugin root.")
    parser.add_argument("--target-root", type=Path, default=default_target_root(), help="destination plugin directory")
    parser.add_argument("--dry-run", action="store_true", help="show changes without writing files")
    hooks_group = parser.add_mutually_exclusive_group()
    hooks_group.add_argument("--with-hooks", dest="hooks_enabled", action="store_true", help="install optional hooks")
    hooks_group.add_argument(
        "--without-hooks",
        dest="hooks_enabled",
        action="store_false",
        help="remove previously installed hooks when they are unmodified",
    )
    parser.set_defaults(hooks_enabled=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    source_root = Path(__file__).resolve().parent.parent
    try:
        messages = install(
            source_root,
            arguments.target_root,
            hooks_enabled=arguments.hooks_enabled,
            dry_run=arguments.dry_run,
        )
    except InstallError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    prefix = "dry-run" if arguments.dry_run else "done"
    for message in messages:
        print(f"{prefix}: {message}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
