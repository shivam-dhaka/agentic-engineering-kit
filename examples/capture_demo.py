#!/usr/bin/env python3
"""Regenerate examples/captured-run.md from a real run of scripts/workflow_state.py.

Run from the repository root:

    python3 examples/capture_demo.py

This script drives the actual state-machine CLI against a throwaway git
repository in a temporary directory, captures the verbatim stdout, stderr,
and exit code of every command, and renders them into
examples/captured-run.md. It touches nothing under the repository itself
except that one output file. Every exit code is pinned against an expected
value, so a mismatch fails this script — regeneration doubles as an
end-to-end smoke test of the runtime.
"""

from __future__ import annotations

import getpass
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_STATE = REPO_ROOT / "scripts" / "workflow_state.py"
OUTPUT_PATH = REPO_ROOT / "examples" / "captured-run.md"
DEMO_REPO_NAME = "widget-catalog-service"
SCRUB_PLACEHOLDER = "/workspace/demo"

REASON_CURSOR_CONTRACT = (
    "cursor contract for GET /v1/widgets is ambiguous; needs an "
    "opaque-vs-raw decision"
)
REASON_INDEX_ASSUMPTION = (
    "review found the plan's index assumption wrong; needs re-planning"
)
REASON_SHIP_IT = "ship it"
REASON_REPLAN_INDEX = "re-plan around the corrected index reality"


@dataclass
class Command:
    args: list[str]
    expected_exit_code: int
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None

    def display(self) -> str:
        tokens = ["python3", "scripts/workflow_state.py", "--repo", DEMO_REPO_NAME]
        tokens.extend(_display_token(token) for token in self.args)
        return " ".join(tokens)


@dataclass
class Section:
    letter: str
    title: str
    explanation: str
    commands: list[Command] = field(default_factory=list)


def _display_token(token: str) -> str:
    if token.strip() != token or " " in token or ";" in token:
        return f'"{token}"'
    return token


def build_sections() -> list[Section]:
    return [
        Section(
            "a",
            "`init`, then `status`",
            "Creates the version 2 workflow record and reads it back. A fresh "
            "repository starts in `initialized` with a single unforced "
            "history record.",
            [
                Command(["init"], 0),
                Command(["status"], 0),
            ],
        ),
        Section(
            "b",
            "Illegal-edge refusal from `initialized`",
            "`ready_to_ship` is not a declared target of `initialized`, so the "
            "runtime refuses the transition and exits 5 without touching the "
            "state file. The follow-up `status` call proves that: still "
            "`initialized`, still one history record.",
            [
                Command(["transition", "ready_to_ship"], 5),
                Command(["status"], 0),
            ],
        ),
        Section(
            "c",
            "Querying transitions, then the legal walk to `implementing`",
            "`transitions initialized` lists the declared targets before "
            "walking them for real: researching, planning, plan_review, "
            "worktree_ready, implementing.",
            [
                Command(["transitions", "initialized"], 0),
                Command(["transition", "researching"], 0),
                Command(["transition", "planning"], 0),
                Command(["transition", "plan_review"], 0),
                Command(["transition", "worktree_ready"], 0),
                Command(["transition", "implementing"], 0),
            ],
        ),
        Section(
            "d",
            "Second refusal, mid-flight",
            "`accepting` is not a declared target of `implementing` either. "
            "Same refusal shape as step b, from a deeper point in the graph.",
            [
                Command(["transition", "accepting"], 5),
            ],
        ),
        Section(
            "e",
            "Reason enforcement entering `blocked`",
            "`blocked` is a reason-required status. Omitting `--reason` is "
            "rejected before any write happens (exit 2, a `StateError`, not "
            "an `IllegalTransition`); supplying one succeeds.",
            [
                Command(["transition", "blocked"], 2),
                Command(
                    ["transition", "blocked", "--reason", REASON_CURSOR_CONTRACT], 0
                ),
            ],
        ),
        Section(
            "f",
            "Recovery options from `blocked`, then the unforced return",
            "`transitions blocked` reads this repository's actual history to "
            "add the one predecessor-recovery target on top of `cancelled`: "
            "whatever phase was active immediately before `blocked`, here "
            "`implementing`. Returning to it needs no `--force` and no "
            "`--reason`.",
            [
                Command(["transitions", "blocked"], 0),
                Command(["transition", "implementing"], 0),
            ],
        ),
        Section(
            "g",
            "implementation_review, a second block, and `--force` discipline",
            "A second, unrelated block from `implementation_review`, then two "
            "`--force` calls back to back: the first tries to force into "
            "`committed`, a delivery phase, and is refused (exit 5, "
            "`--force` never reaches shipping phases); the second forces "
            "into `planning`, a declared non-delivery recovery target, and "
            "succeeds with `forced: true` recorded in history.",
            [
                Command(["transition", "implementation_review"], 0),
                Command(
                    ["transition", "blocked", "--reason", REASON_INDEX_ASSUMPTION], 0
                ),
                Command(
                    [
                        "transition",
                        "committed",
                        "--force",
                        "--reason",
                        REASON_SHIP_IT,
                    ],
                    5,
                ),
                Command(
                    [
                        "transition",
                        "planning",
                        "--force",
                        "--reason",
                        REASON_REPLAN_INDEX,
                    ],
                    0,
                ),
            ],
        ),
        Section(
            "h",
            "Re-walk to completion",
            "From the forced `planning` recovery, the legal path runs all the "
            "way to `complete`: plan_review, worktree_ready, implementing, "
            "implementation_review, accepting, ready_to_ship, committed, "
            "complete.",
            [
                Command(["transition", "plan_review"], 0),
                Command(["transition", "worktree_ready"], 0),
                Command(["transition", "implementing"], 0),
                Command(["transition", "implementation_review"], 0),
                Command(["transition", "accepting"], 0),
                Command(["transition", "ready_to_ship"], 0),
                Command(["transition", "committed"], 0),
                Command(["transition", "complete"], 0),
            ],
        ),
        Section(
            "i",
            "Terminal proof",
            "`complete` declares no outgoing targets at all. The refusal "
            "message reports `allowed: none`.",
            [
                Command(["transition", "implementing"], 5),
            ],
        ),
        Section(
            "j",
            "Final status and the persisted records",
            "The final `status` call, followed by the byte-for-byte contents "
            "of the two files `workflow_state.py` actually wrote to disk: "
            "the compact, sorted-key state record, and the full best-effort "
            "activity journal — one JSON line per accepted transition.",
            [
                Command(["status"], 0),
            ],
        ),
    ]


