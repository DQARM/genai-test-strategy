"""Regression tests for maintainers' checks; input Markdown is always treated as data."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import yaml
import check_repository as repo
import run_checks


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.readme = self.root / "README.md"
        self.target = self.root / "中文 文件.md"
        self.target.write_text("# 測試標題\n## A *Title*\n## A Title\n<a id='custom'></a>\n", encoding="utf-8")

    def links(self, data):
        self.readme.write_text(data, encoding="utf-8")
        return repo.check_links(self.root, [self.readme, self.target])

    def test_encoded_heading_duplicate_reference_and_file(self):
        data = ("# Overview\n[here](#overview)\n[中文](中文%20文件.md#測試標題)\n"
                "[next][ref]\n\n[ref]: <中文 文件.md#a-title-1>\n\n"
                '<a href="中文%20文件.md#custom">manual</a>\n![alt](README.md)\n')
        self.assertEqual(self.links(data), ([], 5, 4))

    def test_ignore_examples_and_external_urls_without_executing(self):
        ticks = chr(96)
        sample = ("[example](https://example.invalid/a)\n" + ticks + "[bad](absent)" + ticks + "\n\n" +
                  ticks * 3 + "sh\ntouch unexpected\n[bad](missing.md)\n" + ticks * 3 + "\n")
        self.assertEqual(self.links(sample), ([], 0, 0))

    def test_bad_links_case_escape_images_and_anchors(self):
        bad = ("[x](missing.md) [y](README.md#missing) [case](readme.md) "
               "[outside](../else.txt) ![z](file.png) <img src='missing.png'>")
        self.assertEqual(len(self.links(bad)[0]), 6)

    def test_missing_and_empty_mandatory_file(self):
        self.assertEqual(len(repo.required_errors(self.root, ["absent", self.target.name])), 1)
        self.readme.touch()
        self.assertEqual(len(repo.required_errors(self.root, ["README.md"])), 1)

    def test_python_grammar_and_invalid_syntax_without_execution(self):
        file = self.root / "module.py"
        file.write_text("raise SystemExit('must not run')", encoding="utf-8")
        self.assertEqual(repo.syntax_errors([file]), [])
        for code in ("if :", "try:\n pass\nexcept* Exception:\n pass", "return 1"):
            with self.subTest(code=code):
                file.write_text(code, encoding="utf-8")
                self.assertEqual(len(repo.syntax_errors([file])), 1)

    def test_workflow_triggers_matrix_permissions_and_diagnostics(self):
        workflow = repo.ROOT / ".github/workflows/quality.yml"
        config = yaml.load(workflow.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        self.assertEqual(config["on"], {k: {"branches": ["main"]} for k in ("pull_request", "push")})
        self.assertEqual(config["permissions"], {"contents": "read"})
        strategy = config["jobs"]["regression"]["strategy"]
        self.assertEqual(strategy["fail-fast"], "false")
        self.assertEqual(set(strategy["matrix"]["os"]), {"ubuntu-latest", "windows-latest"})
        self.assertEqual(set(strategy["matrix"]["python"]), {"3.12", "3.13"})
        for name in ("regression", "browser"):
            job = config["jobs"][name]
            self.assertNotIn("permissions", job)
            self.assertNotIn("continue-on-error", job)
            self.assertTrue(any("maintenance/run_checks.py" in step.get("run", "")
                                and ("--browser" in step["run"]) == (name == "browser") for step in job["steps"]))
            for step in job["steps"]:
                self.assertNotIn("continue-on-error", step)
                if "uses" in step:
                    self.assertRegex(step["uses"], r"^actions/[\w-]+@[a-f0-9]{40}$")
                if step.get("uses", "").startswith("actions/checkout@"):
                    self.assertEqual(step["with"]["persist-credentials"], "false")
            self.assertTrue(any(step.get("uses", "").startswith("actions/upload-artifact@")
                                and step.get("if") == "always()" for step in job["steps"]))

    def test_empty_discovery_is_not_a_pass(self):
        with self.assertRaisesRegex(ValueError, "No tests"):
            run_checks.suite_check(str(self.root), "test_*.py", io.StringIO())

    def test_failure_and_skip_are_visible(self):
        for ident, line, status in (("skip", "self.skipTest('not executed')", "NOT_RUN"),
                                    ("fail", "self.fail('expected failure')", "FAIL")):
            with self.subTest(ident=ident):
                test = self.root / ("test_synthetic_" + ident + ".py")
                test.write_text("import unittest\nclass T(unittest.TestCase):\n def test_x(self): " + line + "\n",
                                encoding="utf-8")
                row = run_checks.suite_check(str(self.root), test.name, io.StringIO())
                self.assertEqual((row["tests"], row["status"]), (1, status))


class ArchiveCompatibilityTests(unittest.TestCase):
    def test_frozen_scores_and_schema_one_on_disposable_copies(self):
        archive = repo.ROOT / "validation/2026-11-23-workflow-fixes/behavior-evidence.zip"

        def run(script, *args, expected=0):
            p = subprocess.run([sys.executable, str(repo.ROOT / script), *args], cwd=repo.ROOT,
                               capture_output=True, encoding="utf-8", timeout=90)
            self.assertEqual(p.returncode, expected, p.stderr + p.stdout[:1500])
            return p.stdout

        def frozen_files(root):
            return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob("*") if p.is_file()}

        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            with zipfile.ZipFile(archive) as data:
                data.extractall(root)
            expected = json.loads((root / "score.json").read_text(encoding="utf-8"))
            self.assertEqual(json.loads(run("evals/evaluate.py", "score", root)), expected)
            for cid in ("case-09", "case-10", "case-11", "case-12"):
                with self.subTest(case=cid):
                    folder = root / "artifacts" / cid
                    project = folder / "files"
                    before = frozen_files(project)
                    capture = json.loads((folder / "capture.json").read_text(encoding="utf-8"))
                    self.assertEqual(before, {k: v for k, v in capture["after"].items()
                                              if not k.startswith("qa/tools/")})
                    tool = "scripts/qa_project.py"
                    original = run(tool, "digest", project)
                    self.assertFalse(json.loads(run(tool, "check", project))["errors"])
                    run(tool, "render", project)
                    self.assertTrue((project / "qa/report.html").is_file())
                    gate = run(tool, "check", project, "--gate", "baseline", expected=1)
                    self.assertTrue(json.loads(gate)["errors"])
                    self.assertEqual(run(tool, "digest", project), original)
                    after = frozen_files(project)
                    changed = {name for name in set(before) | set(after) if before.get(name) != after.get(name)}
                    self.assertLessEqual(changed, {"qa/" + name for name in (
                        "report.html", "questions.md", "spec.md", "risks.md", "traceability.md", "test-cases.md",
                        "test-design.md", "id-glossary.md", "source-reading.md", "interview.md")})


if __name__ == "__main__":
    unittest.main()
