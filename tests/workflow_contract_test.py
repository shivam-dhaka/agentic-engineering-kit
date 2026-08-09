from __future__ import annotations

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
COMMANDS = (
    "bugfix",
    "dual-loop",
    "kickoff",
    "plan",
    "research",
    "ship",
    "work",
    "worktree",
)
AGENTS = (
    "acceptance-checker",
    "implementation-planner",
    "implementation-worker",
    "plan-reviewer",
    "repository-researcher",
    "workflow-auditor",
)
COMMAND_AGENTS = {
    "research": ("repository-researcher",),
    "plan": ("implementation-planner", "plan-reviewer"),
    "work": ("implementation-worker", "acceptance-checker", "workflow-auditor"),
    "dual-loop": AGENTS,
    "bugfix": ("implementation-worker", "acceptance-checker", "workflow-auditor"),
    "ship": ("workflow-auditor",),
}
TRANSITION_COMMANDS = (
    "bugfix",
    "dual-loop",
    "kickoff",
    "plan",
    "research",
    "ship",
    "work",
    "worktree",
)
ALLOWED_COLORS = {"red", "magenta", "green", "cyan", "blue", "yellow"}
BLOCKED_RECOVERY_FRAGMENT = "only for reviewed recovery from a recorded `blocked` phase"
KICKOFF_BLOCKED_ROUTE_FRAGMENT = (
    "an unforced return to the phase the workflow was blocked from"
)

PHASE_MENTION_PATTERN = re.compile(
    r"\b(?:from|when status is)\s+`([a-z_]+)`", re.IGNORECASE
)
TRANSITION_TARGET_PATTERN = re.compile(r"\btransition\s+(?:to\s+)?`?([a-z_]+)`?")
CLAUSE_BOUNDARY_PATTERN = re.compile(r"[.;](?:\s|$)")
RESUME_STEP_PATTERN = re.compile(r"From `([a-z_]+)`.*?continue at Step (\d+)")


def extract_transition_pairs(content: str) -> list[tuple[str, str]]:
    """Pair each claimed current phase with the transition target named in the
    same clause, so callers can check the *edge* is legal, not just that the
    target is a known phase name. Deliberately conservative: a pair is only
    emitted when a `from `<phase>`` / `when status is `<phase>`` mention is
    followed, before the next clause boundary or the next phase mention,
    by an explicit `transition [to] `<target>`` — otherwise it is skipped
    rather than guessed. A `--force` mention anywhere in that clause exempts
    it, since forced recoveries are legal outside the normal transition map.
    """
    pairs: list[tuple[str, str]] = []
    for mention in PHASE_MENTION_PATTERN.finditer(content):
        phase = mention.group(1)
        start = mention.end()
        next_mention = PHASE_MENTION_PATTERN.search(content, start)
        limit = next_mention.start() if next_mention else len(content)
        boundary = CLAUSE_BOUNDARY_PATTERN.search(content, start)
        if boundary:
            limit = min(limit, boundary.end())
        window = content[start:limit]
        if "--force" in window:
            continue
        target_match = TRANSITION_TARGET_PATTERN.search(window)
        if target_match:
            pairs.append((phase, target_match.group(1)))
    return pairs


def extract_resume_steps(content: str) -> dict[str, int]:
    """Map each phase named in a `From `<phase>`, ... continue at Step <n>`
    resume sentence to the step number in the SAME sentence, so a phase/step
    swap in the prose is caught instead of the two facts being checked
    independently.
    """
    return {
        phase: int(step)
        for phase, step in RESUME_STEP_PATTERN.findall(content)
    }


def _line_containing(content: str, needle: str) -> str | None:
    for line in content.splitlines():
        if needle in line:
            return line
    return None


def load_workflow_state():
    path = ROOT / "scripts" / "workflow_state.py"
    specification = importlib.util.spec_from_file_location(
        "workflow_state_contract", path
    )
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    sys.modules[specification.name] = module
    specification.loader.exec_module(module)
    return module


