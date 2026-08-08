from __future__ import annotations

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).parents[1]
COMMANDS = ("bugfix", "dual-loop", "kickoff", "plan", "research", "ship", "work", "worktree")
AGENTS = ("acceptance-checker", "implementation-planner", "implementation-worker", "plan-reviewer", "repository-researcher", "workflow-auditor")
COMMAND_AGENTS = {
    "research": ("repository-researcher",),
    "plan": ("implementation-planner", "plan-reviewer"),
    "work": ("implementation-worker", "acceptance-checker", "workflow-auditor"),
    "dual-loop": AGENTS,
    "bugfix": ("implementation-worker", "acceptance-checker", "workflow-auditor"),
    "ship": ("workflow-auditor",),
}
ALLOWED_COLORS = {"red", "magenta", "green", "cyan", "blue", "yellow"}


def load_workflow_state():
    path = ROOT / "scripts" / "workflow_state.py"
    specification = importlib.util.spec_from_file_location("workflow_state_contract", path)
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
            used_states = set(re.findall(r"\b(?:initialized|researching|planning|plan_review|worktree_ready|implementing|implementation_review|accepting|ready_to_ship|committed|complete|blocked|cancelled)\b", content))
            self.assertTrue(used_states <= state_names)

    def test_bundled_script_references_and_hook_are_installed_paths(self) -> None:
        for content in (path.read_text(encoding="utf-8") for path in (ROOT / "commands").glob("*.md")):
            for reference in re.findall(r"(?:python3\s+)?([^\s`]*scripts/[^\s`]+)", content):
                self.assertIn("${CLAUDE_PLUGIN_ROOT}", reference)
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        command = hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertEqual("python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pre_pr_gate.py", command)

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


if __name__ == "__main__":
    unittest.main()
