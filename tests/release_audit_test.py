from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "release_audit.py"
SPEC = importlib.util.spec_from_file_location("release_audit", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
release_audit = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = release_audit
SPEC.loader.exec_module(release_audit)


class ReleaseAuditTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def audit(self):
        return release_audit.audit_tree(self.root, 100, [])

    def test_clean_text_tree_passes(self) -> None:
        (self.root / "README.md").write_text("portable project\n", encoding="utf-8")
        self.assertEqual([], self.audit())

    def test_private_home_path_is_rejected(self) -> None:
        private_path = "/" + "Users" + "/example/private.txt"
        (self.root / "notes.txt").write_text(f"open {private_path}\n", encoding="utf-8")
        self.assertEqual("private-path", self.audit()[0].rule)

    def test_secret_shape_is_rejected(self) -> None:
        token = "gh" + "p_" + "A" * 36
        (self.root / "config.txt").write_text(token, encoding="utf-8")
        self.assertEqual("github-token", self.audit()[0].rule)

    def test_environment_variants_and_modern_api_keys_are_rejected(self) -> None:
        environment_name = "." + "env.staging"
        (self.root / environment_name).write_text("DATABASE_PASSWORD=example-value\n", encoding="utf-8")
        token = "sk-" + "proj-" + "a" * 28
        (self.root / "token.txt").write_text(f"SERVICE_API_KEY={token}\n", encoding="utf-8")

        rules = {finding.rule for finding in self.audit()}

        self.assertIn("sensitive-file", rules)
        self.assertIn("service-api-key", rules)

    def test_root_home_path_is_rejected(self) -> None:
        root_path = "/" + "root/.ssh/id_rsa"
        (self.root / "notes.txt").write_text(root_path, encoding="utf-8")
        self.assertEqual("private-path", self.audit()[0].rule)

    def test_binary_and_large_files_are_rejected(self) -> None:
        (self.root / "binary.dat").write_bytes(b"a\x00b")
        (self.root / "large.txt").write_text("x" * 101, encoding="utf-8")
        rules = {finding.rule for finding in self.audit()}
        self.assertEqual({"binary-file", "oversized-file"}, rules)

    def test_external_deny_patterns_are_applied(self) -> None:
        pattern_file = self.root / "deny.txt"
        pattern_file.write_text("private-brand\n", encoding="utf-8")
        (self.root / "content.txt").write_text("Private-Brand\n", encoding="utf-8")
        patterns = release_audit.load_deny_patterns(pattern_file)
        findings = release_audit.audit_tree(self.root, 100, patterns)
        self.assertIn("private-pattern-1", {finding.rule for finding in findings})

    @unittest.skipUnless(hasattr(os, "symlink"), "symbolic links are unavailable")
    def test_symlinked_directory_is_rejected_without_reading_target(self) -> None:
        outside_directory = tempfile.TemporaryDirectory()
        self.addCleanup(outside_directory.cleanup)
        outside = Path(outside_directory.name)
        secret_marker = "-----BEGIN " + "PRIVATE KEY-----"
        (outside / "secret.pem").write_text(secret_marker, encoding="utf-8")
        (self.root / "linked").symlink_to(outside, target_is_directory=True)

        findings = self.audit()

        self.assertEqual(["symlink"], [finding.rule for finding in findings])


if __name__ == "__main__":
    unittest.main()
