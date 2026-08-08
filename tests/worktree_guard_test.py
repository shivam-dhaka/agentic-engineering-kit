from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "worktree_guard.py"
SPEC = importlib.util.spec_from_file_location("worktree_guard", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
worktree_guard = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = worktree_guard
SPEC.loader.exec_module(worktree_guard)


class WorktreeGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.repository = Path(self.temporary_directory.name) / "repo"
        self.repository.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.repository)], check=True)
        subprocess.run(["git", "-C", str(self.repository), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(self.repository), "config", "user.name", "Test"], check=True)
        (self.repository / "README.md").write_text("test\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repository), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(self.repository), "commit", "-qm", "initial"], check=True)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_plan_is_non_mutating_and_rejects_main(self) -> None:
        plan = worktree_guard.plan_worktree(self.repository, "feature/one", self.repository.parent.resolve() / "repo-feature")
        self.assertEqual("feature/one", plan["branch"])
        self.assertFalse(Path(plan["path"]).exists())
        with self.assertRaises(worktree_guard.WorktreeError):
            worktree_guard.plan_worktree(self.repository, "main", Path("../other"))

    def test_traversal_and_symlink_parent_are_rejected(self) -> None:
        with self.assertRaises(worktree_guard.WorktreeError):
            worktree_guard.validate_path(self.repository, Path("../outside"))
        if hasattr(os, "symlink"):
            linked_parent = self.repository.parent / "link"
            linked_parent.symlink_to(self.repository.parent, target_is_directory=True)
            with self.assertRaises(worktree_guard.WorktreeError):
                worktree_guard.validate_path(self.repository, linked_parent / "child")

    def test_existing_checked_out_branch_is_rejected(self) -> None:
        branch = subprocess.run(
            ["git", "-C", str(self.repository), "branch", "--show-current"], check=True, capture_output=True, text=True
        ).stdout.strip()
        with self.assertRaises(worktree_guard.WorktreeError):
            worktree_guard.plan_worktree(self.repository, branch, self.repository.parent.resolve() / "another-worktree")

    def test_apply_creates_new_and_existing_branch_worktrees(self) -> None:
        new_path = self.repository.parent.resolve() / "new-worktree"
        new_plan = worktree_guard.plan_worktree(self.repository, "feature/new", new_path)
        worktree_guard.apply_worktree(new_plan)
        self.assertTrue((new_path / ".git").exists())
        subprocess.run(["git", "-C", str(self.repository), "branch", "feature/existing"], check=True)
        existing_path = self.repository.parent.resolve() / "existing-worktree"
        existing_plan = worktree_guard.plan_worktree(self.repository, "feature/existing", existing_path)
        worktree_guard.apply_worktree(existing_plan)
        self.assertTrue((existing_path / ".git").exists())

    def test_tracked_agentic_paths_block_plan_before_branch_or_worktree_creation(self) -> None:
        (self.repository / ".agentic").mkdir()
        (self.repository / ".agentic" / "task.md").write_text("tracked", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repository), "add", ".agentic/task.md"], check=True)
        subprocess.run(["git", "-C", str(self.repository), "commit", "-qm", "track agentic"], check=True)
        target = self.repository.parent.resolve() / "rejected-worktree"
        with self.assertRaises(worktree_guard.WorktreeError):
            worktree_guard.plan_worktree(self.repository, "feature/rejected", target)
        self.assertFalse(target.exists())
        branch = subprocess.run(
            ["git", "-C", str(self.repository), "branch", "--list", "feature/rejected"], check=True, capture_output=True, text=True
        ).stdout.strip()
        self.assertEqual("", branch)


if __name__ == "__main__":
    unittest.main()
