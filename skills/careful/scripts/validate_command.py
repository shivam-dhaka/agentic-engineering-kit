#!/usr/bin/env python3

import argparse
import json
import re
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ALLOW = 0
BLOCK = 2
INVALID = 64
SHELLS = {"bash", "dash", "fish", "ksh", "sh", "zsh"}
SIMPLE_WRAPPERS = {"builtin", "command", "nohup"}
FILESYSTEM_DESTRUCTIVE = {
    "mkfs",
    "rmdir",
    "rm",
    "shred",
    "truncate",
    "unlink",
    "wipefs",
}
SHELL_OPERATORS = {";", "&", "&&", "|", "||", "(", ")"}
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", re.DOTALL)


@dataclass(frozen=True)
class Finding:
    command: str
    reason: str


class ParseFailure(ValueError):
    pass


def _basename(value: str) -> str:
    return Path(value).name.lower()


def _tokenize(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>")
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError as error:
        raise ParseFailure(str(error)) from error


def _segments(tokens: list[str]) -> list[list[str]]:
    result: list[list[str]] = []
    current: list[str] = []
    for token in tokens:
        if token in SHELL_OPERATORS or (token and set(token) <= set(";&|()")):
            if current:
                result.append(current)
                current = []
            continue
        current.append(token)
    if current:
        result.append(current)
    return result


def _command_substitutions(command: str) -> list[str]:
    substitutions: list[str] = []
    index = 0
    quote: str | None = None
    while index < len(command):
        character = command[index]
        if character == "\\":
            index += 2
            continue
        if quote == "'":
            if character == "'":
                quote = None
            index += 1
            continue
        if character == "'" and quote is None:
            quote = "'"
            index += 1
            continue
        if character == '"':
            quote = None if quote == '"' else '"'
            index += 1
            continue
        if character == "`":
            end = index + 1
            while end < len(command) and command[end] != "`":
                end += 2 if command[end] == "\\" else 1
            if end >= len(command):
                raise ParseFailure("unclosed command substitution")
            substitutions.append(command[index + 1 : end])
            index = end + 1
            continue
        if character == "$" and index + 1 < len(command) and command[index + 1] == "(":
            depth = 1
            end = index + 2
            nested_quote: str | None = None
            while end < len(command) and depth:
                nested = command[end]
                if nested == "\\":
                    end += 2
                    continue
                if nested_quote:
                    if nested == nested_quote:
                        nested_quote = None
                    end += 1
                    continue
                if nested in {"'", '"'}:
                    nested_quote = nested
                elif nested == "(":
                    depth += 1
                elif nested == ")":
                    depth -= 1
                end += 1
            if depth:
                raise ParseFailure("unclosed command substitution")
            substitutions.append(command[index + 2 : end - 1])
            index = end
            continue
        index += 1
    return substitutions


def _skip_options(tokens: list[str], options_with_values: set[str]) -> list[str]:
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if ASSIGNMENT.match(token):
            index += 1
            continue
        if token == "--":
            return tokens[index + 1 :]
        option = token.split("=", 1)[0]
        if not token.startswith("-"):
            return tokens[index:]
        index += 2 if option in options_with_values and "=" not in token else 1
    return []


def _unwrap_prefix(tokens: list[str]) -> list[str]:
    remaining = list(tokens)
    while remaining:
        while remaining and ASSIGNMENT.match(remaining[0]):
            remaining.pop(0)
        if not remaining:
            return []
        executable = _basename(remaining[0])
        if executable == "sudo":
            remaining = _skip_options(
                remaining[1:],
                {"-C", "-D", "-g", "-h", "-p", "-R", "-r", "-T", "-t", "-u", "--chdir", "--group", "--host", "--prompt", "--role", "--type", "--user"},
            )
            continue
        if executable == "env":
            remaining = _skip_options(remaining[1:], {"-C", "-S", "-u", "--chdir", "--split-string", "--unset"})
            continue
        if executable in SIMPLE_WRAPPERS:
            remaining = _skip_options(remaining[1:], set())
            continue
        return remaining
    return []


def _shell_payload(tokens: list[str]) -> str | None:
    arguments = tokens[1:]
    index = 0
    while index < len(arguments):
        token = arguments[index]
        option = token.split("=", 1)[0]
        if option in {"--init-file", "--rcfile", "-O", "-o"}:
            index += 1 if "=" in token else 2
            continue
        if token.startswith("--"):
            index += 1
            continue
        if token.startswith("-") and "c" in token[1:]:
            if index + 1 >= len(arguments):
                raise ParseFailure("shell -c requires a command")
            return arguments[index + 1]
        if token.startswith("-"):
            index += 1
            continue
        return None
    return None


def _git_finding(arguments: list[str]) -> str | None:
    args = _skip_options(arguments, {"-C", "-c", "--exec-path", "--git-dir", "--namespace", "--super-prefix", "--work-tree"})
    if not args:
        return None
    subcommand = args[0].lower()
    rest = args[1:]
    if subcommand in {"clean", "filter-branch", "restore", "rm"}:
        if subcommand == "clean" and any(value == "--dry-run" or value.startswith("-") and not value.startswith("--") and "n" in value[1:] for value in rest):
            return None
        return f"git {subcommand} can discard repository data"
    if subcommand == "reset":
        return "git reset can discard commits, index state, or working-tree changes"
    if subcommand == "checkout":
        return "git checkout can overwrite working-tree changes"
    if subcommand == "branch" and any(value == "--delete" or value.startswith("-") and not value.startswith("--") and ("d" in value[1:] or "D" in value[1:]) for value in rest):
        return "git branch deletion is blocked"
    if subcommand == "tag" and any(value in {"-d", "--delete"} for value in rest):
        return "git tag deletion is blocked"
    if subcommand == "stash" and rest and rest[0] in {"clear", "drop"}:
        return "git stash deletion is blocked"
    if subcommand == "push":
        if any(value in {"-f", "--force", "--force-with-lease", "--delete", "-d", "--mirror", "--prune"} or value.startswith("--force-with-lease=") for value in rest):
            return "forced or deleting git push is blocked"
        if any(value.startswith(("+", ":")) or ":" in value and value.split(":", 1)[0] == "" for value in rest):
            return "deleting a remote ref is blocked"
    if subcommand == "reflog" and rest and rest[0] in {"delete", "expire"}:
        return "git reflog deletion is blocked"
    if subcommand == "update-ref" and any(value in {"-d", "--delete"} for value in rest):
        return "git reference deletion is blocked"
    if subcommand == "symbolic-ref" and "--delete" in rest:
        return "git symbolic reference deletion is blocked"
    if subcommand == "notes" and rest and rest[0] in {"prune", "remove"}:
        return "git notes deletion is blocked"
    if subcommand == "replace" and any(value in {"-d", "--delete"} for value in rest):
        return "git replacement reference deletion is blocked"
    if subcommand == "worktree" and rest and rest[0] in {"prune", "remove"}:
        return "git worktree removal is blocked"
    return None


def _infrastructure_finding(executable: str, arguments: list[str]) -> str | None:
    lowered = [argument.lower() for argument in arguments]
    if executable in {"terraform", "tofu"}:
        destroy_flags = {"-destroy", "--destroy", "-destroy=true", "--destroy=true"}
        if "destroy" in lowered or ("apply" in lowered and any(value in destroy_flags for value in lowered)):
            return f"{executable} destruction is blocked"
        if "state" in lowered and "rm" in lowered:
            return f"{executable} state removal is blocked"
    if executable == "kubectl":
        if any(value in {"delete", "drain"} for value in lowered):
            return "cluster resource deletion or drain is blocked"
        if "replace" in lowered and "--force" in lowered:
            return "forced cluster resource replacement is blocked"
    if executable == "helm" and any(value in {"delete", "uninstall"} for value in lowered):
        return "release deletion is blocked"
    if executable in {"docker", "podman"}:
        if any(value in {"prune", "rm", "rmi"} for value in lowered) or ("compose" in lowered and "down" in lowered and any(value in {"-v", "--volumes"} for value in lowered)):
            return f"{executable} resource deletion is blocked"
    if executable == "pulumi" and ("destroy" in lowered or ("state" in lowered and "delete" in lowered)):
        return "infrastructure destruction is blocked"
    if executable == "gcloud" and any(value in {"delete", "destroy", "remove"} for value in lowered):
        return "cloud resource deletion is blocked"
    if executable == "aws":
        destructive = {"delete", "destroy", "purge", "rm"}
        if any(value in destructive or value.startswith(("delete-", "terminate-", "deregister-")) for value in lowered):
            return "cloud resource deletion is blocked"
    if executable == "gsutil" and any(value in {"rm", "rb"} for value in lowered):
        return "cloud storage deletion is blocked"
    if executable == "az" and any(value in {"delete", "purge", "remove"} for value in lowered):
        return "cloud resource deletion is blocked"
    return None


def _segment_finding(tokens: list[str]) -> Finding | None:
    unwrapped = _unwrap_prefix(tokens)
    if not unwrapped:
        return None
    executable = _basename(unwrapped[0])
    arguments = unwrapped[1:]
    if any(token in {">", ">|", "<>"} for token in tokens):
        return Finding(" ".join(tokens), "overwriting shell redirection can destroy file contents")
    if executable in FILESYSTEM_DESTRUCTIVE:
        return Finding(" ".join(tokens), f"{executable} can destroy filesystem data")
    if executable == "find":
        if "-delete" in arguments:
            return Finding(" ".join(tokens), "find -delete destroys filesystem data")
        for marker in ("-exec", "-execdir", "-ok", "-okdir"):
            if marker in arguments:
                nested = arguments[arguments.index(marker) + 1 :]
                if nested and nested[-1] == "+":
                    nested = nested[:-1]
                finding = _segment_finding(nested) if nested else None
                if finding:
                    return Finding(" ".join(tokens), f"find {marker} invokes a destructive command")
    if executable == "dd" and any(value.startswith("of=") for value in arguments):
        return Finding(" ".join(tokens), "dd with an output target can overwrite data")
    if executable == "tee" and "-a" not in arguments and "--append" not in arguments:
        return Finding(" ".join(tokens), "tee without append mode can overwrite file contents")
    if executable == "git":
        reason = _git_finding(arguments)
        if reason:
            return Finding(" ".join(tokens), reason)
    reason = _infrastructure_finding(executable, arguments)
    if reason:
        return Finding(" ".join(tokens), reason)
    if executable in SHELLS:
        payload = _shell_payload(unwrapped)
        if payload is not None:
            return find_destructive(payload)
    if executable == "eval" and arguments:
        return find_destructive(" ".join(arguments))
    if executable == "ssh":
        remote = _skip_options(arguments, {"-B", "-b", "-c", "-D", "-E", "-e", "-F", "-I", "-i", "-J", "-L", "-l", "-m", "-O", "-o", "-P", "-p", "-Q", "-R", "-S", "-W", "-w"})
        if len(remote) > 1:
            return find_destructive(" ".join(remote[1:]))
    if executable == "xargs":
        nested = _skip_options(arguments, {"-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s", "--arg-file", "--delimiter", "--eof", "--max-args", "--max-chars", "--max-lines", "--max-procs", "--replace"})
        if nested:
            return _segment_finding(nested)
    if executable == "exec":
        nested = _skip_options(arguments, {"-a"})
        return _segment_finding(nested) if nested else None
    if executable == "nice":
        nested = _skip_options(arguments, {"-n", "--adjustment"})
        return _segment_finding(nested) if nested else None
    if executable == "timeout":
        remaining = _skip_options(arguments, {"-k", "-s", "--kill-after", "--signal"})
        nested = remaining[1:] if len(remaining) > 1 else []
        return _segment_finding(nested) if nested else None
    if executable == "busybox" and arguments:
        return _segment_finding(arguments)
    if executable == "time":
        nested = _skip_options(arguments, {"-f", "-o", "--format", "--output"})
        return _segment_finding(nested) if nested else None
    if executable == "stdbuf":
        nested = _skip_options(arguments, {"-e", "-i", "-o"})
        return _segment_finding(nested) if nested else None
    return None


def find_destructive(command: str) -> Finding | None:
    for substitution in _command_substitutions(command):
        finding = find_destructive(substitution)
        if finding:
            return finding
    for segment in _segments(_tokenize(command)):
        finding = _segment_finding(segment)
        if finding:
            return finding
    return None


def _extract_command(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("command", "cmd"):
            command = value.get(key)
            if isinstance(command, str):
                return command
        tool_input = value.get("tool_input")
        if isinstance(tool_input, dict):
            return _extract_command(tool_input)
    return None


def _read_stdin_command() -> str:
    raw = sys.stdin.read()
    if not raw.strip():
        raise ParseFailure("provide a command after -- or as JSON on standard input")
    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError:
        return raw.strip()
    command = _extract_command(decoded)
    if command is None:
        raise ParseFailure("JSON input must contain string command or cmd")
    return command


def find_destructive_arguments(arguments: list[str]) -> Finding | None:
    if not arguments:
        raise ParseFailure("provide a command after -- or as JSON on standard input")
    if len(arguments) == 1:
        return find_destructive(arguments[0])
    for token in arguments:
        for substitution in _command_substitutions(token):
            finding = find_destructive(substitution)
            if finding:
                return finding
    for segment in _segments(arguments):
        finding = _segment_finding(segment)
        if finding:
            return finding
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Reject destructive commands without executing them")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    namespace = parser.parse_args()
    command_parts = namespace.command[1:] if namespace.command[:1] == ["--"] else namespace.command
    try:
        finding = find_destructive_arguments(command_parts) if command_parts else find_destructive(_read_stdin_command())
    except ParseFailure as error:
        print(f"INVALID: {error}", file=sys.stderr)
        return INVALID
    if finding:
        print(f"BLOCKED: {finding.reason}: {finding.command}", file=sys.stderr)
        return BLOCK
    return ALLOW


if __name__ == "__main__":
    raise SystemExit(main())
