"""Offline diagnostics on synthetic projects. No changes to the active installation."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import qa_project as qa


class DoctorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "測試 project #1"
        with contextlib.redirect_stdout(io.StringIO()):
            qa.init(argparse.Namespace(standalone=True, name="Synthetic"), self.root)
        self.bundle = self.root.parent / "安裝 目錄"
        (self.bundle / "scripts").mkdir(parents=True)
        (self.bundle / "README.md").write_text("| 手冊版本 | 2.0.1 |\n", encoding="utf-8")
        self.review = self.bundle / "skills/genai-test-review"
        self.review.mkdir(parents=True)
        (self.review / "README.md").write_text("版本 1.2.3，測試\n", encoding="utf-8")
        self.install = self.bundle / "scripts/qa_project.py"
        self.copy = self.root / "qa/tools/qa_project.py"
        self.marker = self.root / ".qa-project.json"
        self.registry = self.root / "qa/registry.json"
        self.install.write_bytes(self.copy.read_bytes())

    def report(self):
        return qa.doctor_report(self.root, self.bundle)

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(self.copy), "doctor", str(self.root), *args],
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                                encoding="utf-8", capture_output=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def test_equivalent_root_spelling_preserves_project_boundary(self):
        # Emulate a noncanonical root on all hosts, including Windows temp path aliases.
        alias = self.root / ".." / self.root.name
        self.assertEqual(qa.safe(alias, "qa/registry.json").resolve(), self.registry)
        self.assertEqual(qa.inspect(alias), qa.inspect(self.root))
        self.assertEqual(qa.doctor_report(alias, self.bundle)["status"], "OK")
        with self.assertRaisesRegex(ValueError, "traversal"):
            qa.safe(alias, "../outside")

    def test_matches_and_does_not_modify_project_or_installation(self):
        def snapshot():
            return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in self.root.parent.rglob("*")}
        before = snapshot()
        options = ("--install-dir", str(self.bundle))
        report = json.loads(self.cli(*options, "--json"))
        self.assertEqual(report["status"], "OK")
        self.assertEqual(report["project_vs_install"], "MATCH")
        self.assertEqual(report["versions"]["manual"], "2.0.1")
        self.assertEqual(report["versions"]["review"], "1.2.3")
        self.assertEqual(report["versions"]["project_tool"], qa.VERSION)
        self.assertEqual(report["versions"]["running_tool"], qa.VERSION)
        self.assertTrue(all(report["environment"][k] != "UNKNOWN" for k in ("git", "python", "os")))
        self.assertIn("專案相對安裝版本  MATCH", self.cli(*options))
        self.assertEqual(snapshot(), before)

    def test_project_copy_has_no_implicit_installation(self):
        result = json.loads(self.cli("--json"))
        for k in ("manual", "installed_tool", "review"):
            self.assertEqual(result["versions"][k], "UNKNOWN")
        self.assertEqual(result["project_vs_install"], "UNKNOWN")
        self.assertEqual(result["status"], "WARN")

    def test_missing_explicit_source_never_falls_back(self):
        data = qa.doctor_report(self.root, self.bundle / "absent", self.review)
        self.assertEqual(data["versions"]["installed_tool"], "UNKNOWN")
        self.assertEqual(data["versions"]["review"], "1.2.3")
        self.assertEqual(data["versions"]["manual"], "UNKNOWN")

    def test_compare_numerically_and_separate_all_version_sources(self):
        obj = qa.read(self.marker)
        obj["tool_version"] = "0.5.0"
        qa.write(self.marker, obj)
        self.copy.write_text('VERSION = "2.10.0"\n', encoding="utf-8")
        for v, status in (("2.9.9", "AHEAD"), ("3.0.0", "BEHIND"), ("2.10.1", "BEHIND"), ("2.10.0", "MATCH")):
            with self.subTest(v=v):
                self.install.write_text(f'VERSION = "{v}"\nraise RuntimeError("do not execute")\n', encoding="utf-8")
                data = self.report()
                self.assertEqual(data["project_vs_install"], status)
                self.assertEqual(data["versions"]["initialized_with"], "0.5.0")
                self.assertEqual(data["versions"]["running_tool"], qa.VERSION)
                self.assertEqual(data["versions"]["project_tool"], "2.10.0")
                self.assertEqual(data["versions"]["installed_tool"], v)
                self.assertTrue(data["advice"])

    def test_nonliteral_ambiguous_and_unparseable_versions(self):
        for code in ['VERSION = make_version()', 'VERSION="latest"', 'VERSION="1.0.0"\nVERSION="2.0.0"',
                     'VERSION="1.0.0-rc1"', 'VERSION =', '# VERSION="1.0.0"']:
            with self.subTest(code=code):
                self.install.write_text(code, encoding="utf-8")
                data = self.report()
                self.assertEqual(data["versions"]["installed_tool"], "UNKNOWN")
                self.assertEqual(data["project_vs_install"], "UNKNOWN")
        self.install.write_bytes(b'\xff')
        self.assertEqual(self.report()["versions"]["installed_tool"], "UNKNOWN")

    def test_legacy_schema_and_empty_directories(self):
        qa.write(self.marker, {"schema_version": 1})
        qa.write(self.registry, {"schema_version": 1, "project": {"name": "legacy"}})
        (self.root / "qa/runs").rmdir()
        report = self.report()
        self.assertEqual(report["versions"]["initialized_with"], "UNKNOWN")
        self.assertEqual(report["schema"]["compatibility"], "COMPATIBLE")
        self.assertEqual(report["status"], "WARN")
        self.assertIn("qa/runs", report["missing_or_invalid"])
        self.assertFalse((self.root / "qa/runs").exists())

    def test_conflicting_and_malformed_schema(self):
        for marker, reg, outcome in ((1, 2, "INCOMPATIBLE"), (2, 1, "INCOMPATIBLE"),
                                      (True, 1, "UNKNOWN"), (1, "1", "UNKNOWN"), (1, None, "UNKNOWN")):
            with self.subTest(marker=marker, registry=reg):
                qa.write(self.marker, {"schema_version": marker})
                qa.write(self.registry, {"schema_version": reg})
                result = json.loads(self.cli("--json", expected=1))
                self.assertEqual(result["schema"]["compatibility"], outcome)
                self.assertTrue(result["errors"])

    def test_damaged_inputs_and_missing_project_tool(self):
        self.copy.unlink()
        self.registry.write_bytes(b'{"schema_version":')
        report = self.report()
        self.assertEqual(report["versions"]["project_tool"], "UNKNOWN")
        self.assertIn("qa/tools/qa_project.py", report["missing_or_invalid"])
        self.assertEqual(report["status"], "ERROR")
        self.assertIn("registry.json", str(report["errors"]))

    def test_absent_root_is_not_initialized(self):
        absent = self.root.parent / "missing"
        self.assertEqual(qa.doctor_report(absent, self.bundle)["status"], "ERROR")
        self.assertFalse(absent.exists())

    def test_git_unavailable_returns_diagnostic(self):
        with patch.object(qa.subprocess, "run", side_effect=FileNotFoundError):
            data = self.report()
        self.assertEqual(data["environment"]["git"], "UNKNOWN")
        self.assertEqual(data["status"], "WARN")


if __name__ == "__main__":
    unittest.main()
