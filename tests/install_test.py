from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIRECTORY = Path(__file__).resolve().parent.parent / "scripts"
PROJECT_ROOT = SCRIPTS_DIRECTORY.parent
sys.path.insert(0, str(SCRIPTS_DIRECTORY))

import install as installer
import uninstall as uninstaller


class InstallerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        base = Path(self.temporary_directory.name)
        self.source_root = base / "source"
        self.target_root = base / "target"
        self._write_source()

    def _write(self, relative_path: str, content: str) -> None:
        path = self.source_root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def _write_source(self) -> None:
        self._write(".claude-plugin/plugin.json", '{"name": "agentic-engineering-kit"}\n')
        self._write("LICENSE", "MIT\n")
        self._write("README.md", "# Kit\n")
        self._write("scripts/install.py", "install\n")
        self._write("scripts/uninstall.py", "uninstall\n")
        self._write("scripts/evidence_marker.py", "evidence\n")
        self._write("scripts/pre_pr_gate.py", "gate\n")
        self._write("scripts/workflow_state.py", "state\n")
        self._write("scripts/worktree_guard.py", "worktree\n")
        self._write("agents/reviewer.md", "review\n")
        self._write("commands/review.md", "command\n")
        self._write("skills/review/SKILL.md", "skill\n")
        self._write("skills/review/__pycache__/ignored.pyc", "generated\n")
        self._write("src/review_pipeline.mjs", "export {};\n")
        self._write("hooks/hooks.json", '{"hooks": {}}\n')

    def test_dry_run_does_not_create_target(self) -> None:
        messages = installer.install(self.source_root, self.target_root, dry_run=True)

        self.assertFalse(self.target_root.exists())
        self.assertTrue(any(message.startswith("install:") for message in messages))

    def test_install_and_uninstall_round_trip_preserves_unowned_files(self) -> None:
        self.target_root.mkdir()
        preexisting_directory = self.target_root / "commands"
        preexisting_directory.mkdir()
        unrelated_file = self.target_root / "notes.txt"
        unrelated_file.write_text("keep\n", encoding="utf-8")

        installer.install(self.source_root, self.target_root)

        manifest = installer.load_manifest(self.target_root, required=True)
        self.assertIsNotNone(manifest)
        assert manifest is not None
        self.assertFalse(manifest.hooks_enabled)
        self.assertFalse((self.target_root / "hooks/hooks.json").exists())
        self.assertFalse((self.target_root / "skills/review/__pycache__/ignored.pyc").exists())
        self.assertTrue((self.target_root / "commands/review.md").is_file())
        self.assertTrue((self.target_root / "src/review_pipeline.mjs").is_file())
        self.assertTrue((self.target_root / "scripts/workflow_state.py").is_file())
        self.assertTrue((self.target_root / "scripts/worktree_guard.py").is_file())
        self.assertTrue((self.target_root / "scripts/evidence_marker.py").is_file())
        self.assertTrue((self.target_root / "scripts/pre_pr_gate.py").is_file())

        uninstaller.uninstall(self.target_root)

        self.assertEqual(unrelated_file.read_text(encoding="utf-8"), "keep\n")
        self.assertTrue(preexisting_directory.is_dir())
        self.assertFalse((self.target_root / installer.MANIFEST_NAME).exists())

    def test_project_source_installs_complete_kickoff_module(self) -> None:
        installer.install(PROJECT_ROOT, self.target_root, hooks_enabled=True)

        manifest = installer.load_manifest(self.target_root, required=True)
        self.assertIsNotNone(manifest)
        assert manifest is not None
        self.assertEqual("1.2.0", manifest.version)

        expected_paths = (
            "commands/kickoff.md",
            "commands/work.md",
            "commands/dual-loop.md",
            "commands/ship.md",
            "agents/repository-researcher.md",
            "agents/implementation-worker.md",
            "agents/acceptance-checker.md",
            "scripts/workflow_state.py",
            "scripts/worktree_guard.py",
            "scripts/evidence_marker.py",
            "scripts/pre_pr_gate.py",
            "hooks/hooks.json",
        )
        for relative_path in expected_paths:
            with self.subTest(relative_path=relative_path):
                self.assertTrue((self.target_root / relative_path).is_file())

        uninstaller.uninstall(self.target_root)

    def test_hook_choice_is_opt_in_and_preserved_on_reinstall(self) -> None:
        installer.install(self.source_root, self.target_root, hooks_enabled=True)
        installer.install(self.source_root, self.target_root)

        manifest = installer.load_manifest(self.target_root, required=True)
        self.assertIsNotNone(manifest)
        assert manifest is not None
        self.assertTrue(manifest.hooks_enabled)
        self.assertTrue((self.target_root / "hooks/hooks.json").is_file())

        installer.install(self.source_root, self.target_root, hooks_enabled=False)

        self.assertFalse((self.target_root / "hooks/hooks.json").exists())

    def test_unowned_conflict_is_not_overwritten(self) -> None:
        conflicting_file = self.target_root / "commands/review.md"
        conflicting_file.parent.mkdir(parents=True)
        conflicting_file.write_text("local\n", encoding="utf-8")

        with self.assertRaisesRegex(installer.InstallError, "unowned destination"):
            installer.install(self.source_root, self.target_root)

        self.assertEqual(conflicting_file.read_text(encoding="utf-8"), "local\n")
        self.assertFalse((self.target_root / installer.MANIFEST_NAME).exists())

    def test_modified_owned_file_blocks_install_and_uninstall(self) -> None:
        installer.install(self.source_root, self.target_root)
        modified_file = self.target_root / "commands/review.md"
        modified_file.write_text("changed locally\n", encoding="utf-8")

        with self.assertRaisesRegex(installer.InstallError, "owned file was modified"):
            installer.install(self.source_root, self.target_root)
        with self.assertRaisesRegex(installer.InstallError, "owned file was modified"):
            uninstaller.uninstall(self.target_root)

        self.assertEqual(modified_file.read_text(encoding="utf-8"), "changed locally\n")
        self.assertTrue((self.target_root / installer.MANIFEST_NAME).is_file())

    def test_owned_unmodified_file_can_be_updated(self) -> None:
        installer.install(self.source_root, self.target_root)
        self._write("commands/review.md", "updated command\n")

        installer.install(self.source_root, self.target_root)

        self.assertEqual(
            (self.target_root / "commands/review.md").read_text(encoding="utf-8"),
            "updated command\n",
        )

    def test_case_insensitive_source_collision_is_rejected(self) -> None:
        with self.assertRaisesRegex(installer.InstallError, "case-insensitive filesystems"):
            installer._ensure_portable_path_uniqueness(("agents/reviewer.md", "agents/Reviewer.md"))

    def test_manifest_rejects_non_portable_and_traversal_paths(self) -> None:
        invalid_paths = (
            "../outside",
            "/absolute",
            "C:\\outside",
            "nested\\windows",
            "name:stream",
            "CON",
            "file.",
        )
        for invalid_path in invalid_paths:
            with self.subTest(invalid_path=invalid_path):
                with self.assertRaises(installer.InstallError):
                    installer.safe_relative_path(invalid_path)

        self.target_root.mkdir()
        payload = {
            "schema_version": installer.SCHEMA_VERSION,
            "name": installer.KIT_NAME,
            "version": "1.0.0",
            "hooks_enabled": False,
            "files": {"../outside": "0" * 64},
        }
        (self.target_root / installer.MANIFEST_NAME).write_text(json.dumps(payload), encoding="utf-8")

        with self.assertRaises(installer.InstallError):
            installer.load_manifest(self.target_root, required=True)

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_symbolic_link_destination_is_rejected(self) -> None:
        outside_directory = Path(self.temporary_directory.name) / "outside"
        outside_directory.mkdir()
        self.target_root.mkdir()
        os.symlink(outside_directory, self.target_root / "commands")

        with self.assertRaisesRegex(installer.InstallError, "symbolic-link destination"):
            installer.install(self.source_root, self.target_root)

        self.assertEqual(list(outside_directory.iterdir()), [])

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_symbolic_link_target_root_is_rejected_by_both_tools(self) -> None:
        installer.install(self.source_root, self.target_root)
        linked_root = Path(self.temporary_directory.name) / "linked-target"
        os.symlink(self.target_root, linked_root)

        with self.assertRaisesRegex(installer.InstallError, "target root must not be a symbolic link"):
            installer.install(self.source_root, linked_root)
        with self.assertRaisesRegex(installer.InstallError, "target root must not be a symbolic link"):
            uninstaller.uninstall(linked_root)

        self.assertTrue((self.target_root / installer.MANIFEST_NAME).is_file())

    def test_fresh_install_rolls_back_after_copy_failure(self) -> None:
        original_atomic_copy = installer._atomic_copy
        copy_count = 0

        def fail_during_copy(source: Path, destination: Path) -> None:
            nonlocal copy_count
            copy_count += 1
            if copy_count == 3:
                raise OSError("injected copy failure")
            original_atomic_copy(source, destination)

        with mock.patch.object(installer, "_atomic_copy", side_effect=fail_during_copy):
            with self.assertRaisesRegex(installer.InstallError, "was rolled back"):
                installer.install(self.source_root, self.target_root)

        self.assertFalse(self.target_root.exists())

    def test_failed_install_preserves_preexisting_empty_parent_directory(self) -> None:
        preexisting_directory = self.target_root / "commands"
        preexisting_directory.mkdir(parents=True)

        with mock.patch.object(installer, "_atomic_copy", side_effect=OSError("injected copy failure")):
            with self.assertRaisesRegex(installer.InstallError, "was rolled back"):
                installer.install(self.source_root, self.target_root)

        self.assertTrue(preexisting_directory.is_dir())

    def test_upgrade_rolls_back_files_and_manifest_after_write_failure(self) -> None:
        installer.install(self.source_root, self.target_root)
        installed_file = self.target_root / "commands/review.md"
        original_content = installed_file.read_text(encoding="utf-8")
        original_manifest = (self.target_root / installer.MANIFEST_NAME).read_bytes()
        self._write("commands/review.md", "updated command\n")

        with mock.patch.object(installer, "_atomic_write_text", side_effect=OSError("injected manifest failure")):
            with self.assertRaisesRegex(installer.InstallError, "was rolled back"):
                installer.install(self.source_root, self.target_root)

        self.assertEqual(installed_file.read_text(encoding="utf-8"), original_content)
        self.assertEqual((self.target_root / installer.MANIFEST_NAME).read_bytes(), original_manifest)
        uninstaller.uninstall(self.target_root)

    def test_ci_can_only_be_started_manually(self) -> None:
        workflow = (PROJECT_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        workflow_lines = workflow.splitlines()
        on_line = workflow_lines.index("on:")
        trigger_lines: list[str] = []
        for line in workflow_lines[on_line + 1 :]:
            if line and not line.startswith(" "):
                break
            if re.match(r"^  [A-Za-z_]+:\s*$", line):
                trigger_lines.append(line.strip().removesuffix(":"))

        self.assertEqual(trigger_lines, ["workflow_dispatch"])


if __name__ == "__main__":
    unittest.main()
