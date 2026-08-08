#!/usr/bin/env python3
"""Claude PreToolUse gate that requires SHA-bound review and acceptance evidence."""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Iterable

from evidence_marker import EvidenceError, read_marker


SEPARATORS = {";", "|", "||", "&&", "(", ")", "{", "}", "&", "then", "do", "else", "elif"}
WRAPPERS = {"command", "builtin", "env", "exec", "nice", "nohup", "sudo", "time"}
SHELLS = {"sh", "bash", "zsh", "dash", "fish"}
DYNAMIC_EXECUTABLE = "__agentic_dynamic_executable__"
MAX_PARSE_DEPTH = 8


def _tokens(command: str) -> list[str]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars="|&;(){}")
        lexer.whitespace_split = True
        lexer.commenters = ""
        return list(lexer)
    except ValueError:
        return []


def _segments(tokens: Iterable[str]) -> list[list[str]]:
    result: list[list[str]] = [[]]
    for token in tokens:
        if token in SEPARATORS:
            result.append([])
        else:
            result[-1].append(token)
    return result


def _is_assignment(token: str) -> bool:
    return "=" in token and not token.startswith("=") and token.split("=", 1)[0].replace("_", "a").isalnum()


def _name(token: str) -> str:
    return Path(token).name


def _consume_options(tokens: list[str], index: int, options_with_values: set[str]) -> int:
    while index < len(tokens) and tokens[index].startswith("-"):
        option = tokens[index]
        index += 1
        if option in options_with_values and index < len(tokens):
            index += 1
    return index


