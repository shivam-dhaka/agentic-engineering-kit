#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path


DEFAULT_MAX_BYTES = 500_000
PROHIBITED_SUFFIXES = {".key", ".p12", ".pfx", ".pem"}
PROHIBITED_NAMES = {".env", ".envrc", "id_dsa", "id_ed25519", "id_rsa"}
IGNORED_DIRECTORIES = {".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", "__pycache__", "node_modules"}
SECRET_PATTERNS = {
    "private-key": re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "github-token": re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "cloud-access-key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "chat-token": re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    "google-api-key": re.compile(rb"\bAIza[0-9A-Za-z_-]{30,}\b"),
    "service-api-key": re.compile(rb"\bsk-(?:ant-|proj-|svcacct-)?[A-Za-z0-9_-]{20,}\b"),
    "assigned-secret": re.compile(
        rb"(?i)\b(?:api[_-]?key|access[_-]?token|client[_-]?secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9_./+=-]{8,}"
    ),
    "jwt": re.compile(rb"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
}
PRIVATE_PATH_PATTERN = re.compile(
    rb"(?:/" + rb"Users/[^/\s]+/|/" + rb"home/[^/\s]+/|/" + rb"root/|[A-Za-z]:\\" + rb"Users\\[^\\\s]+\\)"
)


@dataclass(frozen=True)
class Finding:
    path: str
    rule: str
    detail: str


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit a source tree before publication")
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--deny-pattern-file", type=Path)
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def load_deny_patterns(path: Path | None) -> list[re.Pattern[bytes]]:
    if path is None:
        return []
    patterns: list[re.Pattern[bytes]] = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        expression = raw_line.strip()
        if not expression or expression.startswith("#"):
            continue
        try:
            patterns.append(re.compile(expression.encode("utf-8"), re.IGNORECASE))
        except re.error as error:
            raise ValueError(f"invalid regex on line {line_number}: {error}") from error
    return patterns


def iter_source_paths(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*")
        if not IGNORED_DIRECTORIES.intersection(path.relative_to(root).parts)
        and (path.is_symlink() or not path.is_dir())
    )


def audit_path(
    root: Path,
    path: Path,
    max_bytes: int,
    deny_patterns: list[re.Pattern[bytes]],
) -> list[Finding]:
    relative = path.relative_to(root).as_posix()
    if path.is_symlink():
        return [Finding(relative, "symlink", "publication tree must contain regular files only")]
    if path.name in PROHIBITED_NAMES or path.name.startswith(".env.") or path.suffix.lower() in PROHIBITED_SUFFIXES:
        return [Finding(relative, "sensitive-file", "credential-shaped file is not publishable")]
    size = path.stat().st_size
    if size > max_bytes:
        return [Finding(relative, "oversized-file", f"{size} bytes exceeds {max_bytes}")]
    content = path.read_bytes()
    findings: list[Finding] = []
    if b"\x00" in content:
        findings.append(Finding(relative, "binary-file", "NUL byte detected"))
        return findings
    if PRIVATE_PATH_PATTERN.search(content):
        findings.append(Finding(relative, "private-path", "user-specific home path detected"))
    for name, pattern in SECRET_PATTERNS.items():
        if pattern.search(content):
            findings.append(Finding(relative, name, "credential-shaped content detected"))
    for index, pattern in enumerate(deny_patterns, start=1):
        if pattern.search(content):
            findings.append(Finding(relative, f"private-pattern-{index}", "private deny pattern matched"))
    return findings


def audit_tree(
    root: Path,
    max_bytes: int,
    deny_patterns: list[re.Pattern[bytes]],
) -> list[Finding]:
    if max_bytes < 1:
        raise ValueError("--max-bytes must be positive")
    resolved_root = root.resolve(strict=True)
    if not resolved_root.is_dir():
        raise ValueError("root must be a directory")
    findings: list[Finding] = []
    for path in iter_source_paths(resolved_root):
        findings.extend(audit_path(resolved_root, path, max_bytes, deny_patterns))
    return findings


def render(findings: list[Finding], as_json: bool) -> None:
    if as_json:
        print(json.dumps([asdict(finding) for finding in findings], indent=2, sort_keys=True))
        return
    if not findings:
        print("release audit passed")
        return
    for finding in findings:
        print(f"{finding.path}: {finding.rule}: {finding.detail}")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        patterns = load_deny_patterns(args.deny_pattern_file)
        findings = audit_tree(Path(args.root), args.max_bytes, patterns)
    except (OSError, ValueError) as error:
        print(f"release audit configuration error: {error}", file=sys.stderr)
        return 2
    render(findings, args.json)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