def run_command(cwd: Path, command: Command) -> None:
    argv = [sys.executable, str(WORKFLOW_STATE), "--repo", DEMO_REPO_NAME, *command.args]
    completed = subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    command.stdout = completed.stdout
    command.stderr = completed.stderr
    command.exit_code = completed.returncode


def render_command(command: Command) -> str:
    lines = [f"$ {command.display()}"]
    if command.stdout:
        lines.extend(command.stdout.rstrip("\n").split("\n"))
    if command.stderr:
        lines.extend(command.stderr.rstrip("\n").split("\n"))
    if command.exit_code:
        lines.append(f"exit code: {command.exit_code}")
    body = "\n".join(lines)
    return f"```console\n{body}\n```"


def render_section(index: int, section: Section) -> str:
    heading = f"## {index}. Step ({section.letter}) — {section.title}"
    parts = [heading, "", section.explanation, ""]
    for command in section.commands:
        parts.append(render_command(command))
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"


def render_document(sections: list[Section], state_json: str, activity_jsonl: str) -> str:
    intro = """# A captured run

This file is not written by hand. It is produced by running

```bash
python3 examples/capture_demo.py
```

from the repository root, which drives the real `scripts/workflow_state.py`
against a throwaway git repository in a temporary directory and records the
verbatim command, stdout, stderr, and exit code of every step below. The
only editing applied afterward is path scrubbing: the temporary directory's
absolute path is replaced with `/workspace/demo` everywhere it appears, and
the generator asserts that neither that path, the machine's real home
directory, nor the current username survive into this file. Every UTC
timestamp below is real — it is when the capture run executed each
transition, not a fictional date.

The scenario is the same fictional one used in [README.md](README.md):
cursor pagination for `GET /v1/widgets` in an imaginary
`widget-catalog-service`. Unlike that narrative, nothing here is condensed
or paraphrased — the output is the star.
"""
    body = "\n".join(
        render_section(index, section) for index, section in enumerate(sections, start=1)
    )
    state_section = f"""## State file: `.agentic/workflow-state.json`

Byte-for-byte contents after the sequence above completes:

```json
{state_json}
```
"""
    activity_section = f"""## Activity journal: `.agentic/workflow-activity.jsonl`

The full best-effort activity log — one JSON line per accepted transition,
appended in order. It is not approval evidence; it exists for
troubleshooting, and a logging failure never invalidates persisted state.

```jsonl
{activity_jsonl}
```
"""
    return "\n".join([intro, body, state_section, activity_section])


def scrub(document: str, temp_dir: Path) -> str:
    scrubbed = document
    for candidate in {str(temp_dir), str(temp_dir.resolve())}:
        if candidate:
            scrubbed = scrubbed.replace(candidate, SCRUB_PLACEHOLDER)
    return scrubbed


def assert_no_leaks(document: str, temp_dir: Path) -> None:
    home = str(Path.home())
    username = getpass.getuser()
    leak_candidates = {
        "temporary directory path": str(temp_dir),
        "resolved temporary directory path": str(temp_dir.resolve()),
        "home directory": home,
        "username": username,
    }
    leaks = [
        label
        for label, needle in leak_candidates.items()
        if needle and needle in document
    ]
    if leaks:
        raise SystemExit(
            "capture_demo.py: refusing to write captured-run.md — leaked "
            f"machine identifiers survived scrubbing: {', '.join(leaks)}"
        )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="agentic-capture-") as raw_temp_dir:
        temp_dir = Path(raw_temp_dir)
        repo_dir = temp_dir / DEMO_REPO_NAME
        repo_dir.mkdir()
        subprocess.run(
            ["git", "init", "--quiet"], cwd=repo_dir, check=True, capture_output=True
        )

        sections = build_sections()
        mismatches: list[str] = []
        for section in sections:
            for command in section.commands:
                run_command(temp_dir, command)
                if command.exit_code != command.expected_exit_code:
                    mismatches.append(
                        f"step ({section.letter}) `{' '.join(command.args)}`: "
                        f"expected exit {command.expected_exit_code}, got "
                        f"{command.exit_code}"
                    )

        if mismatches:
            for mismatch in mismatches:
                print(f"capture_demo.py: {mismatch}", file=sys.stderr)
            print(
                "capture_demo.py: aborting — the runtime did not behave as "
                "pinned, refusing to write a stale captured-run.md",
                file=sys.stderr,
            )
            return 1

        state_json = (repo_dir / ".agentic" / "workflow-state.json").read_text(
            encoding="utf-8"
        ).rstrip("\n")
        activity_jsonl = (repo_dir / ".agentic" / "workflow-activity.jsonl").read_text(
            encoding="utf-8"
        ).rstrip("\n")

        document = render_document(sections, state_json, activity_jsonl)
        document = scrub(document, temp_dir)
        assert_no_leaks(document, temp_dir)

    OUTPUT_PATH.write_text(document, encoding="utf-8")
    print(f"capture_demo.py: wrote {OUTPUT_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
