from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import subprocess
from unittest.mock import patch
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "workflow_state.py"
SPEC = importlib.util.spec_from_file_location("workflow_state", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
workflow_state = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = workflow_state
SPEC.loader.exec_module(workflow_state)


class WorkflowStateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.repository = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_transitions_follow_the_explicit_graph(self) -> None:
        self.assertEqual("initialized", workflow_state.initialize_state(self.repository)["status"])
        for status in [
            "researching", "planning", "plan_review", "worktree_ready", "implementing", "implementation_review",
            "accepting", "ready_to_ship", "committed", "complete",
        ]:
            self.assertEqual(status, workflow_state.transition_state(self.repository, status)["status"])
        with self.assertRaises(workflow_state.StateError):
            workflow_state.transition_state(self.repository, "implementing")

    def test_illegal_skip_is_rejected(self) -> None:
        workflow_state.initialize_state(self.repository)
        with self.assertRaises(workflow_state.StateError):
            workflow_state.transition_state(self.repository, "accepting")

    def test_bugfix_route_can_begin_implementation_from_initialized(self) -> None:
        workflow_state.initialize_state(self.repository)
        self.assertEqual("implementing", workflow_state.transition_state(self.repository, "implementing")["status"])

    def test_plan_review_can_complete_a_verified_no_code_task(self) -> None:
        workflow_state.initialize_state(self.repository)
        workflow_state.transition_state(self.repository, "researching")
        workflow_state.transition_state(self.repository, "planning")
        workflow_state.transition_state(self.repository, "plan_review")
        self.assertEqual("complete", workflow_state.transition_state(self.repository, "complete")["status"])

    def test_transfer_copies_state_and_known_artifacts_without_overwriting(self) -> None:
        source = self.repository / "source"
        destination = self.repository / "destination"
        for repository in (source, destination):
            repository.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
        workflow_state.initialize_state(source)
        (source / ".agentic" / "plan.md").write_text("verified plan", encoding="utf-8")
        result = workflow_state.transfer_state(source, destination)
        self.assertEqual("initialized", result["status"])
        self.assertEqual("verified plan", (destination / ".agentic" / "plan.md").read_text(encoding="utf-8"))
        with self.assertRaises(workflow_state.StateError):
            workflow_state.transfer_state(source, destination)

    def test_failed_transfer_rolls_back_all_destination_artifacts(self) -> None:
        source = self.repository / "source"
        destination = self.repository / "destination"
        for repository in (source, destination):
            repository.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
        workflow_state.initialize_state(source)
        (source / ".agentic" / "task.md").write_text("source remains", encoding="utf-8")
        original_write = workflow_state._atomic_write
        writes = 0

        def fail_second_write(path: Path, content: bytes) -> None:
            nonlocal writes
            writes += 1
            if writes == 2:
                raise OSError("injected write failure")
            original_write(path, content)

        with patch.object(workflow_state, "_atomic_write", side_effect=fail_second_write):
            with self.assertRaises(workflow_state.StateError):
                workflow_state.transfer_state(source, destination)
        self.assertFalse((destination / ".agentic" / "workflow-state.json").exists())
        self.assertFalse((destination / ".agentic" / "task.md").exists())
        self.assertEqual("source remains", (source / ".agentic" / "task.md").read_text(encoding="utf-8"))

    def test_corrupt_state_is_rejected(self) -> None:
        path = workflow_state.state_path(self.repository)
        path.parent.mkdir()
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(workflow_state.StateError):
            workflow_state.read_state(self.repository)

    def test_atomic_write_leaves_no_temporary_files(self) -> None:
        workflow_state.initialize_state(self.repository)
        path = workflow_state.state_path(self.repository)
        self.assertEqual([], list(path.parent.glob(f".{path.name}.*.tmp")))
        self.assertEqual({"history", "status", "version"}, set(json.loads(path.read_text(encoding="utf-8"))))


if __name__ == "__main__":
    unittest.main()