class WorkflowContractTest(unittest.TestCase):
    def test_commands_exist_and_runtime_states_are_known(self) -> None:
        workflow_state = load_workflow_state()
        state_names = set(workflow_state.TRANSITIONS)
        for command in COMMANDS:
            content = (ROOT / "commands" / f"{command}.md").read_text(encoding="utf-8")
            used_states = set(
                re.findall(
                    r"\b(?:initialized|researching|planning|plan_review|worktree_ready|implementing|implementation_review|accepting|ready_to_ship|committed|complete|blocked|cancelled)\b",
                    content,
                )
            )
            self.assertTrue(used_states <= state_names)

    def test_bundled_script_references_and_hook_are_installed_paths(self) -> None:
        for content in (
            path.read_text(encoding="utf-8")
            for path in (ROOT / "commands").glob("*.md")
        ):
            for reference in re.findall(
                r"(?:python3\s+)?([^\s`]*scripts/[^\s`]+)", content
            ):
                self.assertIn("${CLAUDE_PLUGIN_ROOT}", reference)
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        command = hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertEqual(
            "python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pre_pr_gate.py", command
        )

    def test_agents_have_constrained_frontmatter_and_invocation_guidance(self) -> None:
        for agent in AGENTS:
            content = (ROOT / "agents" / f"{agent}.md").read_text(encoding="utf-8")
            frontmatter, body = content.split("---", 2)[1:]
            self.assertIn("model: inherit", frontmatter)
            color = re.search(r"^color: (\w+)$", frontmatter, re.MULTILINE)
            self.assertIsNotNone(color)
            assert color is not None
            self.assertIn(color.group(1), ALLOWED_COLORS)
            self.assertIn("tools:", frontmatter)
            self.assertIn("## When to invoke", body)
            if agent != "implementation-worker":
                self.assertNotIn('"Write"', frontmatter)
                self.assertNotIn('"Edit"', frontmatter)
                self.assertNotIn('"Bash"', frontmatter)

    def test_workflow_commands_name_the_required_independent_agents(self) -> None:
        for command, required_agents in COMMAND_AGENTS.items():
            content = (ROOT / "commands" / f"{command}.md").read_text(encoding="utf-8")
            for agent in required_agents:
                self.assertIn(agent, content, f"/{command} must name {agent}")

    def test_research_command_uses_the_initialized_research_transition(self) -> None:
        workflow_state = load_workflow_state()
        self.assertIn("researching", workflow_state.TRANSITIONS["initialized"])
        research = (ROOT / "commands" / "research.md").read_text(encoding="utf-8")
        self.assertIn("transition researching", research)

    def test_kickoff_and_research_handle_workflow_state_before_artifacts(self) -> None:
        kickoff = (ROOT / "commands" / "kickoff.md").read_text(encoding="utf-8")
        research = (ROOT / "commands" / "research.md").read_text(encoding="utf-8")
        self.assertIn("task.md", kickoff)
        self.assertLess(kickoff.index(" init"), kickoff.index("task.md"))
        self.assertLess(kickoff.index(" status"), kickoff.index("task.md"))
        self.assertIn("init", research)
        self.assertIn("transition researching", research)

    def test_transition_commands_query_the_runtime_graph_and_forbid_force(self) -> None:
        for command in TRANSITION_COMMANDS:
            content = (ROOT / "commands" / f"{command}.md").read_text(encoding="utf-8")
            self.assertIn("workflow_state.py", content)
            self.assertIn(
                "transitions", content, f"/{command} must query legal destinations"
            )
            self.assertIn(
                "Never use `--force`",
                content,
                f"/{command} must forbid forced transitions",
            )
            self.assertIn(
                "exit code 5",
                content,
                f"/{command} must route after a concurrent-state result",
            )

    def test_documented_transition_destinations_are_runtime_states(self) -> None:
        workflow_state = load_workflow_state()
        destinations = set(workflow_state.TRANSITIONS)
        for command in TRANSITION_COMMANDS:
            content = (ROOT / "commands" / f"{command}.md").read_text(encoding="utf-8")
            documented = set(
                re.findall(
                    r"workflow_state\.py\" --repo \"\$[A-Z_]+\" transition ([a-z_]+)",
                    content,
                )
            )
            documented.update(
                re.findall(r"transition explicitly (?:back )?to `([a-z_]+)`", content)
            )
            self.assertTrue(
                documented <= destinations,
                f"/{command} documents an unknown destination",
            )

    def test_plan_review_backtrack_is_explicit(self) -> None:
        plan = (ROOT / "commands" / "plan.md").read_text(encoding="utf-8")
        self.assertIn("transition explicitly to `planning`", plan)
        self.assertIn("transition explicitly back to `plan_review`", plan)

    def test_worktree_preflight_precedes_apply_and_requires_plan_review(self) -> None:
        worktree = (ROOT / "commands" / "worktree.md").read_text(encoding="utf-8")
        self.assertIn("require source status exactly `plan_review`", worktree)
        self.assertLess(worktree.index("worktree_guard.py"), worktree.index("--apply"))
        self.assertLess(
            worktree.index("status exactly `plan_review`"), worktree.index("--apply")
        )

    def test_resume_routes_are_enumerated_for_entry_commands(self) -> None:
        kickoff = (ROOT / "commands" / "kickoff.md").read_text(encoding="utf-8")
        work = (ROOT / "commands" / "work.md").read_text(encoding="utf-8")
        dual_loop = (ROOT / "commands" / "dual-loop.md").read_text(encoding="utf-8")
        for phase in (
            "worktree_ready",
            "implementing",
            "implementation_review",
            "accepting",
        ):
            self.assertIn(phase, kickoff)
            self.assertIn(f"from `{phase}`", work.lower())
            self.assertIn(f"from `{phase}`", dual_loop.lower())

        self.assertIn("continue at Step 5", work)
        self.assertIn("continue at Step 6", work)
        self.assertIn("continue at Step 4", dual_loop)
        self.assertIn("continue at Step 5", dual_loop)

    def test_transition_pair_extractor_heuristic_is_pinned(self) -> None:
        fixture = (
            "From `researching`, transition `committed` immediately. "
            "From `implementing`, do not transition; unrelated text follows. "
            "When status is `initialized`, transition to `researching` first. "
            "From `blocked`, transition to `planning` only with `--force` recorded."
        )
        self.assertEqual(
            extract_transition_pairs(fixture),
            [("researching", "committed"), ("initialized", "researching")],
        )
        workflow_state = load_workflow_state()
        self.assertNotIn("committed", workflow_state.TRANSITIONS["researching"])
        self.assertIn("researching", workflow_state.TRANSITIONS["initialized"])

    def test_documented_transition_edges_are_legal(self) -> None:
        workflow_state = load_workflow_state()
        found_any_pair = False
        for command in TRANSITION_COMMANDS:
            content = (ROOT / "commands" / f"{command}.md").read_text(encoding="utf-8")
            for phase, target in extract_transition_pairs(content):
                found_any_pair = True
                self.assertIn(
                    phase,
                    workflow_state.TRANSITIONS,
                    f"/{command} claims an unknown current phase `{phase}`",
                )
                self.assertIn(
                    target,
                    workflow_state.TRANSITIONS[phase],
                    f"/{command} documents an illegal edge: {phase} -> {target}",
                )
        self.assertTrue(
            found_any_pair, "extractor found no phase/target pairs across any command"
        )

    def test_resume_routes_pair_phase_with_correct_step(self) -> None:
        work = (ROOT / "commands" / "work.md").read_text(encoding="utf-8")
        dual_loop = (ROOT / "commands" / "dual-loop.md").read_text(encoding="utf-8")
        self.assertEqual(
            extract_resume_steps(work),
            {
                "worktree_ready": 2,
                "implementing": 2,
                "implementation_review": 5,
                "accepting": 6,
            },
        )
        self.assertEqual(
            extract_resume_steps(dual_loop),
            {
                "worktree_ready": 3,
                "implementing": 3,
                "implementation_review": 4,
                "accepting": 5,
            },
        )

    def test_blocked_recovery_routes_are_documented(self) -> None:
        kickoff = (ROOT / "commands" / "kickoff.md").read_text(encoding="utf-8")
        self.assertIn(KICKOFF_BLOCKED_ROUTE_FRAGMENT, kickoff)
        for command in COMMANDS:
            content = (ROOT / "commands" / f"{command}.md").read_text(encoding="utf-8")
            if "--force" in content:
                self.assertIn(
                    BLOCKED_RECOVERY_FRAGMENT,
                    content,
                    f"/{command} mentions --force without the reviewed-recovery sentence",
                )

    def test_workflow_auditor_gates_worktree_ready_in_plan_and_dual_loop(self) -> None:
        plan = (ROOT / "commands" / "plan.md").read_text(encoding="utf-8")
        dual_loop = (ROOT / "commands" / "dual-loop.md").read_text(encoding="utf-8")

        plan_step = _line_containing(plan, "/worktree")
        self.assertIsNotNone(plan_step)
        assert plan_step is not None
        self.assertIn("workflow-auditor", plan_step)
        self.assertLess(
            plan_step.index("workflow-auditor"), plan_step.index("/worktree")
        )

        dual_loop_step = _line_containing(dual_loop, "transition to `worktree_ready`")
        self.assertIsNotNone(dual_loop_step)
        assert dual_loop_step is not None
        self.assertIn("workflow-auditor", dual_loop_step)
        self.assertLess(
            dual_loop_step.index("workflow-auditor"),
            dual_loop_step.index("transition to `worktree_ready`"),
        )


if __name__ == "__main__":
    unittest.main()
