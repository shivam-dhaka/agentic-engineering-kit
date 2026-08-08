from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
import subprocess
import os
import io
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).parents[1]


def load_module(name: str, path: Path):
    specification = importlib.util.spec_from_file_location(name, path)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


evidence_marker = load_module("evidence_marker", ROOT / "scripts" / "evidence_marker.py")
pre_pr_gate = load_module("pre_pr_gate", ROOT / "scripts" / "pre_pr_gate.py")


class EvidenceGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.repository = Path(self.temporary_directory.name)
        subprocess.run(["git", "init", "-q", str(self.repository)], check=True)
        self.sha = "a" * 40

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_acceptance_requires_evidence_and_markers_are_sha_bound(self) -> None:
        with self.assertRaises(evidence_marker.EvidenceError):
            evidence_marker.write_marker(self.repository, "acceptance", self.sha)
        with self.assertRaises(evidence_marker.EvidenceError):
            evidence_marker.write_marker(self.repository, "review", self.sha)
        evidence_marker.write_marker(self.repository, "review", self.sha, "reviewed diff")
        with self.assertRaises(evidence_marker.EvidenceError):
            evidence_marker.read_marker(self.repository, "review", "b" * 40)

    def test_pr_parser_covers_wrappers_and_ignores_unrelated_text(self) -> None:
        self.assertTrue(pre_pr_gate.contains_pr_create("env FOO=1 command gh --repo org/repo pr create --fill"))
        self.assertTrue(pre_pr_gate.contains_pr_create("echo ok; (gh pr create)"))
        self.assertTrue(pre_pr_gate.contains_pr_create("sh -c 'gh pr create --fill'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("exec /usr/bin/env -i --chdir /tmp gh --repo=org/repo pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create("sudo -u root command -p gh pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create("bash -lc 'gh pr create'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("bash --rcfile /tmp/x -c 'gh pr create'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("bash --norc -c 'gh pr create'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("env -S 'gh pr create --fill'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("sudo -D /tmp gh pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create("sudo -u root env -S 'gh pr create'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("command env --split-string='gh pr create'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("bash -O extglob -c 'gh pr create'"))
        self.assertTrue(pre_pr_gate.contains_pr_create("bash -o posix -c 'gh pr create'"))
        self.assertTrue(pre_pr_gate.contains_pr_create('eval "gh pr create"'))
        self.assertTrue(pre_pr_gate.contains_pr_create("echo `gh pr create`"))
        self.assertTrue(pre_pr_gate.contains_pr_create("echo $(gh pr create)"))
        self.assertTrue(pre_pr_gate.contains_pr_create("xargs gh pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create("find . -exec gh pr create \\;"))
        self.assertTrue(pre_pr_gate.contains_pr_create("$(printf gh) pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create('bash -c "$(printf gh) pr create"'))
        self.assertTrue(pre_pr_gate.contains_pr_create("GH=gh; $GH pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create('bash -c "$GH pr create"'))
        self.assertTrue(pre_pr_gate.contains_pr_create("`printf gh` pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create("GH=g; ${GH}h pr create"))
        self.assertTrue(pre_pr_gate.contains_pr_create('bash -c "G=g; ${G}h pr create"'))
        self.assertFalse(pre_pr_gate.contains_pr_create("echo 'gh pr create'"))
        self.assertFalse(pre_pr_gate.contains_pr_create("printf 'gh pr create'"))
        self.assertFalse(pre_pr_gate.contains_pr_create("gh issue create --title x"))
        self.assertFalse(pre_pr_gate.contains_pr_create("$TOOL --version"))

    def test_malformed_hook_json_fails_closed_but_unrelated_valid_payload_allows(self) -> None:
        with patch.object(sys, "stdin", io.StringIO("not-json")):
            self.assertEqual(2, pre_pr_gate.main())
        with patch.object(sys, "stdin", io.StringIO("[]")):
            self.assertEqual(2, pre_pr_gate.main())
        with patch.object(sys, "stdin", io.StringIO('{"tool_input":{"command":"echo safe"}}')):
            self.assertEqual(0, pre_pr_gate.main())

    def test_gate_rejects_stale_markers_and_malformed_hook_input_is_safe(self) -> None:
        evidence_marker.write_marker(self.repository, "review", self.sha, "reviewed")
        evidence_marker.write_marker(self.repository, "acceptance", self.sha, "tests passed")
        payload = {"cwd": str(self.repository), "tool_input": {"command": "gh pr create"}}
        with patch.object(pre_pr_gate, "current_head", return_value="b" * 40):
            self.assertFalse(pre_pr_gate.gate(payload)[0])
        self.assertFalse(pre_pr_gate.gate({"tool_input": {"command": "gh pr create"}, "cwd": []})[0])
        self.assertTrue(pre_pr_gate.gate({"tool_input": {"command": "echo hello"}})[0])
        self.assertTrue(pre_pr_gate.gate("not json")[0])

    def test_marker_json_has_no_leftover_temporary_file(self) -> None:
        evidence_marker.write_marker(self.repository, "acceptance", self.sha, "verified")
        marker = evidence_marker.marker_path(self.repository, "acceptance")
        self.assertEqual([], list(marker.parent.glob(f".{marker.name}.*.tmp")))
        self.assertEqual("acceptance", json.loads(marker.read_text(encoding="utf-8"))["kind"])

    def test_evidence_rejects_control_characters_and_invalid_git_directory(self) -> None:
        with self.assertRaises(evidence_marker.EvidenceError):
            evidence_marker.write_marker(self.repository, "review", self.sha, "bad\ntext")
        not_a_repo = self.repository / "not-a-repo"
        not_a_repo.mkdir()
        with self.assertRaises(evidence_marker.EvidenceError):
            evidence_marker.write_marker(not_a_repo, "review", self.sha, "reviewed")

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_symlinked_git_directory_is_rejected(self) -> None:
        external = self.repository / "external"
        linked = self.repository / "linked"
        subprocess.run(["git", "init", "-q", str(external)], check=True)
        linked.mkdir()
        (linked / ".git").symlink_to(external / ".git", target_is_directory=True)
        with self.assertRaises(evidence_marker.EvidenceError):
            evidence_marker.write_marker(linked, "review", self.sha, "reviewed")

    def test_gate_accepts_nested_cwd_when_top_level_markers_match(self) -> None:
        nested = self.repository / "src" / "nested"
        nested.mkdir(parents=True)
        evidence_marker.write_marker(self.repository, "review", self.sha, "reviewed")
        evidence_marker.write_marker(self.repository, "acceptance", self.sha, "verified")
        payload = {"cwd": str(nested), "tool_input": {"command": "gh pr create"}}
        with patch.object(pre_pr_gate, "current_head", return_value=self.sha):
            self.assertTrue(pre_pr_gate.gate(payload)[0])


if __name__ == "__main__":
    unittest.main()
