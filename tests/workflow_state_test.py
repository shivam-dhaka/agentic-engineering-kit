from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "workflow_state.py"
SPEC = importlib.util.spec_from_file_location("workflow_state", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
workflow_state = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = workflow_state
SPEC.loader.exec_module(workflow_state)


class WorkflowStateTest(unittest.TestCase):
    STATUS_PATHS = {
        "initialized": (),
        "researching": ("researching",),
        "planning": ("researching", "planning"),
        "plan_review": ("researching", "planning", "plan_review"),
        "worktree_ready": ("researching", "planning", "plan_review", "worktree_ready"),
        "implementing": ("implementing",),
        "implementation_review": ("implementing", "implementation_review"),
        "accepting": ("implementing", "implementation_review", "accepting"),
        "ready_to_ship": (
            "implementing",
            "implementation_review",
            "accepting",
            "ready_to_ship",
        ),
        "committed": (
            "implementing",
            "implementation_review",
            "accepting",
            "ready_to_ship",
            "committed",
        ),
        "complete": (
            "implementing",
            "implementation_review",
            "accepting",
            "ready_to_ship",
            "committed",
            "complete",
        ),
        "blocked": ("researching", "blocked"),
        "cancelled": ("cancelled",),
    }

    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.repository = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def _repository_at(self, status: str, suffix: str) -> Path:
        repository = self.repository / suffix
        workflow_state.initialize_state(repository)
        for target in self.STATUS_PATHS[status]:
            reason = (
                f"enter {target}"
                if target in workflow_state.REASON_REQUIRED_STATUSES
                else None
            )
            workflow_state.transition_state(repository, target, reason=reason)
        self.assertEqual(status, workflow_state.read_state(repository)["status"])
        return repository

    def test_declared_lifecycle_accepts_every_legal_edge(self) -> None:
        for source, targets in workflow_state.TRANSITIONS.items():
            for target in targets:
                with self.subTest(source=source, target=target):
                    repository = self._repository_at(source, f"legal-{source}-{target}")
                    reason = (
                        f"enter {target}"
                        if target in workflow_state.REASON_REQUIRED_STATUSES
                        else None
                    )
                    self.assertEqual(
                        target,
                        workflow_state.transition_state(
                            repository, target, reason=reason
                        )["status"],
                    )

        blocked = self._repository_at("blocked", "legal-blocked-recovery")
        self.assertEqual(
            "researching",
            workflow_state.transition_state(blocked, "researching")["status"],
        )

    def test_every_undeclared_edge_is_rejected_without_a_state_write(self) -> None:
        for source in workflow_state.TRANSITIONS:
            probe = self._repository_at(source, f"allowed-{source}")
            state = workflow_state.read_state(probe)
            allowed = workflow_state.allowed_transitions_for_status(
                source, state["history"]
            )
            for target in set(workflow_state.TRANSITIONS) - allowed:
                with self.subTest(source=source, target=target):
                    repository = self._repository_at(
                        source, f"illegal-{source}-{target}"
                    )
                    before = workflow_state.state_path(repository).read_bytes()
                    reason = (
                        f"enter {target}"
                        if target in workflow_state.REASON_REQUIRED_STATUSES
                        else None
                    )
                    with self.assertRaises(workflow_state.IllegalTransition):
                        workflow_state.transition_state(
                            repository, target, reason=reason
                        )
                    self.assertEqual(
                        before, workflow_state.state_path(repository).read_bytes()
                    )

    def test_illegal_transition_preserves_state_bytes_and_uses_exit_five(self) -> None:
        workflow_state.initialize_state(self.repository)
        before = workflow_state.state_path(self.repository).read_bytes()
        with self.assertRaises(workflow_state.IllegalTransition):
            workflow_state.transition_state(self.repository, "accepting")
        self.assertEqual(
            before, workflow_state.state_path(self.repository).read_bytes()
        )
        completed = subprocess.run(
            [
                sys.executable,
                str(MODULE_PATH),
                "--repo",
                str(self.repository),
                "transition",
                "accepting",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(5, completed.returncode)
        self.assertEqual(
            before, workflow_state.state_path(self.repository).read_bytes()
        )

    def test_force_requires_reason_and_creates_auditable_record(self) -> None:
        workflow_state.initialize_state(self.repository)
        with self.assertRaisesRegex(
            workflow_state.StateError, "require a non-empty reason"
        ):
            workflow_state.transition_state(self.repository, "accepting", force=True)
        workflow_state.transition_state(self.repository, "researching")
        workflow_state.transition_state(
            self.repository, "blocked", reason="normal route cannot represent recovery"
        )
        result = workflow_state.transition_state(
            self.repository, "accepting", force=True, reason="manual recovery"
        )
        record = result["history"][-1]
        self.assertEqual({"from", "to", "timestamp", "forced", "reason"}, set(record))
        self.assertEqual("blocked", record["from"])
        self.assertEqual("accepting", record["to"])
        self.assertTrue(record["forced"])
        self.assertEqual("manual recovery", record["reason"])
        self.assertTrue(record["timestamp"].endswith("Z"))

    def test_force_cannot_skip_into_delivery_or_reopen_terminal_states(self) -> None:
        initialized = self._repository_at("initialized", "force-initialized")
        initialized_state = workflow_state.state_path(initialized).read_bytes()
        with self.assertRaises(workflow_state.IllegalTransition):
            workflow_state.transition_state(
                initialized, "accepting", force=True, reason="skip"
            )
        self.assertEqual(
            initialized_state, workflow_state.state_path(initialized).read_bytes()
        )

        blocked = self._repository_at("blocked", "force-delivery")
        blocked_state = workflow_state.state_path(blocked).read_bytes()
        blocked_activity = (
            blocked / ".agentic" / "workflow-activity.jsonl"
        ).read_bytes()
        with self.assertRaises(workflow_state.IllegalTransition):
            workflow_state.transition_state(
                blocked, "ready_to_ship", force=True, reason="skip review"
            )
        self.assertEqual(blocked_state, workflow_state.state_path(blocked).read_bytes())
        self.assertEqual(
            blocked_activity,
            (blocked / ".agentic" / "workflow-activity.jsonl").read_bytes(),
        )

        for terminal in ("complete", "cancelled"):
            with self.subTest(terminal=terminal):
                repository = self._repository_at(terminal, f"force-{terminal}")
                before = workflow_state.state_path(repository).read_bytes()
                with self.assertRaises(workflow_state.IllegalTransition):
                    workflow_state.transition_state(
                        repository, "implementing", force=True, reason="reopen"
                    )
                self.assertEqual(
                    before, workflow_state.state_path(repository).read_bytes()
                )

    def test_blocked_recovers_only_to_its_predecessor_and_cancelled_is_terminal(
        self,
    ) -> None:
        workflow_state.initialize_state(self.repository)
        workflow_state.transition_state(self.repository, "researching")
        with self.assertRaisesRegex(
            workflow_state.StateError, "require a non-empty reason"
        ):
            workflow_state.transition_state(self.repository, "blocked")
        workflow_state.transition_state(
            self.repository, "blocked", reason="waiting for a decision"
        )
        with self.assertRaises(workflow_state.IllegalTransition):
            workflow_state.transition_state(self.repository, "committed")
        self.assertEqual(
            "researching",
            workflow_state.transition_state(self.repository, "researching")["status"],
        )
        workflow_state.transition_state(
            self.repository, "cancelled", reason="request withdrawn"
        )
        with self.assertRaises(workflow_state.IllegalTransition):
            workflow_state.transition_state(self.repository, "planning")

    def test_transitions_command_returns_machine_readable_graph(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(MODULE_PATH), "transitions", "accepting"],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, completed.returncode)
        self.assertEqual(
            {"accepting": ["blocked", "cancelled", "implementing", "ready_to_ship"]},
            json.loads(completed.stdout),
        )
        self.assertEqual(
            set(workflow_state.TRANSITIONS), set(workflow_state.transitions_payload())
        )

        workflow_state.initialize_state(self.repository)
        workflow_state.transition_state(self.repository, "researching")
        workflow_state.transition_state(
            self.repository, "blocked", reason="waiting for input"
        )
        blocked = subprocess.run(
            [
                sys.executable,
                str(MODULE_PATH),
                "--repo",
                str(self.repository),
                "transitions",
                "blocked",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, blocked.returncode)
        self.assertEqual(
            {"blocked": ["cancelled", "researching"]}, json.loads(blocked.stdout)
        )

    def test_activity_is_emitted_after_successful_transition_but_never_after_refusal(
        self,
    ) -> None:
        workflow_state.initialize_state(self.repository)
        workflow_state.transition_state(self.repository, "researching")
        activity_path = self.repository / ".agentic" / "workflow-activity.jsonl"
        events = [
            json.loads(line)
            for line in activity_path.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(1, len(events))
        self.assertEqual({"event", "from", "to", "timestamp", "forced"}, set(events[0]))
        self.assertEqual("initialized", events[0]["from"])
        before = activity_path.read_bytes()
        with self.assertRaises(workflow_state.IllegalTransition):
            workflow_state.transition_state(self.repository, "committed")
        self.assertEqual(before, activity_path.read_bytes())

        activity_path.unlink()
        activity_path.mkdir()
        with patch("sys.stderr") as stderr:
            result = workflow_state.transition_state(self.repository, "planning")
        self.assertEqual("planning", result["status"])
        self.assertTrue(stderr.write.called)

    def test_concurrent_transitions_never_lose_successful_history_or_activity(
        self,
    ) -> None:
        for index in range(10):
            repository = self.repository / f"concurrent-{index}"
            workflow_state.initialize_state(repository)
            workflow_state.transition_state(repository, "researching")
            commands = (
                [
                    sys.executable,
                    str(MODULE_PATH),
                    "--repo",
                    str(repository),
                    "transition",
                    "planning",
                ],
                [
                    sys.executable,
                    str(MODULE_PATH),
                    "--repo",
                    str(repository),
                    "transition",
                    "blocked",
                    "--reason",
                    "concurrent escalation",
                ],
            )
            processes = [
                subprocess.Popen(
                    command, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
                )
                for command in commands
            ]
            results = [process.communicate(timeout=10) for process in processes]
            return_codes = [process.returncode for process in processes]
            self.assertTrue(set(return_codes) <= {0, 5}, results)
            successful = return_codes.count(0)
            state = workflow_state.read_state(repository)
            events = (
                (repository / ".agentic" / workflow_state.ACTIVITY_FILENAME)
                .read_text(encoding="utf-8")
                .splitlines()
            )
            self.assertEqual(2 + successful, len(state["history"]))
            self.assertEqual(1 + successful, len(events))

    def test_corrupt_and_malformed_history_are_rejected(self) -> None:
        path = workflow_state.state_path(self.repository)
        path.parent.mkdir()
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(workflow_state.StateError):
            workflow_state.read_state(self.repository)
        malformed = {
            "version": 2,
            "status": "researching",
            "history": [
                {
                    "from": None,
                    "to": "initialized",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "forced": False,
                },
                {
                    "from": "initialized",
                    "to": "researching",
                    "timestamp": "bad",
                    "forced": False,
                },
            ],
        }
        path.write_text(json.dumps(malformed), encoding="utf-8")
        with self.assertRaises(workflow_state.StateError):
            workflow_state.read_state(self.repository)
        forced_without_reason = {
            "version": 2,
            "status": "accepting",
            "history": [
                {
                    "from": None,
                    "to": "initialized",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "forced": False,
                },
                {
                    "from": "initialized",
                    "to": "researching",
                    "timestamp": "2026-01-01T00:00:01Z",
                    "forced": False,
                },
                {
                    "from": "researching",
                    "to": "blocked",
                    "timestamp": "2026-01-01T00:00:02Z",
                    "forced": False,
                    "reason": "waiting",
                },
                {
                    "from": "blocked",
                    "to": "accepting",
                    "timestamp": "2026-01-01T00:00:03Z",
                    "forced": True,
                },
            ],
        }
        path.write_text(json.dumps(forced_without_reason), encoding="utf-8")
        with self.assertRaisesRegex(
            workflow_state.StateError, "history records require a reason"
        ):
            workflow_state.read_state(self.repository)

        malformed["history"][0]["timestamp"] = "2026-01-01T00:00:02Z"
        malformed["history"][1] = {
            "from": "initialized",
            "to": "researching",
            "timestamp": "2026-01-01T00:00:01Z",
            "forced": False,
        }
        path.write_text(json.dumps(malformed), encoding="utf-8")
        with self.assertRaisesRegex(
            workflow_state.StateError, "timestamps must be nondecreasing"
        ):
            workflow_state.read_state(self.repository)

        unsafe_force = {
            "version": 2,
            "status": "accepting",
            "history": [
                {
                    "from": None,
                    "to": "initialized",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "forced": False,
                },
                {
                    "from": "initialized",
                    "to": "accepting",
                    "timestamp": "2026-01-01T00:00:01Z",
                    "forced": True,
                    "reason": "skip",
                },
            ],
        }
        path.write_text(json.dumps(unsafe_force), encoding="utf-8")
        with self.assertRaisesRegex(
            workflow_state.StateError, "blocked non-delivery recovery"
        ):
            workflow_state.read_state(self.repository)

    def test_version_one_state_is_read_and_upgraded_on_the_next_write_or_transfer(
        self,
    ) -> None:
        legacy = {
            "version": 1,
            "status": "planning",
            "history": ["initialized", "researching", "planning"],
        }
        path = workflow_state.state_path(self.repository)
        path.parent.mkdir()
        path.write_text(json.dumps(legacy), encoding="utf-8")
        status = subprocess.run(
            [
                sys.executable,
                str(MODULE_PATH),
                "--repo",
                str(self.repository),
                "status",
            ],
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(0, status.returncode)
        self.assertEqual(2, json.loads(status.stdout)["version"])
        normalized = workflow_state.read_state(self.repository)
        self.assertEqual(2, normalized["version"])
        self.assertEqual("planning", normalized["status"])
        self.assertEqual("initialized", normalized["history"][0]["to"])
        self.assertEqual(1, json.loads(path.read_text(encoding="utf-8"))["version"])

        transitioned = workflow_state.transition_state(self.repository, "plan_review")
        self.assertEqual(2, transitioned["version"])
        self.assertEqual(2, json.loads(path.read_text(encoding="utf-8"))["version"])

        source = self.repository / "legacy-source"
        destination = self.repository / "legacy-destination"
        for repository in (source, destination):
            repository.mkdir()
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
        source_path = workflow_state.state_path(source)
        source_path.parent.mkdir()
        source_path.write_text(json.dumps(legacy), encoding="utf-8")
        workflow_state.transfer_state(source, destination)
        self.assertEqual(
            2,
            json.loads(
                workflow_state.state_path(destination).read_text(encoding="utf-8")
            )["version"],
        )

        unsafe_legacy = {
            "version": 1,
            "status": "ready_to_ship",
            "history": ["initialized", "researching", "blocked", "ready_to_ship"],
        }
        source_path.write_text(json.dumps(unsafe_legacy), encoding="utf-8")
        with self.assertRaisesRegex(
            workflow_state.StateError, "blocked non-delivery recovery"
        ):
            workflow_state.read_state(source)

    def test_symlinked_state_storage_is_rejected(self) -> None:
        target = self.repository / "target"
        target.mkdir()
        (self.repository / ".agentic").symlink_to(target, target_is_directory=True)
        with self.assertRaises(workflow_state.StateError):
            workflow_state.initialize_state(self.repository)
        (self.repository / ".agentic").unlink()
        (self.repository / ".agentic").mkdir()
        external = self.repository / "external.json"
        external.write_text("{}", encoding="utf-8")
        workflow_state.state_path(self.repository).symlink_to(external)
        with self.assertRaises(workflow_state.StateError):
            workflow_state.read_state(self.repository)

    def test_transfer_copies_state_and_known_artifacts_without_overwriting(
        self,
    ) -> None:
        source = self.repository / "source"
        destination = self.repository / "destination"
        for repository in (source, destination):
            repository.mkdir(parents=True)
            subprocess.run(["git", "init", "-q", str(repository)], check=True)
        workflow_state.initialize_state(source)
        (source / ".agentic" / "plan.md").write_text("verified plan", encoding="utf-8")
        result = workflow_state.transfer_state(source, destination)
        self.assertEqual("initialized", result["status"])
        self.assertEqual(
            "verified plan",
            (destination / ".agentic" / "plan.md").read_text(encoding="utf-8"),
        )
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

        with patch.object(
            workflow_state, "_atomic_write", side_effect=fail_second_write
        ):
            with self.assertRaises(workflow_state.StateError):
                workflow_state.transfer_state(source, destination)
        self.assertFalse((destination / ".agentic" / "workflow-state.json").exists())
        self.assertFalse((destination / ".agentic" / "task.md").exists())
        self.assertEqual(
            "source remains",
            (source / ".agentic" / "task.md").read_text(encoding="utf-8"),
        )

    def test_atomic_write_leaves_no_temporary_files(self) -> None:
        workflow_state.initialize_state(self.repository)
        path = workflow_state.state_path(self.repository)
        self.assertEqual([], list(path.parent.glob(f".{path.name}.*.tmp")))
        self.assertEqual(
            {"history", "status", "version"},
            set(json.loads(path.read_text(encoding="utf-8"))),
        )


if __name__ == "__main__":
    unittest.main()
