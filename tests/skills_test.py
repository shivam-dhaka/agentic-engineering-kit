import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = REPOSITORY_ROOT / "skills"
CAREFUL_SCRIPT = SKILLS_ROOT / "careful" / "scripts" / "validate_command.py"
FREEZE_SCRIPT = SKILLS_ROOT / "freeze" / "scripts" / "freeze_guard.py"
EXPECTED_SKILLS = {
    "api-design",
    "architecture",
    "careful",
    "code-quality",
    "error-handling",
    "freeze",
    "graph-workflow-design",
    "mermaid",
    "security-practices",
    "technical-discovery",
}


def run_script(script: Path, *arguments: str, input_value: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["python3", str(script), *arguments],
        input=input_value,
        text=True,
        capture_output=True,
        check=False,
    )


class SkillStructureTest(unittest.TestCase):
    def test_expected_skills_have_minimal_valid_frontmatter(self) -> None:
        self.assertEqual({path.name for path in SKILLS_ROOT.iterdir() if path.is_dir()}, EXPECTED_SKILLS)
        for name in EXPECTED_SKILLS:
            skill_file = SKILLS_ROOT / name / "SKILL.md"
            self.assertTrue(skill_file.is_file(), name)
            lines = skill_file.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines[0], "---", name)
            closing = lines.index("---", 1)
            keys = [line.split(":", 1)[0] for line in lines[1:closing] if ":" in line]
            self.assertEqual(keys, ["name", "description"], name)
            self.assertEqual(lines[1], f"name: {name}", name)
            self.assertTrue(lines[2].startswith("description: "), name)
            self.assertGreater(len(lines[2]), 60, name)

    def test_only_guard_skills_bundle_resources(self) -> None:
        for name in EXPECTED_SKILLS - {"careful", "freeze"}:
            files = [path.relative_to(SKILLS_ROOT / name) for path in (SKILLS_ROOT / name).rglob("*") if path.is_file()]
            self.assertEqual(files, [Path("SKILL.md")], name)
        self.assertEqual(
            {path.relative_to(SKILLS_ROOT / "careful") for path in (SKILLS_ROOT / "careful").rglob("*") if path.is_file() and "__pycache__" not in path.parts},
            {Path("SKILL.md"), Path("scripts/validate_command.py")},
        )
        self.assertEqual(
            {path.relative_to(SKILLS_ROOT / "freeze") for path in (SKILLS_ROOT / "freeze").rglob("*") if path.is_file() and "__pycache__" not in path.parts},
            {Path("SKILL.md"), Path("scripts/freeze_guard.py")},
        )

    def test_guard_skills_resolve_bundled_scripts_from_plugin_root(self) -> None:
        for skill_name in ("careful", "freeze"):
            content = (SKILLS_ROOT / skill_name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("${CLAUDE_PLUGIN_ROOT}", content)

class CarefulValidatorTest(unittest.TestCase):
    def assert_allowed(self, command: str) -> None:
        result = run_script(CAREFUL_SCRIPT, "--", command)
        self.assertEqual(result.returncode, 0, result.stderr)

    def assert_blocked(self, command: str) -> None:
        result = run_script(CAREFUL_SCRIPT, "--", command)
        self.assertEqual(result.returncode, 2, f"{command}\n{result.stderr}")
        self.assertIn("BLOCKED:", result.stderr)

    def test_allows_read_only_and_dry_run_commands(self) -> None:
        for command in (
            "git status --short",
            "git clean --dry-run -d",
            "git clean -fdn",
            "terraform plan -destroy",
            "kubectl get pods",
            "printf '%s\\n' 'rm -rf / is documentation'",
            "bash -lc 'git diff --check'",
        ):
            with self.subTest(command=command):
                self.assert_allowed(command)

    def test_blocks_destructive_filesystem_commands_and_compound_forms(self) -> None:
        for command in (
            "/bin/rm -rf /tmp/example",
            "echo ready && rm file",
            "printf value > important.txt",
            "tee important.txt",
            "find build -type f -delete",
            "find . -type f -exec rm -f {} +",
            "find . -type f -ok rm -f {} +",
            "dd if=/dev/zero of=disk.img",
            "echo $(rm file)",
            "echo `unlink file`",
            "env MODE=test sudo -u root command rm file",
            "xargs -0 rm -rf",
            "exec rm -f file.txt",
            "nice -n 5 rm -f file.txt",
            "timeout 5 rm -f file.txt",
            "busybox rm -f file.txt",
            "time rm -f file.txt",
            "stdbuf -oL rm -f file.txt",
        ):
            with self.subTest(command=command):
                self.assert_blocked(command)

    def test_blocks_nested_shell_wrappers(self) -> None:
        for command in (
            "bash -lc 'git reset --hard HEAD'",
            "bash --rcfile /tmp/empty -c 'rm -rf /tmp/example'",
            "bash --norc -c 'rm -rf /tmp/example'",
            "bash -x -c 'rm -rf /tmp/example'",
            "sh -e -c 'rm -rf /tmp/example'",
            "sh -c 'echo ok; terraform destroy -auto-approve'",
            "eval 'kubectl delete namespace demo'",
            "ssh host 'helm uninstall demo'",
        ):
            with self.subTest(command=command):
                self.assert_blocked(command)

    def test_preserves_direct_cli_argument_boundaries(self) -> None:
        for arguments in (
            ("bash", "-lc", "git reset --hard HEAD"),
            ("bash", "-lc", "terraform destroy -auto-approve"),
            ("bash", "--norc", "-c", "rm -rf /tmp/example"),
        ):
            with self.subTest(arguments=arguments):
                result = run_script(CAREFUL_SCRIPT, "--", *arguments)
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_blocks_destructive_git_operations(self) -> None:
        for command in (
            "git -C /tmp/repo clean -fdx",
            "git reset --soft HEAD~1",
            "git checkout -- file.txt",
            "git checkout README.md",
            "git checkout .",
            "git branch -D old-work",
            "git stash clear",
            "git push --force-with-lease origin feature",
            "git push --mirror origin",
            "git push --prune origin",
            "git push origin +feature:main",
            "git push origin :obsolete",
            "git worktree remove /tmp/tree",
            "git update-ref -d refs/heads/main",
            "git symbolic-ref --delete refs/example",
        ):
            with self.subTest(command=command):
                self.assert_blocked(command)

    def test_blocks_destructive_infrastructure_commands(self) -> None:
        for command in (
            "terraform destroy",
            "tofu apply -destroy",
            "terraform apply -destroy=true",
            "kubectl delete deployment app",
            "helm uninstall app",
            "docker system prune",
            "docker --context remote rm container-id",
            "pulumi destroy",
            "gcloud projects delete sample-project",
            "aws s3 rm s3://sample-bucket --recursive",
            "gsutil -m rm -r gs://sample-bucket",
            "az group delete --name sample-group",
        ):
            with self.subTest(command=command):
                self.assert_blocked(command)

    def test_accepts_hook_json(self) -> None:
        payload = json.dumps({"tool_name": "shell", "tool_input": {"command": "bash -lc 'rm file'"}})
        result = run_script(CAREFUL_SCRIPT, input_value=payload)
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_rejects_missing_or_malformed_input(self) -> None:
        missing = run_script(CAREFUL_SCRIPT, input_value=json.dumps({"tool_input": {"path": "file"}}))
        malformed = run_script(CAREFUL_SCRIPT, "--", "bash -lc 'unterminated")
        self.assertEqual(missing.returncode, 64)
        self.assertEqual(malformed.returncode, 64)


class FreezeGuardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary_directory.name)
        self.allowed = self.base / "allowed"
        self.outside = self.base / "outside"
        self.allowed.mkdir()
        self.outside.mkdir()
        self.state = self.base / "session" / "freeze.json"
        result = run_script(FREEZE_SCRIPT, "set", str(self.allowed), "--state", str(self.state))
        self.assertEqual(result.returncode, 0, result.stderr)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def check(self, payload: dict[str, object]) -> subprocess.CompletedProcess[str]:
        return run_script(FREEZE_SCRIPT, "check", "--state", str(self.state), "--payload", json.dumps(payload))

    def test_state_is_absolute_private_and_canonical(self) -> None:
        self.assertTrue(self.state.is_absolute())
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(state, {"root": str(self.allowed.resolve()), "version": 1})
        relative = run_script(FREEZE_SCRIPT, "set", str(self.allowed), "--state", "relative.json")
        self.assertEqual(relative.returncode, 64)

    def test_allows_paths_inside_root(self) -> None:
        payload = {"tool_name": "write_file", "tool_input": {"file_path": str(self.allowed / "new" / "file.txt")}}
        result = self.check(payload)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_resolves_relative_paths_against_explicit_cwd(self) -> None:
        allowed = self.check({"tool_name": "edit", "cwd": str(self.allowed), "tool_input": {"path": "nested/file.py"}})
        blocked = self.check({"tool_name": "edit", "cwd": str(self.allowed), "tool_input": {"path": "../outside/file.py"}})
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertEqual(blocked.returncode, 2, blocked.stderr)

    def test_blocks_outside_and_mixed_nested_targets(self) -> None:
        outside = self.check({"tool_name": "write", "tool_input": {"file_path": str(self.outside / "file.txt")}})
        mixed = self.check(
            {
                "tool_name": "multi_edit",
                "tool_input": {
                    "edits": [
                        {"path": str(self.allowed / "one.txt")},
                        {"target_path": str(self.outside / "two.txt")},
                    ]
                },
            }
        )
        self.assertEqual(outside.returncode, 2, outside.stderr)
        self.assertEqual(mixed.returncode, 2, mixed.stderr)

    def test_blocks_camel_case_mutation_tools(self) -> None:
        for tool_name, path_key in (
            ("NotebookEdit", "notebook_path"),
            ("writeFile", "file_path"),
            ("str_replace_editor", "path"),
            ("applyDiff", "file_path"),
            ("insert_text", "path"),
            ("DeleteFile", "file_path"),
            ("remove_file", "path"),
            ("copy_file", "destination_path"),
            ("save_file", "file_path"),
        ):
            with self.subTest(tool_name=tool_name):
                result = self.check(
                    {"tool_name": tool_name, "tool_input": {path_key: str(self.outside / "file.txt")}}
                )
                self.assertEqual(result.returncode, 2, result.stderr)

    def test_blocks_symlink_escape(self) -> None:
        link = self.allowed / "escape"
        link.symlink_to(self.outside, target_is_directory=True)
        result = self.check({"tool_name": "edit", "tool_input": {"file_path": str(link / "file.txt")}})
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_blocks_structured_mutation_without_target(self) -> None:
        result = self.check({"tool_name": "apply_patch", "tool_input": {"patch": "*** Begin Patch"}})
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("cannot determine", result.stderr)

    def test_does_not_claim_to_guard_shell_redirection(self) -> None:
        payload = {"tool_name": "exec_command", "tool_input": {"cmd": f"printf value > {self.outside / 'file.txt'}"}}
        result = self.check(payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.outside / "file.txt").exists())

    def test_allows_non_file_tools_with_mutation_words(self) -> None:
        for tool_name in ("update_plan", "write_stdin"):
            with self.subTest(tool_name=tool_name):
                result = self.check({"tool_name": tool_name, "tool_input": {"value": "outside"}})
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_clear_disables_guard_for_the_session_state_file(self) -> None:
        cleared = run_script(FREEZE_SCRIPT, "clear", "--state", str(self.state))
        self.assertEqual(cleared.returncode, 0, cleared.stderr)
        result = self.check({"tool_name": "write", "tool_input": {"path": str(self.outside / "file.txt")}})
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_corrupt_state_and_payload(self) -> None:
        self.state.write_text("not-json", encoding="utf-8")
        corrupt = self.check({"tool_name": "write", "tool_input": {"path": str(self.allowed / "file")}})
        self.assertEqual(corrupt.returncode, 64)


if __name__ == "__main__":
    unittest.main()