def _unwrap(segment: list[str]) -> tuple[str | None, list[str]]:
    index = 0
    while index < len(segment) and _is_assignment(segment[index]):
        index += 1
    while index < len(segment) and _name(segment[index]) in WRAPPERS:
        wrapper = _name(segment[index])
        index += 1
        if wrapper == "env":
            while index < len(segment):
                option = segment[index]
                if _is_assignment(option):
                    index += 1
                elif option in {"-i", "--ignore-environment", "--"} or option.startswith("--chdir=") or option.startswith("--unset="):
                    index += 1
                elif option in {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"}:
                    index += 2
                else:
                    break
        elif wrapper in {"nice", "sudo"}:
            options_with_values = {"-u", "--user", "-g", "--group", "-h", "--host", "-r", "--role", "-t", "--type", "-p", "--priority", "-D", "--chdir", "-C", "--close-from", "-R", "--chroot", "-T", "--command-timeout", "-U", "--other-user"}
            index = _consume_options(segment, index, options_with_values)
        elif wrapper == "command":
            index = _consume_options(segment, index, set())
        elif wrapper == "exec":
            index = _consume_options(segment, index, set())
        elif wrapper == "time" and index < len(segment) and segment[index] == "-p":
            index += 1
    return (segment[index] if index < len(segment) else None, segment[index + 1 :])


def _env_split_strings(segment: list[str]) -> list[str]:
    index = 0
    while index < len(segment) and _is_assignment(segment[index]):
        index += 1
    values: list[str] = []
    while index < len(segment) and _name(segment[index]) in WRAPPERS:
        wrapper = _name(segment[index])
        index += 1
        if wrapper in {"nice", "sudo"}:
            index = _consume_options(segment, index, {"-u", "--user", "-g", "--group", "-h", "--host", "-r", "--role", "-t", "--type", "-p", "--priority", "-D", "--chdir", "-C", "--close-from", "-R", "--chroot", "-T", "--command-timeout", "-U", "--other-user"})
            continue
        if wrapper in {"command", "exec", "builtin", "time", "nohup"}:
            index = _consume_options(segment, index, set())
            continue
        if wrapper != "env":
            continue
        while index < len(segment):
            option = segment[index]
            if option in {"-S", "--split-string"}:
                if index + 1 < len(segment):
                    values.append(segment[index + 1])
                index += 2
            elif option.startswith("--split-string="):
                values.append(option.removeprefix("--split-string="))
                index += 1
            elif _is_assignment(option) or option in {"-i", "--ignore-environment", "--"} or option.startswith("--chdir=") or option.startswith("--unset="):
                index += 1
            elif option in {"-u", "--unset", "-C", "--chdir"}:
                index += 2
            else:
                break
    return values


def _shell_command(arguments: list[str]) -> str | None:
    index = 0
    long_options_with_values = {"--rcfile", "--init-file"}
    while index < len(arguments):
        option = arguments[index]
        if option in long_options_with_values:
            index += 2
        elif option.startswith("--rcfile=") or option.startswith("--init-file="):
            index += 1
        elif option.startswith("--"):
            index += 1
        elif option in {"-O", "-o"}:
            index += 2
        elif option.startswith("-") and len(option) > 1:
            if "c" in option[1:] and option[1:].isalpha() and index + 1 < len(arguments):
                return arguments[index + 1]
            index += 1
        else:
            return None
    return None


def _command_substitutions(command: str) -> list[str]:
    values: list[str] = []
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
        if character in {"'", '"'}:
            quote = character
            index += 1
            continue
        if character == "`":
            end = command.find("`", index + 1)
            if end != -1:
                values.append(command[index + 1 : end])
                index = end + 1
                continue
        if character == "$" and index + 1 < len(command) and command[index + 1] == "(":
            depth = 1
            end = index + 2
            while end < len(command) and depth:
                if command[end] == "(":
                    depth += 1
                elif command[end] == ")":
                    depth -= 1
                end += 1
            if depth == 0:
                values.append(command[index + 2 : end - 1])
                index = end
                continue
        index += 1
    return values


def _xargs_command(arguments: list[str]) -> list[str]:
    index = _consume_options(arguments, 0, {"-n", "--max-args", "-s", "--max-chars", "-P", "--max-procs", "-L", "--max-lines", "-E", "-e"})
    return arguments[index:]


def _segment_creates_pr(segment: list[str], depth: int) -> bool:
    if any(contains_pr_create(value, depth + 1) for value in _env_split_strings(segment)):
        return True
    executable, arguments = _unwrap(segment)
    if executable is None:
        return False
    if _name(executable) in SHELLS:
        shell_command = _shell_command(arguments)
        return shell_command is not None and contains_pr_create(shell_command, depth + 1)
    if _name(executable) == "eval":
        return bool(arguments) and contains_pr_create(" ".join(arguments), depth + 1)
    if _name(executable) == "xargs":
        return _segment_creates_pr(_xargs_command(arguments), depth + 1)
    if _name(executable) == "find":
        for index, argument in enumerate(arguments):
            if argument in {"-exec", "-execdir"}:
                return _segment_creates_pr(arguments[index + 1 :], depth + 1)
    if _name(executable) != "gh":
        return False
    words = [argument for argument in arguments if argument != "--"]
    try:
        pr_index = words.index("pr")
    except ValueError:
        return False
    return "create" in words[pr_index + 1 :]


def _replace_dynamic_executables(command: str) -> str:
    result: list[str] = []
    index = 0
    quote: str | None = None
    while index < len(command):
        character = command[index]
        if character == "\\":
            result.append(command[index : index + 2])
            index += 2
            continue
        if quote == "'":
            result.append(character)
            if character == "'":
                quote = None
            index += 1
            continue
        if character in {"'", '"'}:
            quote = character
            result.append(character)
            index += 1
            continue
        if character == "`":
            end = command.find("`", index + 1)
            if end != -1:
                result.append(DYNAMIC_EXECUTABLE)
                index = end + 1
                continue
        if character == "$" and index + 1 < len(command):
            if command[index + 1] == "(":
                depth = 1
                end = index + 2
                while end < len(command) and depth:
                    if command[end] == "(":
                        depth += 1
                    elif command[end] == ")":
                        depth -= 1
                    end += 1
                if depth == 0:
                    result.append(DYNAMIC_EXECUTABLE)
                    index = end
                    continue
            elif command[index + 1] == "{":
                end = command.find("}", index + 2)
                if end != -1:
                    result.append(DYNAMIC_EXECUTABLE)
                    index = end + 1
                    continue
            elif command[index + 1].isalpha() or command[index + 1] == "_":
                end = index + 2
                while end < len(command) and (command[end].isalnum() or command[end] == "_"):
                    end += 1
                result.append(DYNAMIC_EXECUTABLE)
                index = end
                continue
        result.append(character)
        index += 1
    return "".join(result)


def _dynamic_segment_creates_pr(segment: list[str]) -> bool:
    executable, arguments = _unwrap(segment)
    if executable is None or DYNAMIC_EXECUTABLE not in executable:
        return False
    try:
        pr_index = arguments.index("pr")
    except ValueError:
        return False
    return "create" in arguments[pr_index + 1 :]


def contains_pr_create(command: object, depth: int = 0) -> bool:
    if not isinstance(command, str) or not command.strip():
        return False
    if depth >= MAX_PARSE_DEPTH:
        return False
    segments = _segments(_tokens(command))
    dynamic_segments = _segments(_tokens(_replace_dynamic_executables(command)))
    return any(_segment_creates_pr(segment, depth) for segment in segments) or any(
        _dynamic_segment_creates_pr(segment) for segment in dynamic_segments
    ) or any(
        contains_pr_create(substitution, depth + 1) for substitution in _command_substitutions(command)
    )


def _command_from_hook(payload: object) -> str | None:
    if not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    return command if isinstance(command, str) else None


def _repository_from_hook(payload: dict[str, object]) -> Path:
    candidate = payload.get("cwd")
    if not isinstance(candidate, str) or not candidate:
        raise OSError("hook payload has no valid cwd")
    return Path(candidate)


def current_head(repository: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def repository_root(repository: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(repository), "rev-parse", "--show-toplevel"],
        check=True,
        capture_output=True,
        text=True,
    )
    return Path(result.stdout.strip())


def gate(payload: object) -> tuple[bool, str]:
    command = _command_from_hook(payload)
    if not contains_pr_create(command):
        return True, "unrelated command"
    if not isinstance(payload, dict):
        return False, "malformed hook input"
    try:
        repository = repository_root(_repository_from_hook(payload))
        head = current_head(repository)
        read_marker(repository, "review", head)
        read_marker(repository, "acceptance", head)
    except (EvidenceError, OSError, subprocess.CalledProcessError) as error:
        return False, f"PR creation requires current review and acceptance evidence: {error}"
    return True, "review and acceptance evidence verified"


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print(f"pre-pr-gate: malformed hook JSON: {error}", file=sys.stderr)
        return 2
    if not isinstance(payload, dict):
        print("pre-pr-gate: hook JSON must be an object", file=sys.stderr)
        return 2
    allowed, message = gate(payload)
    if allowed:
        return 0
    print(f"pre-pr-gate: {message}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
