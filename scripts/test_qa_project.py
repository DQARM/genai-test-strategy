"""Regression checks using synthetic projects and approvals; never product evidence."""
import hashlib
import copy
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from urllib.parse import unquote, urlsplit

import qa_project
from qa_project import review_handoff_text

TOOL = Path(__file__).with_name("qa_project.py")


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def get(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def handoff_paths(content):
    """Decode the actual path literals emitted in the same-workspace instruction."""
    line = next(line for line in content.splitlines() if line.startswith("同一工作區："))
    decoder = json.JSONDecoder()
    text = line.split("審查專案 ", 1)[1]
    project, end = decoder.raw_decode(text)
    remaining = text[end:]
    separator = "，讀取 "
    if not remaining.startswith(separator):
        raise ValueError("Missing handoff prompt path")
    prompt, _ = decoder.raw_decode(remaining[len(separator):])
    return project, prompt


class HandoffFormattingTests(unittest.TestCase):
    def test_handoff_paths_round_trip_on_all_hosts(self):
        # Pure paths exercise Windows escaping even on a non-Windows test host.
        roots = [PureWindowsPath(r"D:\GenAI-Keyless_2"),
                 PureWindowsPath(r"C:\test\new\專案 with spaces #1"),
                 PureWindowsPath(r"\\server\share\專案 with spaces"),
                 PurePosixPath('/tmp/專案 with spaces #1'),
                 PurePosixPath('/tmp/quote" and back\\slash')]
        for root in roots:
            pack = root / "qa" / "review-packs" / "REV-002"
            for portable in (False, True):
                with self.subTest(root=str(root), portable=portable):
                    content = review_handoff_text(root, pack, "REV-002", "a" * 64, portable)
                    self.assertEqual(handoff_paths(content), (str(root), str(pack / "PROMPT.md")))


class ReportParser(HTMLParser):
    def __init__(self, content):
        super().__init__()
        self.ids, self.links, self.records, self.scripts = [], [], {}, []
        self.in_script = False
        self.current = None
        self.matrix_cells, self.cell = {}, None
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        if tag == 'article' and 'data-record-id' in attrs:
            self.current = attrs['data-record-id']
            self.records[self.current] = {'anchor': attrs['id'], 'links': [], 'text': ''}
        if tag == 'td' and 'data-aspect' in attrs and 'data-level' in attrs:
            self.cell = {'text': '', 'links': []}
            self.matrix_cells[(attrs['data-level'], attrs['data-aspect'])] = self.cell
        if tag == 'a':
            href = attrs.get('href', '')
            self.links.append(href)
            if self.cell is not None:
                self.cell['links'].append(href)
            if self.current:
                self.records[self.current]['links'].append(href)
        if tag == 'script':
            self.in_script = True
            self.scripts.append((attrs, []))

    def handle_endtag(self, tag):
        if tag == 'td':
            self.cell = None
        if tag == 'script':
            self.in_script = False
        if tag == 'article':
            self.current = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell['text'] += data
        if self.in_script:
            self.scripts[-1][1].append(data)
        if self.current:
            self.records[self.current]['text'] += data


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="qa-test-")
        self.root = Path(self.temp.name) / "專案 with spaces"
        self.run_tool("init", "--name", "Synthetic fixture")
        self.initial_report = (self.root / "qa/report.html").read_text(encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def run_tool(self, command, *args, ok=True, root=None):
        p = subprocess.run([sys.executable, str(TOOL), command, str(root or self.root), *args],
                           capture_output=True, text=True, encoding="utf-8",
                           env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        if ok:
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        else:
            self.assertNotEqual(p.returncode, 0, p.stdout + p.stderr)
        return p

    def git(self, *args):
        p = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, check=True)
        return p.stdout.decode()

    def assert_only_offline_filter_script(self, report):
        # Compare the actual script and attributes with a file rendered before
        # inserting hostile fixture values. This checks the executable context.
        self.assertEqual([attrs for attrs, _ in report.scripts], [{"id": "case-filter-script"}])
        self.assertEqual(report.scripts, ReportParser(self.initial_report).scripts)

    def reading_fixture(self, source):
        # Real reads of synthetic test files; never a receipt for user documents.
        return {"seq": 1, "source_sha256": sha(self.root / source["path"]), "status": "scoped", "depth": "content",
                "purpose": "Synthetic tool regression", "method": "Read synthetic UTF-8 fixture",
                "read_scope": ["whole synthetic file"], "unread_scope": [], "limitations": [],
                "findings": [{"locator": "whole file", "type": "quote", "text": (self.root / source["path"]).read_text(encoding="utf-8")}],
                "evidence_refs": [], "read_at": None, "recorded_at": "2026-11-13T00:00:00Z"}

    def cite(self, sid="SRC-SPEC", seq=1, index=1):
        return {"source_id": sid, "reading_seq": seq, "finding_index": index}

    def fixture(self):
        root = self.root
        (root / "inputs").mkdir()
        (root / "inputs/spec.md").write_text("Synthetic test rule: after evaluate, output ON.\n", encoding="utf-8")
        (root / "inputs/harness.md").write_text("Synthetic harness: reset, evaluate, inspect output; isolated state.\n", encoding="utf-8")
        (root / "qa/decisions/DEC-001.md").write_text("Synthetic approval fixture for tool regression tests only.\n", encoding="utf-8")
        confirm = {"by": "synthetic-fixture-owner", "at": "2026-11-09T00:00:00Z", "evidence_ref": "qa/decisions/DEC-001.md"}
        reg = get(root / "qa/registry.json")
        reg["scope"] = {"objective": "Check synthetic output", "in": ["module"], "out": ["physical device"],
                        "selected_ac_ids": ["AC-001"], "selected_risk_ids": ["RISK-001"],
                        "selected_scenario_ids": ["SC-001"], "selected_case_ids": ["TC-001"], "decision_ref": "DEC-001"}
        reg["sources"] = [{"id": sid, "path": path, "sha256": sha(root / path), "locator": "whole file", "kind": kind,
                           "status": "confirmed"} for sid, path, kind in
                          [("SRC-SPEC", "inputs/spec.md", "normative"), ("SRC-HARNESS", "inputs/harness.md", "harness")]]
        for source in reg["sources"]:
            source["readings"] = [self.reading_fixture(source)]
        reg["decisions"] = [{"id": "DEC-001", "statement": "Synthetic adoption", **confirm}]
        rule = {"id": "REQ-001", "text": "Output must be ON after evaluate", "revision": 1, "status": "confirmed",
                "source_refs": ["SRC-SPEC"], "source_citations": [self.cite()], "decision_refs": ["DEC-001"], "confirmation": confirm}
        reg["requirements"] = [rule]
        reg["acceptance"] = [{**rule, "id": "AC-001", "requirement_ids": ["REQ-001"],
                              "oracle": {"observe": "output", "when": "after evaluate", "tolerance": "exact"}}]
        reg["project"]["risk_criteria"] = {"status": "confirmed", "decision_refs": ["DEC-001"],
            "severity": {"high": "Synthetic main function lost", "low": "Synthetic cosmetic effect"},
            "likelihood": {"high": "Observed often in synthetic fixture", "low": "Rare in synthetic fixture"},
            "priority": {"P1": "Selected synthetic scope", "P2": "Later synthetic scope"}}
        rule["risk_assessment"] = {"status": "confirmed", "requirement_revision": 1,
            "rationale": "Synthetic assessment of missing control", "decision_refs": ["DEC-001"]}
        reg["risks"] = [{"id": "RISK-001", "failure": "OFF after evaluate", "impact": "control lost",
                         "requirement_ids": ["REQ-001"], "severity": "high", "severity_rationale": "Main output unavailable",
                         "likelihood": "unknown", "likelihood_rationale": "No field data",
                         "uncertainty": "high", "priority": "P1", "rationale": "selected promise",
                         "source_refs": ["SRC-SPEC"], "source_citations": [self.cite()]}]
        reg["scenarios"] = [{"id": "SC-001", "description": "Evaluate from OFF", "category": "state",
                             "ac_ids": ["AC-001"], "risk_ids": ["RISK-001"], "selection": "keep", "reason": "risk selected"}]
        reg["coverage_items"] = [{"id": "COV-001", "ac_ids": ["AC-001"], "technique": "state-transition",
                                   "description": "OFF -> evaluate -> ON", "selection": "keep", "reason": "selected transition"}]
        reg["design_choices"] = [{"id": "DES-001", "objective": "Check the control output after evaluation",
            "natures": ["functional"], "quality_aspects": ["正確性"], "technique": "state-transition",
            "applicability": "applicable", "selection": "adopt", "reason": "Evaluating changes device state",
            "criterion": "Exercise the selected OFF-to-ON transition", "ac_ids": ["AC-001"], "risk_ids": ["RISK-001"],
            "model_rows": [{"label": "OFF to ON", "inputs": "Initially OFF; evaluate", "expected": "output ON",
                            "coverage_ids": ["COV-001"]}]}]
        put(root / "qa/registry.json", reg)
        case = {"id": "TC-001", "title": "Evaluate changes OFF to ON", "revision": 1, "status": "ready",
                "purpose": "Detect missing output", "level": "unit", "type": "manual", "ac_ids": ["AC-001"],
                "risk_ids": ["RISK-001"], "scenario_ids": ["SC-001"], "coverage_ids": ["COV-001"],
                "environment": {"target": "isolated fixture", "build_binding": "record fixture version at run", "tools": "fixture v1", "binding_refs": ["SRC-HARNESS"], "source_citations": [self.cite("SRC-HARNESS")]},
                "preconditions": [{"action": "reset fixture to OFF", "verify": "read output OFF"}],
                "data": [{"name": "initial", "value": "OFF", "unit": "discrete", "basis": "SRC-HARNESS", "source_citations": [self.cite("SRC-HARNESS")]}],
                "steps": [{"n": 1, "action": "evaluate once", "input": "OFF", "observe": "output", "when": "on return", "evidence": "capture fixture JSON",
                           "checks": [{"expected": "output ON", "rule_refs": ["AC-001"], "coverage_ids": ["COV-001"]}]}],
                "cleanup": [{"action": "close fixture", "verify": "process terminated"}], "independence": "fresh process each case",
                "verdict_rules": {"pass": "ON", "fail": "not ON with valid input", "inconclusive": "no output"}, "blockers": []}
        put(root / "qa/cases/TC-001.json", case)
        self.run_tool("check")
        artifact = self.run_tool("digest").stdout.strip()
        put(root / "qa/reviews/REV-001.json", {"id": "REV-001", "artifact_digest": artifact,
            "reviewer": "synthetic-reviewer", "session": "synthetic-session", "at": "2026-11-09T00:01:00Z",
            "independence": "human", "checked_case_ids": ["TC-001"], "rounds": ["traceability", "executable", "coverage", "consistency"], "findings": []})
        put(root / "qa/approvals/APP-001.json", {**confirm, "artifact_digest": artifact, "case_ids": ["TC-001"]})
        return reg, case

    def refresh_review(self):
        # Synthetic approval fixtures only, after an intentional test-data change.
        artifact = self.run_tool("digest").stdout.strip()
        for filename in ("qa/reviews/REV-001.json", "qa/approvals/APP-001.json"):
            path = self.root / filename
            data = get(path)
            data["artifact_digest"] = artifact
            put(path, data)

    def charter(self):
        return {"id": "EXP-001", "title": "Observe repeat evaluation", "status": "ready",
                "mission": "Learn behavior where product rule is missing", "scope": ["synthetic isolated fixture"],
                "timebox_minutes": 10, "ac_ids": [], "question_ids": [], "source_refs": ["SRC-HARNESS"],
                "binding_refs": ["SRC-HARNESS"],
                "source_citations": [self.cite("SRC-HARNESS")],
                "preconditions": [{"action": "reset fixture", "verify": "read OFF"}],
                "actions": [{"action": "evaluate twice", "observe": "two outputs", "evidence": "record actual JSON"}],
                "stop_conditions": ["timebox ends", "fixture becomes unavailable"],
                "cleanup": [{"action": "close fixture", "verify": "process terminated"}]}

    def qa_pair(self, **changes):
        row = {"id": "QA-001", "kind": "clarification", "question_id": None,
               "question_text": "哪些模式允許匯出？", "options": ["所有模式", "只有維修模式"],
               "answer_text": "第二個", "answer_status": "answered", "capture": "verbatim",
               "missing_reason": None, "asked_at": None, "answered_at": None, "answered_by": "使用者",
               "interpretation": "只有維修模式允許；其餘限制未確認。", "related_ids": [],
               "supersedes": None, "change_reason": None}
        row.update(changes)
        return row

    def record_pair(self, row, ok=True):
        put(self.root / "qa/input.json", row)
        return self.run_tool("record-qa", "--input", "qa/input.json", ok=ok)

    def reading_input(self, source, **changes):
        row = self.reading_fixture(source)
        del row["seq"], row["recorded_at"]
        row.update(changes)
        return row

    def record_reading(self, row, sid="SRC-SPEC", ok=True):
        put(self.root / "qa/reading-input.json", row)
        return self.run_tool("record-reading", "--source", sid, "--input", "qa/reading-input.json", ok=ok)

    def test_reading_inventory_never_marks_registered_sources_read(self):
        reg, case = self.fixture()
        for s in reg["sources"]:
            s.pop("readings")
        case["status"] = "draft"
        for group in ("requirements", "acceptance", "risks"):
            reg[group][0].pop("source_citations")
        case["environment"].pop("source_citations")
        case["data"][0].pop("source_citations")
        put(self.root / "qa/registry.json", reg)
        put(self.root / "qa/cases/TC-001.json", case)
        before = (self.root / "qa/registry.json").read_bytes()
        self.run_tool("inventory")
        self.assertEqual(before, (self.root / "qa/registry.json").read_bytes())
        self.assertIn("no source reading record", self.run_tool("check").stdout)
        self.run_tool("render")
        self.assertIn("未留下閱讀紀錄", (self.root / "qa/report.html").read_text(encoding="utf-8"))

    def test_reading_append_preserves_content_and_adoption(self):
        reg, _ = self.fixture()
        source = reg["sources"][0]
        row = self.reading_input(source, status="partial", unread_scope=["Other sections not inspected"],
            findings=[{"locator": "line 1", "type": "quote", "text": "  Output ON\nexact original spacing  ", "interpretation": "Separate synthetic interpretation"}])
        self.record_reading(row)
        current = get(self.root / "qa/registry.json")
        stored = current["sources"][0]["readings"][1]
        self.assertEqual(stored["findings"], row["findings"])
        self.assertEqual(stored["seq"], 2)
        self.assertEqual(current["sources"][0]["readings"][0], source["readings"][0])
        self.assertEqual(current["sources"][0]["status"], source["status"])
        self.assertEqual(current["requirements"], reg["requirements"])
        self.assertIsNone(stored["read_at"])
        self.assertTrue(stored["recorded_at"])
        self.assertEqual(json.loads(self.run_tool("show-source", "--id", "SRC-SPEC", "--reading", "2").stdout), stored)
        self.assertNotIn("exact original spacing", self.run_tool("show-source").stdout)

    def test_reading_wrong_hash_or_empty_claim_does_not_write(self):
        reg, _ = self.fixture()
        before = (self.root / "qa/registry.json").read_bytes()
        for changes in ({"source_sha256": "0" * 64}, {"findings": []}, {"read_scope": []},
                        {"depth": "index"}, {"read_at": "2026-11-13"}, {"seq": 99},
                        {"status": "partial", "unread_scope": []}):
            self.record_reading(self.reading_input(reg["sources"][0], **changes), ok=False)
            self.assertEqual(before, (self.root / "qa/registry.json").read_bytes())

    def test_index_reading_cannot_supply_ready_case_content(self):
        reg, case = self.fixture()
        row = reg["sources"][0]["readings"][0]
        row.update(status="partial", depth="index", read_scope=["Table of contents"], unread_scope=["All body sections"],
                   findings=[{"locator": "TOC", "type": "quote", "text": "3.2 Control"}])
        put(self.root / "qa/registry.json", reg)
        self.assertIn("index-only reading does not provide content evidence", self.run_tool("check", ok=False).stdout)
        case["status"] = "blocked"
        put(self.root / "qa/cases/TC-001.json", case)
        self.assertIn("index-only", self.run_tool("check").stdout)
        self.run_tool("render")
        self.assertIn("僅目錄／索引", (self.root / "qa/report.html").read_text(encoding="utf-8"))

    def test_partial_content_only_supports_located_findings(self):
        reg, _ = self.fixture()
        row = reg["sources"][0]["readings"][0]
        row.update(status="partial", unread_scope=["Other chapters"], read_scope=["Control rule paragraph"])
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        reg["acceptance"][0]["source_citations"][0]["finding_index"] = 2
        put(self.root / "qa/registry.json", reg)
        self.assertIn("unknown reading/finding", self.run_tool("check", ok=False).stdout)

    def test_reading_failed_attempt_keeps_failure_without_confirmation(self):
        reg, _ = self.fixture()
        row = self.reading_input(reg["sources"][0], status="failed", findings=[], read_scope=[],
                                 unread_scope=["Body"], limitations=["Encrypted file; decoder unavailable"])
        self.record_reading(row)
        state = json.loads(self.run_tool("show-source").stdout)[0]["reading"]
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["read_scope"], [])
        self.assertEqual(get(self.root / "qa/registry.json")["sources"][0]["status"], "confirmed")

    def test_reading_source_replacement_invalidates_citation_even_after_inventory_update(self):
        reg, _ = self.fixture()
        (self.root / "inputs/spec.md").write_text("Changed synthetic rule", encoding="utf-8")
        reg["sources"][0]["sha256"] = sha(self.root / "inputs/spec.md")
        put(self.root / "qa/registry.json", reg)
        self.assertIn("source changed/missing", self.run_tool("check", ok=False).stdout)
        self.record_reading(self.reading_input(reg["sources"][0]))
        self.assertIn("source changed/missing", self.run_tool("check", ok=False).stdout)
        reg = get(self.root / "qa/registry.json")
        for group in ("requirements", "acceptance", "risks"):
            reg[group][0]["source_citations"] = [self.cite(seq=2)]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        self.assertIn("Missing current independent review", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_reading_evidence_tamper_changes_digest_and_blocks_reference(self):
        reg, _ = self.fixture()
        proof = self.root / "qa/extracted.txt"
        proof.write_text("Synthetic extracted content", encoding="utf-8")
        row = self.reading_input(reg["sources"][0], evidence_refs=["qa/extracted.txt"])
        self.record_reading(row)
        reg = get(self.root / "qa/registry.json")
        for group in ("requirements", "acceptance", "risks"):
            reg[group][0]["source_citations"] = [self.cite(seq=2)]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        old_digest = self.run_tool("digest").stdout
        proof.write_text("Replaced extract", encoding="utf-8")
        self.assertNotEqual(old_digest, self.run_tool("digest").stdout)
        self.assertIn("reading evidence changed/missing", self.run_tool("check", ok=False).stdout)

    def test_reading_correction_retains_history_and_flags_old_citations(self):
        reg, _ = self.fixture()
        old = copy.deepcopy(reg["sources"][0]["readings"][0])
        self.record_reading(self.reading_input(reg["sources"][0], supersedes=1, change_reason="Correct misread operator"))
        current = get(self.root / "qa/registry.json")
        self.assertEqual(current["sources"][0]["readings"][0], old)
        self.assertIn("reading superseded", self.run_tool("check", ok=False).stdout)
        self.record_reading(self.reading_input(reg["sources"][0], supersedes=1, change_reason="Duplicate correction"), ok=False)
        self.record_reading(self.reading_input(reg["sources"][0], supersedes=9, change_reason="Unknown target"), ok=False)

    def test_reading_citations_must_match_explicit_source_links(self):
        reg, _ = self.fixture()
        reg["acceptance"][0]["source_citations"] = [self.cite("SRC-HARNESS")]
        put(self.root / "qa/registry.json", reg)
        self.assertIn("explicitly linked source", self.run_tool("check", ok=False).stdout)

    def test_reading_legacy_is_readable_without_fabricated_history(self):
        reg, case = self.fixture()
        reg["project"].pop("source_reading_policy")
        for s in reg["sources"]:
            s.pop("readings")
        for group in ("requirements", "acceptance", "risks"):
            reg[group][0].pop("source_citations")
        case["environment"].pop("source_citations")
        case["data"][0].pop("source_citations")
        put(self.root / "qa/registry.json", reg)
        put(self.root / "qa/cases/TC-001.json", case)
        before = (self.root / "qa/registry.json").read_bytes()
        digest_before = self.run_tool("digest").stdout
        self.run_tool("check")
        self.run_tool("render")
        self.run_tool("show-source")
        self.assertEqual(before, (self.root / "qa/registry.json").read_bytes())
        self.assertEqual(digest_before, self.run_tool("digest").stdout)
        self.assertIn("source-reading-v1", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_unreferenced_unread_source_does_not_block_baseline(self):
        reg, _ = self.fixture()
        p = self.root / "inputs/deferred.md"
        p.write_text("Outside selected scope", encoding="utf-8")
        reg["sources"].append({"id": "SRC-LATER", "path": "inputs/deferred.md", "sha256": sha(p),
                               "locator": "not read", "kind": "normative", "status": "unconfirmed", "readings": []})
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")

    def test_reading_html_exposes_exact_citations_and_escapes_content(self):
        reg, _ = self.fixture()
        reg["sources"][0]["readings"][0]["findings"][0]["text"] = '<img src=x onerror=alert(1)> "literal"'
        put(self.root / "qa/registry.json", reg)
        before = self.run_tool("digest").stdout
        self.run_tool("render")
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        parser = ReportParser(html)
        link = '#reading-' + 'SRC-SPEC'.encode().hex() + '-1-1'
        self.assertIn(link, parser.records["TC-001"]["links"])
        self.assertIn(link, parser.records["AC-001"]["links"])
        self.assertIn('#' + parser.records['TC-001']['anchor'], parser.records['SRC-SPEC']['links'])
        self.assertNotIn('<img src=x', html)
        self.assertIn("用途／版本／採納", html)
        self.assertIn("已讀指定範圍", html)
        self.assertTrue(all(h[1:] in parser.ids for h in parser.links if h.startswith('#')))
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertEqual(before, self.run_tool("digest").stdout)
        self.assertTrue((self.root / "qa/source-reading.md").is_file())

    def test_reading_review_pack_preserves_located_evidence_and_full_digest(self):
        reg, _ = self.fixture()
        digest_before = self.run_tool("digest").stdout.strip()
        self.run_tool("review-pack", "--id", "REV-READING")
        packet = get(self.root / "qa/review-packs/REV-READING/packet.json")
        self.assertEqual(packet["artifact_digest"], digest_before)
        self.assertEqual(packet["review_input"]["registry"]["sources"][0]["readings"], reg["sources"][0]["readings"])
        self.assertEqual(packet["source_reading_summary"][0]["status"], "scoped")
        self.assertIn("回到原文件", (self.root / "qa/review-packs/REV-READING/PROMPT.md").read_text(encoding="utf-8"))

    def test_reading_evidence_paths_and_boolean_indexes_are_rejected(self):
        reg, _ = self.fixture()
        before = (self.root / "qa/registry.json").read_bytes()
        self.record_reading(self.reading_input(reg["sources"][0], evidence_refs=["../outside.txt"]), ok=False)
        self.assertEqual(before, (self.root / "qa/registry.json").read_bytes())
        reg["acceptance"][0]["source_citations"][0]["finding_index"] = True
        put(self.root / "qa/registry.json", reg)
        self.assertIn("unknown reading/finding", self.run_tool("check", ok=False).stdout)

    def test_qa_preserves_short_answer_options_and_does_not_create_decisions(self):
        row = self.qa_pair(answer_text="  第二個\n保留原始換行與空白。  ")
        before = get(self.root / "qa/registry.json")
        self.record_pair(row)
        reg = get(self.root / "qa/registry.json")
        stored = reg["interactions"][0]
        self.assertEqual(stored["answer_text"], row["answer_text"])
        self.assertEqual(stored["options"], row["options"])
        self.assertEqual(reg["decisions"], before["decisions"])
        self.assertEqual(reg["questions"], before["questions"])
        self.assertEqual(reg["requirements"], before["requirements"])
        self.assertIsNone(stored["answered_at"])
        self.assertTrue(stored["answer_recorded_at"])
        self.assertEqual(json.loads(self.run_tool("show-qa", "--id", "QA-001").stdout), stored)
        index = self.run_tool("show-qa").stdout
        self.assertNotIn(row["answer_text"], index)
        self.assertNotIn("interpretation", index)

    def test_qa_pending_is_completed_once_without_changing_question(self):
        row = self.qa_pair(answer_status="pending", answer_text=None, answered_by=None, interpretation=None)
        self.record_pair(row)
        saved = get(self.root / "qa/registry.json")["interactions"][0]
        completed = {**saved, "answer_status": "answered", "answer_text": "第二個", "answered_by": "使用者", "interpretation": "僅維修模式"}
        self.record_pair(completed)
        actual = get(self.root / "qa/registry.json")["interactions"]
        self.assertEqual(len(actual), 1)
        self.assertEqual(actual[0]["recorded_at"], saved["recorded_at"])
        self.assertEqual(actual[0]["question_text"], saved["question_text"])
        self.assertIn("unchanged", self.record_pair(actual[0]).stdout)
        changed = {**actual[0], "answer_text": "第一個"}
        self.assertIn("cannot be overwritten", self.record_pair(changed, ok=False).stderr)
        self.assertEqual(get(self.root / "qa/registry.json")["interactions"], actual)

    def test_qa_pending_cannot_change_options_during_completion(self):
        row = self.qa_pair(answer_status="pending", answer_text=None, answered_by=None, interpretation=None)
        self.record_pair(row)
        before = (self.root / "qa/registry.json").read_bytes()
        completed = self.qa_pair(options=["只有維修模式", "所有模式"])
        self.record_pair(completed, ok=False)
        self.assertEqual((self.root / "qa/registry.json").read_bytes(), before)

    def test_qa_unknown_answer_is_kept_but_cannot_support_a_decision(self):
        reg, _ = self.fixture()
        self.record_pair(self.qa_pair(answer_text="不知道", answer_status="unknown", interpretation="仍未決定，不能推定不允許。"))
        reg = get(self.root / "qa/registry.json")
        reg["decisions"][0]["interaction_refs"] = ["QA-001"]
        put(self.root / "qa/registry.json", reg)
        self.assertIn("cannot support a confirmed decision", self.run_tool("check", ok=False).stdout)
        self.assertEqual(reg["interactions"][0]["answer_text"], "不知道")

    def test_qa_correction_retains_original_and_warns_stale_decision(self):
        self.fixture()
        self.record_pair(self.qa_pair(related_ids=["REQ-001", "RISK-001"]))
        reg = get(self.root / "qa/registry.json")
        old = copy.deepcopy(reg["interactions"][0])
        reg["decisions"][0]["interaction_refs"] = ["QA-001"]
        put(self.root / "qa/registry.json", reg)
        self.record_pair(self.qa_pair(id="QA-002", kind="correction", answer_text="更正，所有模式皆可。",
                                     interpretation="使用者更正為所有模式；受影響規則待更新。",
                                     supersedes="QA-001", change_reason="使用者更正適用模式"))
        current = get(self.root / "qa/registry.json")
        self.assertEqual(current["interactions"][0], old)
        self.assertEqual(len(current["interactions"]), 2)
        self.assertIn("superseded answer QA-001", self.run_tool("check").stdout)
        self.run_tool("render")
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        parser = ReportParser(html)
        for rid in ("QA-001", "QA-002"):
            self.assertIn("#" + parser.records[rid]["anchor"], parser.records["TC-001"]["links"])
            self.assertIn("#" + parser.records["TC-001"]["anchor"], parser.records[rid]["links"])
        self.assertIn("已由", parser.records["QA-001"]["text"])
        self.assertIn("#" + parser.records["QA-001"]["anchor"], parser.records["DEC-001"]["links"])
        self.assertIn("#" + parser.records["QA-001"]["anchor"], parser.records["REQ-001"]["links"])
        self.assertIn("#" + parser.records["QA-001"]["anchor"], parser.records["RISK-001"]["links"])

    def test_qa_missing_original_requires_label_and_never_fills_raw_fields(self):
        row = self.qa_pair(capture="summary_only", question_text=None, options=[], answer_text=None,
                           answer_status="unavailable", missing_reason="舊紀錄僅存摘要，原問答已不可見。")
        self.record_pair(row)
        self.assertIn("incomplete original Q&A", self.run_tool("check").stdout)
        saved = get(self.root / "qa/registry.json")["interactions"][0]
        self.assertIsNone(saved["question_text"])
        self.assertIsNone(saved["answer_text"])
        self.record_pair(self.qa_pair(id="QA-002", capture="summary_only"), ok=False)
        self.record_pair(self.qa_pair(id="QA-003", capture="partial", missing_reason=None), ok=False)

    def test_qa_invalid_refs_cycles_and_times_do_not_write_partial_records(self):
        self.record_pair(self.qa_pair())
        before = (self.root / "qa/registry.json").read_bytes()
        for change in ({"related_ids": ["REQ-MISSING"]}, {"question_id": "Q-MISSING"},
                       {"supersedes": "QA-002", "change_reason": "循環"},
                       {"supersedes": "QA-001", "change_reason": None},
                       {"asked_at": "2026-11-13T12:00:00"}, {"options": "第二個"}):
            with self.subTest(change=change):
                self.record_pair(self.qa_pair(id="QA-002", **change), ok=False)
                self.assertEqual((self.root / "qa/registry.json").read_bytes(), before)

    def test_qa_html_escapes_raw_content_and_keeps_all_anchors_valid(self):
        raw = '<script>alert("x")</script> & "第二個"\n```html'
        self.record_pair(self.qa_pair(question_text=raw, answer_text=raw, options=[raw]))
        self.run_tool("render")
        parser = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        self.assert_only_offline_filter_script(parser)
        self.assertIn(raw, parser.records["QA-001"]["text"])
        self.assertEqual(len(parser.ids), len(set(parser.ids)))
        self.assertTrue(all(link[1:] in parser.ids for link in parser.links if link.startswith("#")))
        markdown = (self.root / "qa/interview.md").read_text(encoding="utf-8")
        self.assertIn("Question and Answer", markdown)
        self.assertIn("````json", markdown)

    def test_qa_review_pack_keeps_both_ends_of_correction_not_unrelated_setup(self):
        self.fixture()
        self.record_pair(self.qa_pair())
        reg = get(self.root / "qa/registry.json")
        reg["decisions"][0]["interaction_refs"] = ["QA-001"]
        put(self.root / "qa/registry.json", reg)
        self.record_pair(self.qa_pair(id="QA-002", supersedes="QA-001", change_reason="改口", answer_text="第一個"))
        self.record_pair(self.qa_pair(id="QA-003", kind="setup", question_text="專案放哪裡？", options=[], answer_text="目前工作區"))
        full = self.run_tool("digest").stdout.strip()
        self.run_tool("review-pack", "--id", "REV-QA")
        packet = get(self.root / "qa/review-packs/REV-QA/packet.json")
        self.assertEqual(packet["interview_evidence_ids"], ["QA-001", "QA-002"])
        self.assertEqual([r["id"] for r in packet["review_input"]["registry"]["interactions"]], ["QA-001", "QA-002"])
        self.assertEqual(packet["artifact_digest"], full)
        self.assertEqual(len(get(self.root / "qa/registry.json")["interactions"]), 3)

    def test_qa_review_pack_filters_unselected_questions(self):
        self.fixture()
        reg = get(self.root / "qa/registry.json")
        reg["questions"] = [{"id": qid, "text": "合成問題", "status": "open", "owner": "使用者", "due_or_trigger": "後續",
                              "impact_ids": impacts, "decision_refs": []} for qid, impacts in
                             [("Q-IN", ["REQ-001"]), ("Q-OUT", [])]]
        put(self.root / "qa/registry.json", reg)
        self.record_pair(self.qa_pair(question_id="Q-IN", answer_status="unknown", answer_text="不知道", interpretation="保留缺口"))
        self.record_pair(self.qa_pair(id="QA-002", question_id="Q-OUT"))
        self.run_tool("review-pack", "--id", "REV-SCOPE")
        packet = get(self.root / "qa/review-packs/REV-SCOPE/packet.json")
        self.assertEqual(packet["interview_evidence_ids"], ["QA-001"])

    def test_qa_changes_digest_but_render_and_read_do_not(self):
        before = self.run_tool("digest").stdout.strip()
        self.record_pair(self.qa_pair())
        after = self.run_tool("digest").stdout.strip()
        self.assertNotEqual(before, after)
        self.run_tool("render")
        self.run_tool("show-qa", "--id", "QA-001")
        self.assertEqual(after, self.run_tool("digest").stdout.strip())

    def test_qa_legacy_registry_without_pairs_is_preserved(self):
        reg = get(self.root / "qa/registry.json")
        reg.pop("interactions")
        put(self.root / "qa/registry.json", reg)
        before = (self.root / "qa/registry.json").read_bytes()
        self.run_tool("check")
        self.run_tool("render")
        self.assertEqual((self.root / "qa/registry.json").read_bytes(), before)
        self.assertIn("尚未登錄成對問答", (self.root / "qa/interview.md").read_text(encoding="utf-8"))

    def test_qa_pending_answer_conflicts_with_resolved_question(self):
        self.fixture()
        reg = get(self.root / "qa/registry.json")
        reg["questions"] = [{"id": "Q-001", "text": "匯出模式？", "status": "open", "owner": "使用者", "due_or_trigger": "案例設計前", "decision_refs": []}]
        put(self.root / "qa/registry.json", reg)
        self.record_pair(self.qa_pair(question_id="Q-001", answer_status="pending", answer_text=None, answered_by=None, interpretation=None))
        reg = get(self.root / "qa/registry.json")
        reg["questions"][0].update(status="resolved", decision_refs=["DEC-001"])
        put(self.root / "qa/registry.json", reg)
        self.assertIn("conflicts with resolved question", self.run_tool("check", ok=False).stdout)

    def test_risk_requirement_gaps_warn_in_draft_and_block_scoped_baseline(self):
        reg, _ = self.fixture()
        reg["requirements"][0].pop("risk_assessment")
        put(self.root / "qa/registry.json", reg)
        self.assertIn("risk assessment unassessed", self.run_tool("check").stdout)
        self.refresh_review()
        self.assertIn("risk assessment unassessed", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.run_tool("render")
        self.assertIn("未評估", (self.root / "qa/risks.md").read_text(encoding="utf-8"))

    def test_risk_unknown_is_not_low_and_grades_need_project_definitions(self):
        reg, _ = self.fixture()
        self.run_tool("check", "--gate", "baseline")
        self.run_tool("render")
        report = (self.root / "qa/report.html").read_text(encoding="utf-8")
        self.assertIn("待評估／資料不足", report)
        reg["risks"][0]["severity"] = "P1"
        put(self.root / "qa/registry.json", reg)
        self.assertIn("severity is not a defined", self.run_tool("check", ok=False).stdout)

    def test_risk_confirmation_and_stale_requirement_version(self):
        reg, _ = self.fixture()
        assessment = reg["requirements"][0]["risk_assessment"]
        assessment["decision_refs"] = []
        put(self.root / "qa/registry.json", reg)
        self.assertIn("confirmed assessment needs", self.run_tool("check", ok=False).stdout)
        assessment["decision_refs"] = ["DEC-001"]
        reg["requirements"][0]["revision"] = 2
        put(self.root / "qa/registry.json", reg)
        self.assertIn("requirement_revision is missing or stale", self.run_tool("check").stdout)
        self.run_tool("render")
        self.assertIn("評估版本過期", (self.root / "qa/report.html").read_text(encoding="utf-8"))
        self.refresh_review()
        self.assertIn("requirement_revision is missing or stale", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_shared_risk_many_to_many_and_unselected_requirement(self):
        reg, _ = self.fixture()
        other = copy.deepcopy(reg["requirements"][0])
        other.update(id="REQ-002", text="Synthetic second consequence")
        reg["requirements"].append(other)
        unrelated = {"id": "REQ-003", "revision": 1, "text": "Outside this scope", "status": "proposed"}
        reg["requirements"].append(unrelated)
        reg["risks"][0]["requirement_ids"].append("REQ-002")
        extra = {**copy.deepcopy(reg["risks"][0]), "id": "RISK-002", "requirement_ids": ["REQ-001"],
                 "failure": "Synthetic intermittent output", "disposition": "defer", "disposition_reason": "Synthetic scope decision",
                 "residual_risk": "Intermittent behavior remains untested", "decision_refs": ["DEC-001"]}
        reg["risks"].append(extra)
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.assertIn("REQ-003: risk assessment unassessed", self.run_tool("check", "--gate", "baseline").stdout)
        self.run_tool("render")
        report = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        for req_id in ("REQ-001", "REQ-002"):
            self.assertIn('#' + report.records[req_id]['anchor'], report.records['RISK-001']['links'])
            self.assertIn('#' + report.records['RISK-001']['anchor'], report.records[req_id]['links'])
        self.assertIn('#' + report.records['RISK-002']['anchor'], report.records['REQ-001']['links'])
        self.assertTrue(all(link[1:] in report.ids for link in report.links if link.startswith('#')))

    def test_unselected_linked_risk_needs_explicit_disposition(self):
        reg, _ = self.fixture()
        reg["risks"].append({**copy.deepcopy(reg["risks"][0]), "id": "RISK-002", "failure": "Other failure"})
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.assertIn("unselected risk needs defer", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_no_identified_risk_requires_assessment_reason_and_basis(self):
        reg, case = self.fixture()
        reg["risks"] = []
        reg["scope"]["selected_risk_ids"] = []
        reg["scenarios"][0]["risk_ids"] = []
        reg["design_choices"][0]["risk_ids"] = []
        case["risk_ids"] = []
        assessment = reg["requirements"][0]["risk_assessment"]
        assessment["rationale"] = "Reviewed isolated cosmetic scope; no additional failure scenario identified"
        put(self.root / "qa/registry.json", reg)
        put(self.root / "qa/cases/TC-001.json", case)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")
        self.run_tool("render")
        self.assertIn("本次未辨識風險（不等於零風險）", (self.root / "qa/report.html").read_text(encoding="utf-8"))
        assessment["rationale"] = ""
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.assertIn("risk assessment missing rationale", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_legacy_risk_render_and_read_do_not_rewrite_history(self):
        reg, _ = self.fixture()
        reg["project"].pop("risk_policy")
        reg["project"].pop("risk_criteria")
        reg["requirements"][0].pop("risk_assessment")
        for key in ("requirement_ids", "severity", "severity_rationale", "likelihood_rationale"):
            reg["risks"][0].pop(key)
        reg["risks"][0]["likelihood"] = "unknown, no field data"
        put(self.root / "qa/registry.json", reg)
        historical = self.root / "qa/baselines/BL-OLD.json"
        historical.write_text('{"synthetic_old_risk_snapshot":true}', encoding="utf-8")
        before = (historical.read_bytes(), (self.root / "qa/registry.json").read_bytes())
        self.assertIn("Legacy risk assessment", self.run_tool("check").stdout)
        self.run_tool("render")
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        self.assertIn("未對應需求", html)
        self.assertIn("未評估", html)
        self.assertEqual(before, (historical.read_bytes(), (self.root / "qa/registry.json").read_bytes()))
        self.refresh_review()
        self.assertIn("New baseline requires project.risk_policy", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_risk_invalid_refs_missing_dimensions_and_unconfirmed_criteria(self):
        reg, _ = self.fixture()
        reg["risks"][0]["requirement_ids"] = ["REQ-MISSING"]
        put(self.root / "qa/registry.json", reg)
        self.assertIn("unknown requirements reference", self.run_tool("check", ok=False).stdout)
        reg["risks"][0]["requirement_ids"] = ["REQ-001"]
        reg["risks"][0].pop("severity")
        reg["risks"][0].pop("severity_rationale")
        reg["project"]["risk_criteria"]["status"] = "proposed"
        put(self.root / "qa/registry.json", reg)
        draft = self.run_tool("check").stdout
        self.assertIn("missing severity", draft)
        self.refresh_review()
        result = self.run_tool("check", "--gate", "baseline", ok=False).stdout
        self.assertIn("risk grading criteria not confirmed", result)
        self.assertIn("missing severity_rationale", result)

    def test_risk_change_invalidates_prior_review_and_is_in_review_pack(self):
        reg, _ = self.fixture()
        reg["risks"][0]["severity"] = "low"
        reg["risks"][0]["severity_rationale"] = "Synthetic changed consequence"
        put(self.root / "qa/registry.json", reg)
        self.assertIn("Missing current independent review", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.run_tool("review-pack", "--id", "REV-RISK")
        packet = get(self.root / "qa/review-packs/REV-RISK/packet.json")
        self.assertEqual(packet["review_input"]["registry"]["risks"][0]["severity"], "low")
        self.assertIn("risk_criteria", packet["review_input"]["registry"]["project"])

    def test_risk_observation_evidence_survives_review_without_becoming_oracle(self):
        reg, _ = self.fixture()
        path = self.root / "inputs/history.md"
        path.write_text("Synthetic incident observations, not a product promise", encoding="utf-8")
        reg["sources"].append({"id": "SRC-HISTORY", "path": "inputs/history.md", "sha256": sha(path),
                               "locator": "whole file", "kind": "observation", "status": "confirmed"})
        reg["risks"][0]["source_refs"].append("SRC-HISTORY")
        put(self.root / "qa/registry.json", reg)
        self.run_tool("review-pack", "--id", "REV-HISTORY")
        packet = get(self.root / "qa/review-packs/REV-HISTORY/packet.json")
        self.assertIn("SRC-HISTORY", packet["risk_evidence_source_ids"])
        self.assertIn("SRC-HISTORY", [s["id"] for s in packet["review_input"]["registry"]["sources"]])
        self.run_tool("render")
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        self.assertIn("風險評估線索；不是產品判準", html)
        report = ReportParser(html)
        self.assertIn('#' + report.records['TC-001']['anchor'], report.records['SRC-HISTORY']['links'])
        reg["acceptance"][0]["source_refs"] = ["SRC-HISTORY"]
        put(self.root / "qa/registry.json", reg)
        self.assertIn("not a confirmed normative source", self.run_tool("check", ok=False).stdout)

    def test_risk_orphan_and_missing_criteria_dimension_block_new_baseline(self):
        reg, _ = self.fixture()
        reg["risks"][0]["requirement_ids"] = []
        reg["project"]["risk_criteria"].pop("severity")
        put(self.root / "qa/registry.json", reg)
        self.assertIn("risk has no direct requirement_ids", self.run_tool("check").stdout)
        self.refresh_review()
        result = self.run_tool("check", "--gate", "baseline", ok=False).stdout
        self.assertIn("risk has no direct requirement_ids", result)
        self.assertIn("missing severity level definitions", result)

    def test_legacy_draft_reads_but_new_baseline_requires_design_migration(self):
        reg, case = self.fixture()
        # This historical contract predates COV and DES.
        reg["project"].pop("method_policy")
        reg.pop("design_choices")
        reg["project"].pop("design_policy")
        reg.pop("coverage_items")
        reg.pop("charters")
        case.pop("coverage_ids")
        case["steps"][0]["checks"][0].pop("coverage_ids")
        put(self.root / "qa/registry.json", reg)
        put(self.root / "qa/cases/TC-001.json", case)
        historical = self.root / "qa/baselines/BL-LEGACY.json"
        historical.write_text('{"synthetic_historical_snapshot":true}', encoding="utf-8")
        before = historical.read_bytes()
        self.assertIn("Legacy design", self.run_tool("check").stdout)
        self.run_tool("render")
        self.assertIn("舊版專案", (self.root / "qa/report.html").read_text(encoding="utf-8"))
        self.refresh_review()
        self.assertIn("New baseline requires", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.assertEqual(historical.read_bytes(), before)
        self.run_tool("start-run", "--id", "RUN-LEGACY", "--case", "TC-001", "--sut-version", "fixture1", "--environment", "lab")
        self.run_tool("check-run", "--id", "RUN-LEGACY")

    def test_project_method_reaches_baseline_report_and_portable_handoff(self):
        reg, _ = self.fixture()
        method = {"key": "project-signal-comparison", "title": "雙點訊號比對",
                  "when_to_use": "兩個已同步觀測點的狀態須一致",
                  "required_inputs": "時間基準、觀測點與可讀的狀態",
                  "deliverable": "逐事件並列兩端當次狀態", "limitations": "取樣間隔內的變化無法辨識"}
        reg["project"]["technique_catalog"] = [method]
        reg["design_choices"][0]["technique"] = method["key"]
        reg["coverage_items"][0]["technique"] = method["key"]
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")
        self.run_tool("render")
        raw = (self.root / "qa/report.html").read_text(encoding="utf-8")
        page = ReportParser(raw)
        self.assertIn(method["limitations"], raw)
        self.assertIn('<option value="project-signal-comparison">雙點訊號比對</option>', raw)
        self.assertTrue(any(target.endswith("-step-1-check-1") for target in page.records["DES-001"]["links"]))
        self.assertNotIn("的分類、方法或模型列格式待核對", raw)
        self.assertIn(method["title"], (self.root / "qa/test-design.md").read_text(encoding="utf-8"))
        self.run_tool("prepare-review", "--portable")
        packets = list((self.root / "qa/review-packs").glob("*/packet.json"))
        self.assertEqual(get(packets[0])["review_input"]["registry"]["project"]["technique_catalog"], [method])
        for bad in ([{**method, "limitations": ""}], [method, method], [{**method, "key": "state-transition"}]):
            with self.subTest(catalog=bad):
                reg["project"]["technique_catalog"] = bad
                put(self.root / "qa/registry.json", reg)
                errors = json.loads(self.run_tool("check", ok=False).stdout)["errors"]
                self.assertTrue(any("technique_catalog" in issue for issue in errors))
                self.assertTrue(any("COV-001" in issue and "technique" in issue for issue in errors))
                self.run_tool("render")
                self.assertNotIn('<option value="project-signal-comparison">',
                                 (self.root / "qa/report.html").read_text(encoding="utf-8"))

    def test_method_policy_requires_adopted_model_for_each_retained_item(self):
        reg, _ = self.fixture()
        self.assertEqual(reg["project"]["method_policy"], "design-choices-v1")
        second = {**reg["coverage_items"][0], "id": "COV-002", "description": "Evaluate while already ON"}
        reg["coverage_items"].append(second)
        put(self.root / "qa/registry.json", reg)
        report = json.loads(self.run_tool("check").stdout)
        self.assertTrue(any("COV-002" in w and "model row" in w for w in report["warnings"]))
        self.refresh_review()
        report = json.loads(self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.assertTrue(any("COV-002" in e and "model row" in e for e in report["errors"]))
        self.assertTrue(any("COV-002: retained coverage item has no selected case assertion" in e for e in report["errors"]))
        # The first transition's case, AC link and adopted method are insufficient for another transition.
        reg["design_choices"] = []
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.assertIn("no adopted design choice", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_design_choice_blocks_false_mappings_and_impossible_status_combinations(self):
        reg, _ = self.fixture()
        original = reg["design_choices"][0]
        reg["acceptance"].append({**reg["acceptance"][0], "id": "AC-OTHER"})
        original_row = original["model_rows"][0]
        for changes in ({"natures": "functional"}, {"selection": "adopt", "applicability": "unknown"},
                        {"technique": "boundary-2"}, {"ac_ids": ["AC-OTHER"]},
                        {"model_rows": [{**original_row, "coverage_ids": ["COV-ABSENT"]}]},
                        {"model_rows": [{**original_row, "expected": ""}]},
                        {"model_rows": [{**original_row, "coverage_ids": [["COV-001"]]}]},
                        {"model_rows": ["OFF to ON"]}):
            with self.subTest(changes=changes):
                reg["design_choices"] = [{**original, **changes}]
                put(self.root / "qa/registry.json", reg)
                errors = json.loads(self.run_tool("check", ok=False).stdout)["errors"]
                self.assertTrue(any("DES-001" in e for e in errors), errors)

    def test_method_legacy_check_and_render_keep_digest_and_historical_snapshot(self):
        reg, _ = self.fixture()
        reg["project"].pop("method_policy")
        reg.pop("design_choices")
        path = self.root / "qa/registry.json"
        put(path, reg)
        self.refresh_review()
        self.run_tool("baseline", "--id", "BL-OLDER", "--approval", "qa/approvals/APP-001.json")
        baseline = self.root / "qa/baselines/BL-OLDER.json"
        before = (path.read_bytes(), baseline.read_bytes(), self.run_tool("digest").stdout)
        self.assertNotIn("design_choices", get(baseline)["snapshot"]["registry"])
        self.run_tool("init")
        self.run_tool("render")
        self.run_tool("check")
        self.assertEqual((path.read_bytes(), baseline.read_bytes(), self.run_tool("digest").stdout), before)
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        self.assertIn("未分類", html)
        self.assertIn("COV-001", ReportParser(html).records["TC-001"]["text"])

    def test_unresolved_model_row_and_deferred_method_preserve_the_real_scope_decision(self):
        reg, _ = self.fixture()
        chosen = reg["design_choices"][0]
        chosen["model_rows"].append({"label": "Evaluate while already ON", "inputs": "ON; evaluate",
                                     "expected": "", "coverage_ids": []})
        reg["design_choices"].append({**chosen, "id": "DES-002", "selection": "defer", "model_rows": [],
            "reason": "Additional sequences exceed this test window", "residual_risk": "Longer sequences untested"})
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        errors = json.loads(self.run_tool("check", "--gate", "baseline", ok=False).stdout)["errors"]
        self.assertTrue(any("DES-001" in e and "question" in e for e in errors), errors)
        self.assertTrue(any("DES-002" in e and "decision" in e for e in errors), errors)
        reg["questions"] = [self.question_fixture(impact_ids=[], blocks=["baseline"])]
        chosen["model_rows"][1]["question_ids"] = ["Q-001"]
        reg["design_choices"][1]["decision_refs"] = ["DEC-001"]
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        errors = json.loads(self.run_tool("check", "--gate", "baseline", ok=False).stdout)["errors"]
        self.assertTrue(any("Q-001: unresolved blocker" in e for e in errors), errors)
        self.assertFalse(any("DES-002" in e for e in errors), errors)
        self.record_pair(self.qa_pair(question_id="Q-001", answer_status="unknown", answer_text="不知道"))
        self.run_tool("review-pack", "--id", "REV-MODEL-Q")
        self.assertEqual(get(self.root / "qa/review-packs/REV-MODEL-Q/packet.json")["interview_evidence_ids"], ["QA-001"])

    def test_design_model_is_frozen_in_portable_pack_and_invalidates_prior_review(self):
        reg, _ = self.fixture()
        original, path = self.prepared("--portable")
        packet = path / "packet.json"
        frozen = packet.read_bytes()
        self.assertEqual(get(packet)["review_input"]["registry"]["design_choices"], reg["design_choices"])
        reg["design_choices"][0]["criterion"] = "Also examine resetting the controller"
        put(self.root / "qa/registry.json", reg)
        self.assertNotEqual(self.run_tool("digest").stdout.strip(), original["artifact_digest"])
        self.assertIn("Missing current independent review", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        _, next_pack = self.prepared("--portable")
        self.assertNotEqual(path, next_pack)
        self.assertEqual(packet.read_bytes(), frozen)
        self.assertEqual(get(next_pack / "packet.json")["review_input"]["registry"]["design_choices"], reg["design_choices"])

    def test_method_model_links_only_to_assertions_that_exercise_the_row(self):
        reg, case = self.fixture()
        hostile = "OFF</script><img src=x> & <ON>"
        choice = reg["design_choices"][0]
        choice["model_rows"][0]["label"] = hostile
        choice["quality_aspects"] = [hostile]
        case["steps"].insert(0, {**case["steps"][0], "action": "Reset the controller", "checks": []})
        case["steps"][1]["n"] = 2
        put(self.root / "qa/registry.json", reg)
        put(self.root / "qa/cases/TC-001.json", case)
        self.run_tool("render")
        raw = (self.root / "qa/report.html").read_text(encoding="utf-8")
        page = ReportParser(raw)
        self.assert_only_offline_filter_script(page)
        self.assertNotIn("<img ", raw)
        model = page.records["DES-001"]
        self.assertIn(hostile, model["text"])
        self.assertIn("#" + page.records["COV-001"]["anchor"], model["links"])
        self.assertTrue(any(h.endswith("-step-2-check-1") for h in model["links"]), model["links"])
        self.assertFalse(any(h.endswith("-step-1-check-1") for h in model["links"]))
        self.assertTrue(all(h[1:] in page.ids for h in page.links if h.startswith("#")))
        self.assertEqual(len(page.ids), len(set(page.ids)))

    def test_matrix_scoped_choices_distinguish_ready_partial_missing_and_unselected(self):
        reg, case = self.fixture()
        choice = reg["design_choices"][0]
        choice["levels"] = ["unit", "integration"]
        row = choice["model_rows"][0]
        reg["coverage_items"].append({**reg["coverage_items"][0], "id": "COV-002"})
        reg["design_choices"].extend([
            {**choice, "id": "DES-002", "model_rows": [{**row, "coverage_ids": ["COV-002"]}]},
            {**choice, "id": "DES-003", "selection": "exclude", "levels": ["acceptance"], "model_rows": []},
            {**choice, "id": "DES-004", "selection": "pending", "levels": ["system"], "model_rows": []},
            {**choice, "id": "DES-005", "selection": "exclude", "levels": ["system"],
             "quality_aspects": ["unscoped quality"], "ac_ids": [], "risk_ids": [], "model_rows": []},
        ])
        # Partial at unit, no ready evidence at integration. Neither a draft in this round nor
        # ready evidence outside this round can discharge the second choice.
        for cid, status in (("TC-DRAFT", "draft"), ("TC-RETIRED", "retired"), ("TC-OTHER", "ready")):
            second = copy.deepcopy(case)
            second.update(id=cid, status=status, coverage_ids=["COV-002"])
            second["steps"][0]["checks"][0]["coverage_ids"] = ["COV-002"]
            put(self.root / f"qa/cases/{cid}.json", second)
        reg["scope"]["selected_case_ids"] += ["TC-DRAFT", "TC-RETIRED"]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("render")
        page = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        self.assertIn("coverage-matrix", page.ids)
        for level, status in (("unit", "部分待補"), ("integration", "已選待補"),
                              ("acceptance", "本輪未選"), ("system", "待取捨")):
            with self.subTest(level=level):
                self.assertIn(status, page.matrix_cells[level, "正確性"]["text"])
        partial = page.matrix_cells["unit", "正確性"]
        for rid in ("DES-001", "DES-002", "COV-001", "COV-002"):
            self.assertIn("#" + page.records[rid]["anchor"], partial["links"])
        check = "#" + page.records["TC-001"]["anchor"] + "-step-1-check-1"
        self.assertIn(check, partial["links"])
        self.assertNotIn(check, page.matrix_cells["integration", "正確性"]["links"])
        self.assertIn("1 案", partial["text"])
        outside = page.matrix_cells["system", "unscoped quality"]
        self.assertIn("本輪未選", outside["text"])
        self.assertNotIn("已選待補", outside["text"])
        self.assertIn("未登錄取捨", page.matrix_cells["unit", "unscoped quality"]["text"])
        self.assertTrue(all(h[1:] in page.ids for h in page.links if h.startswith("#")))

    def test_matrix_multiple_obligations_and_duplicate_assertions_in_one_case(self):
        reg, case = self.fixture()
        choice = reg["design_choices"][0]
        choice["levels"] = ["unit", "system-integration"]
        target = reg["coverage_items"][0]
        reg["coverage_items"].append({**target, "id": "COV-002"})
        row = choice["model_rows"][0]
        choice["model_rows"].append({**row, "coverage_ids": ["COV-002"]})
        case["level"] = "system-integration"
        case["steps"][0]["checks"].append(copy.deepcopy(case["steps"][0]["checks"][0]))
        put(self.root / "qa/cases/TC-001.json", case)
        put(self.root / "qa/registry.json", reg)
        self.run_tool("render")
        page = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        partial = page.matrix_cells["system-integration", "正確性"]
        self.assertIn("部分待補", partial["text"])
        self.assertIn("已選待補", page.matrix_cells["unit", "正確性"]["text"])
        for ai in (1, 2):
            self.assertIn("#" + page.records["TC-001"]["anchor"] + f"-step-1-check-{ai}", partial["links"])
        case["coverage_ids"].append("COV-002")
        case["steps"][0]["checks"][0]["coverage_ids"].append("COV-002")
        put(self.root / "qa/cases/TC-001.json", case)
        self.run_tool("render")
        page = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        covered = page.matrix_cells["system-integration", "正確性"]["text"]
        self.assertIn("已選有就緒案例", covered)
        self.assertIn("1 案", covered)
        self.assertNotIn("部分待補", covered)
        self.assertNotIn("PASS", covered)

    def test_matrix_shows_deferred_items_and_does_not_borrow_out_of_scope_cases(self):
        reg, case = self.fixture()
        choice = reg["design_choices"][0]
        choice["levels"] = ["unit"]
        row = choice["model_rows"][0]
        cov = reg["coverage_items"][0]
        reg["acceptance"].append({**reg["acceptance"][0], "id": "AC-OTHER"})
        reg["coverage_items"].extend([
            {**cov, "id": "COV-DEFER", "selection": "defer", "decision_refs": ["DEC-001"],
             "residual_risk": "Not evaluated in this round"},
            {**cov, "id": "COV-OTHER", "ac_ids": ["AC-OTHER"]},
        ])
        reg["design_choices"].extend([
            {**choice, "id": "DES-DEFER", "quality_aspects": ["延後面向"],
             "model_rows": [{**row, "coverage_ids": ["COV-DEFER"]}]},
            {**choice, "id": "DES-OTHER", "ac_ids": ["AC-OTHER"], "risk_ids": [],
             "quality_aspects": ["其他範圍"], "model_rows": [{**row, "coverage_ids": ["COV-OTHER"]}]},
        ])
        case["ac_ids"].append("AC-OTHER")
        case["coverage_ids"].append("COV-OTHER")
        case["steps"][0]["checks"].append({"expected": "fixture output ON", "rule_refs": ["AC-OTHER"],
                                           "coverage_ids": ["COV-OTHER"]})
        put(self.root / "qa/registry.json", reg)
        put(self.root / "qa/cases/TC-001.json", case)
        self.run_tool("render")
        page = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        for aspect, state in (("延後面向", "暫緩"), ("其他範圍", "範圍外")):
            with self.subTest(aspect=aspect):
                cell = page.matrix_cells["unit", aspect]
                self.assertIn(state, cell["text"])
                self.assertIn("0 案", cell["text"])
                self.assertNotIn("已選待補", cell["text"])
                self.assertNotIn("已選有就緒案例", cell["text"])

    def test_matrix_preserves_legacy_intent_and_escapes_quality_names(self):
        reg, _ = self.fixture()
        path = self.root / "qa/registry.json"
        hostile = 'signal "A" & <script>unknown</script>'
        reg["design_choices"][0]["quality_aspects"] = [hostile]
        put(path, reg)
        before = (path.read_bytes(), self.run_tool("digest").stdout)
        self.run_tool("render")
        self.assertEqual(before, (path.read_bytes(), self.run_tool("digest").stdout))
        raw = (self.root / "qa/report.html").read_text(encoding="utf-8")
        page = ReportParser(raw)
        self.assertIn(("", hostile), page.matrix_cells)
        self.assertIn("#" + page.records["DES-001"]["anchor"], page.matrix_cells["", hostile]["links"])
        self.assertNotIn("已選有就緒案例", page.matrix_cells["", hostile]["text"])
        self.assertIn("#" + page.records["TC-001"]["anchor"] + "-step-1-check-1",
                      page.matrix_cells["unit", hostile]["links"])
        self.assertNotIn(hostile, raw)
        self.assert_only_offline_filter_script(page)
        for hook in ("case-filter-level", "case-filter-type", "case-filter-quality", "case-filter-technique"):
            self.assertIn(hook, page.ids)

    def contract_assessment_fixture(self):
        reg, _ = self.fixture()
        reg['sources'][0]['version'] = 'Control contract v3'
        for sid, kind, name, content in [
            ('SRC-DOC', 'harness', 'generated.md', 'Generated document mirrors the control contract.'),
            ('SRC-OBS', 'observation', 'build9.log', 'B9 bench-A: received OFF after evaluate.'),
        ]:
            path = 'inputs/' + name
            (self.root / path).write_text(content, encoding='utf-8')
            src = {'id': sid, 'kind': kind, 'path': path, 'locator': 'whole file',
                   'sha256': sha(self.root / path), 'status': 'confirmed'}
            if kind == 'observation':
                src.update(observed_build='B9', observed_environment='bench-A')
            src['readings'] = [self.reading_fixture(src)]
            reg['sources'].append(src)
        row = {'id': 'CMP-01', 'clause': 'ON after evaluation', 'ac_ids': ['AC-001'], 'contract_ref': 'SRC-SPEC',
               'derived_refs': ['SRC-DOC'], 'observation_refs': ['SRC-OBS'], 'status': 'gap', 'target_build': 'B9',
               'environment': 'bench-A', 'scope_basis': 'Control contract v3 applies to B9 on bench-A.',
               'observed': 'Output read OFF after evaluate. The build and I/O target were verified.',
               'source_citations': [self.cite(sid) for sid in ('SRC-SPEC', 'SRC-DOC', 'SRC-OBS')]}
        reg['contract_assessments'] = [row]
        return reg, row

    def test_contract_assessment_report_and_frozen_requirement(self):
        reg, assessed = self.contract_assessment_fixture()
        rules = copy.deepcopy((reg['requirements'], reg['acceptance']))
        reg['contract_assessments'] += [
            {**assessed, 'id': 'CMP-02', 'status': 'blocked', 'observation_refs': [],
             'scope_basis': 'Bench was unavailable', 'observed': 'Verification could not start.',
             'source_citations': [self.cite('SRC-SPEC'), self.cite('SRC-DOC')]},
            {**assessed, 'id': 'CMP-03', 'status': 'conflict', 'observation_refs': [],
             'scope_basis': 'Two accepted clauses disagree on whether output is active low.',
             'observed': '', 'source_citations': [self.cite('SRC-SPEC'), self.cite('SRC-DOC')]},
        ]
        path = self.root / 'qa/registry.json'
        put(path, reg)
        self.run_tool('check')
        self.run_tool('start-run', '--id', 'RUN-001', '--case', 'TC-001', '--sut-version', 'B9', '--environment', 'bench-A')
        snapshot = get(self.root / 'qa/runs/RUN-001.json')
        self.run_tool('render')
        html = ReportParser((self.root / 'qa/report.html').read_text(encoding='utf-8'))
        self.assertIn('contract-assessments', html.ids)
        gap = html.records['CMP-01']
        for destination in ('SRC-SPEC', 'SRC-DOC', 'SRC-OBS', 'AC-001'):
            self.assertIn('#' + html.records[destination]['anchor'], gap['links'])
        for phrase in ('落差', 'B9', 'bench-A', 'Output read OFF'):
            self.assertIn(phrase, gap['text'])
        for rid, status in [('CMP-02', '受阻'), ('CMP-03', '衝突')]:
            self.assertIn(status, html.records[rid]['text'])
        self.assertEqual((get(path)['requirements'], get(path)['acceptance']), rules)
        # New observations may close a finding for a later build; older runs retain their own assessment.
        assessed.update(status='match', observed='The replacement build outputs ON under the same control request.',
                        target_build='B10', scope_basis='The same clause applies to B10.')
        source = next(s for s in reg['sources'] if s['id'] == 'SRC-OBS')
        source.update(id='SRC-OBS2', path='inputs/build10.log', observed_build='B10')
        (self.root / source['path']).write_text('B10 bench-A: output ON after evaluate.', encoding='utf-8')
        source['sha256'] = sha(self.root / source['path'])
        source['readings'] = [self.reading_fixture(source)]
        assessed['observation_refs'] = ['SRC-OBS2']
        assessed['source_citations'][-1] = self.cite('SRC-OBS2')
        put(path, reg)
        self.run_tool('check')
        self.run_tool('render')
        self.assertNotEqual(snapshot['artifact_digest'], self.run_tool('digest').stdout.strip())
        self.assertEqual(get(self.root / 'qa/runs/RUN-001.json'), snapshot)
        self.assertEqual(snapshot['registry_snapshot']['contract_assessments'][0]['status'], 'gap')
        page = ReportParser((self.root / 'qa/report.html').read_text(encoding='utf-8'))
        self.assertIn('B10', page.records['CMP-01']['text'])
        self.assertIn('歷史版本', page.records['RUN-001']['text'])

    def test_contract_assessment_rejects_unsupported_or_stale_claims(self):
        reg, assessed = self.contract_assessment_fixture()
        path = self.root / 'qa/registry.json'
        put(path, reg)
        self.run_tool('check')
        for status in ('match', 'gap'):
            for delta in ({'ac_ids': []}, {'ac_ids': ['AC-404']}, {'observation_refs': []},
                          {'contract_ref': 'SRC-HARNESS'}, {'target_build': 'B8'}, {'environment': 'another bench'},
                          {'source_citations': [self.cite('SRC-SPEC'), self.cite('SRC-DOC')]},
                          {'derived_refs': ['SRC-DOC', 'SRC-OBS']}):
                with self.subTest(status=status, delta=delta):
                    put(path, {**reg, 'contract_assessments': [{**assessed, 'status': status, **delta}]})
                    self.run_tool('check', ok=False)
        for target in ('acceptance', 'requirements'):
            with self.subTest(unconfirmed=target):
                altered = copy.deepcopy(reg)
                altered[target][0]['status'] = 'proposed'
                put(path, altered)
                self.run_tool('check', ok=False)
        # A new ID, filename, observation tag and reading for a copied contract do not provide independent evidence.
        original = self.root / 'inputs/spec.md'
        obs = next(s for s in reg['sources'] if s['id'] == 'SRC-OBS')
        shutil.copyfile(original, self.root / obs['path'])
        obs['sha256'] = sha(self.root / obs['path'])
        obs['readings'] = [self.reading_fixture(obs)]
        put(path, reg)
        self.run_tool('check', ok=False)

    def test_measurement_profile_and_planned_levels_validate_and_render(self):
        reg, case = self.fixture()
        choice = reg["design_choices"][0]
        profile = {"subtype": "load", "trigger": "Traffic at the specified peak",
                   "workload": "16 concurrent streams for the contractual sample window",
                   "metric": "Sum of receiver goodput in Mbit/s", "acceptance_basis": "AC-001, receiver total"}
        choice.update(technique="measurement", levels=["component-integration", "system-integration"],
                      measurement_profile=profile)
        reg["coverage_items"][0]["technique"] = "measurement"
        case["level"] = "component-integration"
        put(self.root / "qa/cases/TC-001.json", case)
        path = self.root / "qa/registry.json"
        put(path, reg)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")
        self.run_tool("render")
        page = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        for key in ("trigger", "metric", "workload", "acceptance_basis"):
            self.assertIn(profile[key], page.records["DES-001"]["text"])
        for changes in ({"levels": []}, {"levels": ["unit", "unit"]}, {"levels": ["system", ["unit"]]},
                        {"levels": ["no-such-level"]}, {"measurement_profile": {}},
                        {"measurement_profile": {**profile, "subtype": "soak-and-hope"}},
                        {"measurement_profile": {**profile, "metric": []}},
                        {"measurement_profile": {**profile, "acceptance_basis": ""}},
                        {"technique": "state-transition"}):
            with self.subTest(changes=changes):
                reg["design_choices"] = [{**choice, **changes}]
                put(path, reg)
                errors = json.loads(self.run_tool("check", ok=False).stdout)["errors"]
                self.assertTrue(any("DES-001" in e for e in errors), errors)

        reg["design_choices"] = [{**choice, "measurement_profile": {**profile, "acceptance_basis": ""}}]
        put(path, reg)
        self.run_tool("render")
        page = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        cell = page.matrix_cells["component-integration", "正確性"]
        self.assertIn("0 案", cell["text"])
        self.assertNotIn("已選有就緒案例", cell["text"])
        self.assertFalse(any("-step-" in href for href in page.records["DES-001"]["links"]))

    def test_measurement_with_unknown_acceptance_can_remain_pending(self):
        reg, _ = self.fixture()
        reg["design_choices"].append({
            **reg["design_choices"][0], "id": "DES-002", "technique": "measurement", "selection": "pending",
            "model_rows": [], "measurement_profile": {
                "subtype": "stress", "trigger": "Service may not recover after overload",
                "workload": "Apply overload then restore contractual demand", "metric": "Recovery time",
                "acceptance_basis": ""}})
        path = self.root / "qa/registry.json"
        put(path, reg)
        draft = json.loads(self.run_tool("check").stdout)
        self.assertTrue(any("DES-002" in msg and "question" in msg for msg in draft["warnings"]), draft)
        self.refresh_review()
        baseline = json.loads(self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.assertTrue(any("DES-002" in msg and "question" in msg for msg in baseline["errors"]), baseline)
        reg["questions"] = [self.question_fixture(impact_ids=[], blocks=[])]
        reg["design_choices"][-1]["question_ids"] = ["Q-001"]
        put(path, reg)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")

    def test_ac_reference_alone_cannot_satisfy_missing_coverage_item(self):
        reg, _ = self.fixture()
        reg["coverage_items"].append({**reg["coverage_items"][0], "id": "COV-002", "description": "Another selected initial state"})
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")  # An incomplete plan is editable.
        self.refresh_review()
        self.assertIn("COV-002: retained coverage item has no selected case assertion",
                      self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_claimed_item_requires_assertion_and_matching_rule(self):
        reg, case = self.fixture()
        check = case["steps"][0]["checks"][0]
        check["coverage_ids"] = []
        put(self.root / "qa/cases/TC-001.json", case)
        self.assertIn("claimed coverage item lacks an assertion", self.run_tool("check", ok=False).stdout)
        check["coverage_ids"] = ["COV-001"]
        reg["acceptance"].append({**reg["acceptance"][0], "id": "AC-002"})
        reg["coverage_items"][0]["ac_ids"] = ["AC-002"]
        put(self.root / "qa/registry.json", reg)
        put(self.root / "qa/cases/TC-001.json", case)
        self.assertIn("coverage assertion lacks its AC basis", self.run_tool("check", ok=False).stdout)

    def test_empty_or_all_deferred_coverage_cannot_pass_selected_ac(self):
        reg, case = self.fixture()
        case["coverage_ids"] = []
        case["steps"][0]["checks"][0]["coverage_ids"] = []
        put(self.root / "qa/cases/TC-001.json", case)
        for rows in ([], [{**reg["coverage_items"][0], "selection": "defer", "residual_risk": "transition untested", "decision_refs": ["DEC-001"]}]):
            with self.subTest(rows=rows):
                reg["coverage_items"] = rows
                put(self.root / "qa/registry.json", reg)
                self.refresh_review()
                self.assertIn("selected AC has no retained coverage item", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_deferred_item_needs_decision_and_residual_risk(self):
        reg, _ = self.fixture()
        deferred = {**reg["coverage_items"][0], "id": "COV-002", "selection": "defer", "reason": "outside current budget"}
        reg["coverage_items"].append(deferred)
        put(self.root / "qa/registry.json", reg)
        self.assertIn("missing residual_risk", self.run_tool("check", ok=False).stdout)
        deferred["residual_risk"] = "This initial state has no designed check"
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.assertIn("deferred coverage needs a human decision", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        deferred["decision_refs"] = ["DEC-001"]
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")

    def test_coverage_question_blocks_baseline(self):
        reg, _ = self.fixture()
        reg["questions"] = [{"id": "Q-001", "text": "Input resolution unknown", "status": "open", "owner": "unassigned",
                             "due_or_trigger": "before baseline", "impact_ids": ["COV-001"], "blocks": ["baseline"]}]
        put(self.root / "qa/registry.json", reg)
        self.assertIn("Q-001: unresolved blocker", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_shared_implicit_oracle_requires_once_recorded_human_decision(self):
        reg, case = self.fixture()
        ac = reg["acceptance"][0]
        ac["source_refs"] = []
        ac["source_citations"] = []
        ac["oracle"].update(kind="implicit", applies_when="isolated fixture evaluation", limitations="not restart or fault injection")
        ac["decision_refs"] = []
        put(self.root / "qa/registry.json", reg)
        self.assertIn("oracle needs human decision_refs", self.run_tool("check", ok=False).stdout)
        ac["decision_refs"] = ["DEC-001"]
        duplicate = copy.deepcopy(case)
        duplicate["id"] = "TC-002"
        put(self.root / "qa/cases/TC-002.json", duplicate)
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        self.assertEqual(len(get(self.root / "qa/registry.json")["decisions"]), 1)

    def derived_oracle_fixture(self):
        reg, _ = self.fixture()
        ac = reg["acceptance"][0]
        ac["oracle"].update(kind="derived", applies_when="same synthetic inputs", limitations="reference may share bugs")
        put(self.root / "qa/registry.json", reg)
        self.assertIn("missing relation", self.run_tool("check", ok=False).stdout)
        ac["oracle"]["relation"] = "selected output equals approved prior result for unchanged behavior"
        ac["oracle"]["reference_refs"] = ["SRC-REFERENCE"]
        for sid in ("SRC-REFERENCE", "SRC-OTHER"):
            filename = "inputs/" + sid + ".txt"
            (self.root / filename).write_text("synthetic observation", encoding="utf-8")
            reg["sources"].append({"id": sid, "kind": "observation", "status": "confirmed", "path": filename,
                                   "sha256": sha(self.root / filename), "locator": "whole file"})
        reg["sources"][-2]["readings"] = [self.reading_fixture(reg["sources"][-2])]
        ac["oracle"]["source_citations"] = [self.cite("SRC-REFERENCE")]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        return reg

    def test_derived_oracle_needs_relation_and_scoped_comparison_reference(self):
        self.derived_oracle_fixture()
        self.run_tool("review-pack", "--id", "REV-DERIVED")
        packet = get(self.root / "qa/review-packs/REV-DERIVED/packet.json")
        source_ids = {s["id"] for s in packet["review_input"]["registry"]["sources"]}
        self.assertIn("SRC-REFERENCE", source_ids)
        self.assertNotIn("SRC-OTHER", source_ids)
        self.assertEqual(packet["comparison_reference_ids"], ["SRC-REFERENCE"])

    def test_experience_source_is_candidate_basis_not_expected(self):
        reg, _ = self.fixture()
        reg["sources"][0]["kind"] = "experience"
        put(self.root / "qa/registry.json", reg)
        self.assertIn("not a confirmed normative source", self.run_tool("check", ok=False).stdout)
        for group in ("requirements", "acceptance"):
            reg[group][0]["source_refs"] = []  # Decision remains the rule basis.
            reg[group][0]["source_citations"] = []
        reg["scenarios"][0].update(origin="experience", source_refs=["SRC-SPEC"], source_citations=[self.cite()])
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        self.run_tool("render")
        report = ReportParser((self.root / "qa/report.html").read_text(encoding="utf-8"))
        self.assertIn("候選情境線索；不是產品判準", report.records["TC-001"]["text"])

    def test_exploration_without_oracle_is_plan_not_formal_coverage(self):
        reg, case = self.fixture()
        reg["charters"] = [self.charter()]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        case["coverage_ids"] = []
        case["steps"][0]["checks"][0]["coverage_ids"] = []
        put(self.root / "qa/cases/TC-001.json", case)
        self.refresh_review()
        self.assertIn("retained coverage item has no selected case assertion", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        reg["charters"][0]["findings"] = ["Pretended execution"]
        put(self.root / "qa/registry.json", reg)
        self.assertIn("observations belong in separate session evidence", self.run_tool("check", ok=False).stdout)

    def test_ready_exploration_needs_timebox_and_verified_operations(self):
        reg, _ = self.fixture()
        charter = self.charter()
        charter["timebox_minutes"] = 0
        charter["binding_refs"] = []
        reg["charters"] = [charter]
        put(self.root / "qa/registry.json", reg)
        errors = self.run_tool("check", ok=False).stdout
        self.assertIn("positive integer", errors)
        self.assertIn("missing binding_refs", errors)

    def test_report_coverage_and_exploration_links_do_not_claim_execution(self):
        reg, _ = self.fixture()
        reg["charters"] = [self.charter()]
        reg["coverage_items"][0]["description"] = '<img src=x onerror=alert(1)> boundary item'
        put(self.root / "qa/registry.json", reg)
        original = self.run_tool("digest").stdout
        self.run_tool("render")
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        report = ReportParser(html)
        self.assertNotIn("<img ", html)
        for a, b in (("COV-001", "TC-001"), ("COV-001", "AC-001"), ("EXP-001", "SRC-HARNESS")):
            self.assertIn("#" + report.records[b]["anchor"], report.records[a]["links"])
            self.assertIn("#" + report.records[a]["anchor"], report.records[b]["links"])
        self.assertTrue(all(h[1:] in report.ids for h in report.links if h.startswith("#")))
        self.assertEqual(len(report.ids), len(set(report.ids)))
        self.assertIn("不是實際執行覆蓋率", html)
        self.assertIn("探索任務設計（非執行結果）", html)
        self.assertEqual(original, self.run_tool("digest").stdout)
        self.assertIn("| COV | Coverage |", (self.root / "qa/test-design.md").read_text(encoding="utf-8"))

    def test_coverage_change_invalidates_review_and_approval(self):
        reg, _ = self.fixture()
        reg["coverage_items"][0]["description"] += "; refined initial state"
        put(self.root / "qa/registry.json", reg)
        self.assertIn("Missing current independent review", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_unverified_comparison_artifact_is_not_confirmed_oracle(self):
        reg, _ = self.fixture()
        oracle = reg["acceptance"][0]["oracle"]
        oracle.update(kind="derived", relation="same output for unchanged inputs", applies_when="fixture only",
                      limitations="not absolute correctness", reference_refs=["SRC-HARNESS"])
        reg["sources"][1]["status"] = "unconfirmed"
        put(self.root / "qa/registry.json", reg)
        self.assertIn("comparison reference must be a confirmed artifact", self.run_tool("check", ok=False).stdout)

    def test_unknown_coverage_references_are_rejected(self):
        _, case = self.fixture()
        case["coverage_ids"] = ["COV-MISSING"]
        case["steps"][0]["checks"][0]["coverage_ids"] = ["COV-MISSING"]
        put(self.root / "qa/cases/TC-001.json", case)
        self.assertIn("unknown coverage_items reference", self.run_tool("check", ok=False).stdout)

    def test_teaching_fixture_runs_boundary_cases_and_preserves_old_evidence(self):
        demo = TOOL.with_name("demo_counter.py")
        for count, expected in ((48, False), (49, False), (50, True), (51, True)):
            with self.subTest(count=count):
                record = self.root / ("demo-" + str(count) + ".json")
                args = [sys.executable, str(demo), "--count", str(count), "--record", str(record)]
                result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(result.returncode, 0, result.stderr)
                observed = get(record)
                self.assertIs(observed["alarm"], expected)
                self.assertEqual(observed["count"], count)
                self.assertTrue(observed["demo"])
                before = record.read_bytes()
                again = subprocess.run(args, capture_output=True)
                self.assertNotEqual(again.returncode, 0)
                self.assertEqual(record.read_bytes(), before)

    def test_init_idempotent_and_no_remote(self):
        session = self.root / "qa/session.md"
        session.write_text("Keep my decisions", encoding="utf-8")
        self.run_tool("init")
        self.assertEqual(session.read_text(encoding="utf-8"), "Keep my decisions")
        self.assertEqual(self.git("remote"), "")
        self.run_tool("check")
        self.run_tool("check", "--gate", "baseline", ok=False)

    def test_proposed_requirement_allows_null_confirmation(self):
        reg = get(self.root / "qa/registry.json")
        reg["requirements"] = [{"id": "REQ-001", "text": "Draft, not yet confirmed", "revision": 1,
                                "status": "proposed", "source_refs": [], "decision_refs": [], "confirmation": None}]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        self.run_tool("digest")

    def test_render_explains_ids_without_changing_records(self):
        self.fixture()
        design_digest = self.run_tool("digest").stdout
        before = {p: p.read_bytes() for p in (self.root / "qa/registry.json", self.root / "qa/cases/TC-001.json")}
        self.run_tool("render")
        spec = (self.root / "qa/spec.md").read_text(encoding="utf-8")
        cases = (self.root / "qa/test-cases.md").read_text(encoding="utf-8")
        trace = (self.root / "qa/traceability.md").read_text(encoding="utf-8")
        self.assertIn("| REQ | Requirement | 需求 |", spec)
        self.assertIn("| TC | Test Case | 測試案例 |", cases)
        self.assertIn("| AC | Acceptance Criterion | 驗收條件 |", trace)
        for content in (spec, cases, trace):
            self.assertIn("不代表優先度、版本、確認狀態或測試結果", content)
        self.assertLess(spec.index("## 編號說明"), spec.index("REQ-001"))
        self.assertTrue((self.root / "qa/id-glossary.md").is_file())
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual(design_digest, self.run_tool("digest").stdout)
        self.assertTrue((self.root / "qa/report.html").is_file())

    def test_html_bidirectional_and_transitive_sources(self):
        reg, case = self.fixture()
        # The case's AC has no direct source; its parent requirement supplies it.
        reg['acceptance'][0]['source_refs'] = []
        (self.root / 'inputs/unused.md').write_text('Not used by any case')
        reg['sources'].append({'id': 'SRC-UNUSED', 'path': 'inputs/unused.md',
                               'sha256': sha(self.root / 'inputs/unused.md'), 'kind': 'observation',
                               'status': 'unconfirmed', 'locator': 'whole file'})
        put(self.root / 'qa/registry.json', reg)
        self.run_tool('render')
        report = ReportParser((self.root / 'qa/report.html').read_text(encoding="utf-8"))
        tc = report.records['TC-001']
        for sid in ('SRC-SPEC', 'SRC-HARNESS'):
            src = report.records[sid]
            self.assertIn('#' + src['anchor'], tc['links'])
            self.assertIn('#' + tc['anchor'], src['links'])
        self.assertNotIn('#' + report.records['SRC-UNUSED']['anchor'], tc['links'])
        self.assertIn('目前沒有案例引用', report.records['SRC-UNUSED']['text'])
        self.assertIn('#' + report.records['REQ-001']['anchor'], tc['links'])
        self.assertIn('預期結果依據：步驟 1', tc['text'])
        self.assertIn('操作／觀測依據', tc['text'])
        for field in ('reset fixture to OFF', 'evaluate once', 'on return', 'output ON', 'close fixture'):
            self.assertIn(field, tc['text'])
        self.assertEqual(len(report.ids), len(set(report.ids)))
        self.assertTrue(all(href[1:] in report.ids for href in report.links if href.startswith('#')))

    def test_html_missing_changed_and_unconfirmed_references(self):
        reg, case = self.fixture()
        reg['acceptance'][0]['source_refs'].append('SRC-MISSING')
        reg['requirements'][0]['status'] = 'proposed'
        reg['sources'][0]['status'] = 'unconfirmed'
        (self.root / 'inputs/spec.md').write_text('A different revision')
        (self.root / 'inputs/harness.md').unlink()
        case['ac_ids'].append('AC-MISSING')
        put(self.root / 'qa/registry.json', reg)
        put(self.root / 'qa/cases/TC-001.json', case)
        self.run_tool('render')
        report = ReportParser((self.root / 'qa/report.html').read_text(encoding="utf-8"))
        self.assertIn('來源已變更', report.records['SRC-SPEC']['text'])
        self.assertIn('unconfirmed', report.records['SRC-SPEC']['text'])
        self.assertIn('來源檔案不可用', report.records['SRC-HARNESS']['text'])
        self.assertIn('SRC-MISSING（未登錄）', report.records['TC-001']['text'])
        self.assertIn('AC-MISSING（未登錄）', report.records['TC-001']['text'])
        self.assertIn('proposed', report.records['REQ-001']['text'])
        self.assertTrue(all(href[1:] in report.ids for href in report.links if href.startswith('#')))

    def test_html_escapes_content_and_restricts_file_links(self):
        reg, case = self.fixture()
        hostile = '<script>alert("test")</script><img src=x onerror=alert(1)>'
        reg['project']['name'] = hostile
        reg['sources'][0]['excerpt'] = hostile
        reg['sources'][1]['path'] = '../outside.md'
        case['title'] = hostile
        # Exercise URL-reserved characters with a filename valid on Windows too.
        filenames = [('inputs/規格 #1% &.md',
                      '../inputs/%E8%A6%8F%E6%A0%BC%20%231%25%20%26.md')]
        if os.name != 'nt':
            # '?' is a legal POSIX filename character but reserved on Windows.
            filenames.append(('inputs/規格 #1?.md',
                              '../inputs/%E8%A6%8F%E6%A0%BC%20%231%3F.md'))
        for filename, expected_href in filenames:
            with self.subTest(filename=filename):
                (self.root / filename).write_text('Text', encoding='utf-8')
                reg['sources'][0]['path'] = filename
                put(self.root / 'qa/registry.json', reg)
                put(self.root / 'qa/cases/TC-001.json', case)
                self.run_tool('render')
                html = (self.root / 'qa/report.html').read_text(encoding='utf-8')
                report = ReportParser(html)
                self.assertNotIn('<script>', html)
                self.assertNotIn('<img ', html)
                self.assert_only_offline_filter_script(report)
                self.assertIn(hostile, report.records['TC-001']['text'])
                # Filename characters must not become URL fragments or queries.
                hrefs = [x for x in report.links if unquote(x) == '../' + filename]
                self.assertTrue(hrefs, filename)
                for href in hrefs:
                    self.assertEqual(href, expected_href)
                    parsed = urlsplit(href)
                    self.assertEqual((parsed.query, parsed.fragment), ('', ''))
                    self.assertTrue((self.root / 'qa' / unquote(parsed.path)).is_file())
                self.assertNotIn('../../outside.md', report.links)
                self.assertIn('路徑不安全', report.records['SRC-HARNESS']['text'])
                self.assertTrue(all(not x.startswith(('https:', 'http:', 'javascript:', 'file:')) for x in report.links))

    def test_html_empty_project_and_custom_glossary(self):
        html = (self.root / 'qa/report.html').read_text(encoding="utf-8")
        self.assertIn('尚未登錄來源', html)
        self.assertIn('尚未建立測試案例', html)
        reg = get(self.root / 'qa/registry.json')
        reg['project']['id_glossary'] = {'SRC': {'english': None},
                                       'BIZ': {'english': 'Business Rule', 'meaning': '業務規則', 'purpose': '追蹤規則'}}
        put(self.root / 'qa/registry.json', reg)
        self.run_tool('render')
        html = (self.root / 'qa/report.html').read_text(encoding="utf-8")
        glossary = html.split('<section id="glossary">', 1)[1].split('</section>', 1)[0]
        self.assertNotIn('<details', glossary)
        self.assertIn('<td>SRC</td><td>待確認</td>', glossary)
        self.assertIn('<td>BIZ</td><td>Business Rule</td><td>業務規則</td><td>追蹤規則</td>', glossary)
        self.assertIn('<td>REQ</td><td>Requirement</td><td>需求</td>', glossary)
        self.assertIn('<td>AC</td><td>Acceptance Criterion</td>', glossary)
        self.assertIn('href="#glossary"', html.split('</header>', 1)[0])

    def test_render_uses_project_definitions_and_marks_unknown_ids(self):
        reg, _ = self.fixture()
        reg["requirements"] += [{**reg["requirements"][0], "id": rid} for rid in ("BIZ-007", "LEGACY-09")]
        reg["project"]["id_glossary"] = {
            "BIZ": {"english": "Business Rule", "meaning": "業務規則", "purpose": "追蹤業務規則", "basis": "synthetic fixture"},
            "REQ": {"english": None, "meaning": None, "purpose": None},
        }
        put(self.root / "qa/registry.json", reg)
        self.run_tool("render")
        spec = (self.root / "qa/spec.md").read_text(encoding="utf-8")
        self.assertIn("| BIZ | Business Rule | 業務規則 |", spec)
        self.assertIn("| LEGACY | 待確認 | 待確認 |", spec)
        self.assertIn("| REQ | 待確認 | 待確認 |", spec)
        self.assertNotIn("| REQ | Requirement |", spec)
        self.assertIn("LEGACY-09", spec)
        self.assertNotIn("LEGACY-009", spec)

    def test_inventory_change_and_private_exclusions(self):
        (self.root / "inputs").mkdir()
        (self.root / "inputs/a.md").write_text("one")
        (self.root / ".env").write_text("SECRET=not-for-history")
        self.run_tool("inventory")
        (self.root / "inputs/a.md").write_text("two")
        report = json.loads(self.run_tool("inventory").stdout)
        self.assertEqual(report["changed"], ["inputs/a.md"])
        self.run_tool("checkpoint", "-m", "initial", "--include", "inputs")
        self.assertNotIn(".env", self.git("ls-files"))
        self.assertIn("inputs/a.md", self.git("ls-files"))

    def test_checkpoint_preserves_staged_work(self):
        (self.root / "mine.txt").write_text("user staging")
        self.git("add", "mine.txt")
        before = self.git("diff", "--cached")
        self.run_tool("checkpoint", "-m", "must not mix", ok=False)
        self.assertEqual(self.git("diff", "--cached"), before)

    def test_checkpoint_includes_registered_reading_evidence_outside_qa(self):
        reg, _ = self.fixture()
        proof = self.root / "extracts" / "規格 #1 excerpt.md"
        proof.parent.mkdir()
        proof.write_text("Synthetic located extract", encoding="utf-8")
        unrelated = self.root / "extracts" / "unrelated.md"
        unrelated.write_text("Must remain untracked", encoding="utf-8")
        self.record_reading(self.reading_input(reg["sources"][0], evidence_refs=[proof.relative_to(self.root).as_posix()]))
        self.run_tool("checkpoint", "-m", "Keep registered source evidence")
        tracked = self.git("-c", "core.quotePath=false", "ls-files")
        self.assertIn(proof.relative_to(self.root).as_posix(), tracked)
        self.assertNotIn("extracts/unrelated.md", tracked)

    def test_parent_repository_needs_explicit_standalone(self):
        child = self.root / "child"
        child.mkdir()
        self.run_tool("init", root=child, ok=False)
        self.assertFalse((child / "qa").exists())
        self.run_tool("init", "--standalone", root=child)
        self.assertTrue((child / ".git").exists())

    def test_baseline_success_immutable_and_tag(self):
        self.fixture()
        self.run_tool("check", "--gate", "baseline")
        self.run_tool("baseline", "--id", "BL-001", "--approval", "qa/approvals/APP-001.json")
        previous = (self.root / "qa/baselines/BL-001.json").read_bytes()
        self.run_tool("baseline", "--id", "BL-001", "--approval", "qa/approvals/APP-001.json", ok=False)
        self.assertEqual((self.root / "qa/baselines/BL-001.json").read_bytes(), previous)
        self.run_tool("checkpoint", "-m", "baseline", "--tag", "qa-baseline-BL-001")
        self.assertIn("inputs/spec.md", self.git("ls-files"))
        self.assertEqual(self.git("tag").strip(), "qa-baseline-BL-001")
        self.run_tool("checkpoint", "-m", "duplicate tag", "--tag", "qa-baseline-BL-001", ok=False)

    def test_unconfirmed_expected_and_claimed_coverage_rejected(self):
        reg, case = self.fixture()
        reg["acceptance"][0]["status"] = "proposed"
        put(self.root / "qa/registry.json", reg)
        self.assertIn("unconfirmed", self.run_tool("check", ok=False).stdout)
        reg["acceptance"][0]["status"] = "confirmed"
        put(self.root / "qa/registry.json", reg)
        case["steps"][0]["checks"] = []
        put(self.root / "qa/cases/TC-001.json", case)
        self.assertIn("no product assertion", self.run_tool("check", ok=False).stdout)

    def test_stale_sources_decisions_and_review_rejected(self):
        self.fixture()
        source = self.root / "inputs/spec.md"
        original = source.read_bytes()
        source.write_text("Changed normative rule")
        self.assertIn("Sources changed", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        source.write_bytes(original)
        (self.root / "qa/decisions/DEC-001.md").write_text("Changed synthetic approval")
        self.assertIn("Missing current", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_same_session_and_unselected_scope_gap(self):
        reg, _ = self.fixture()
        path = self.root / "qa/reviews/REV-001.json"
        review = get(path)
        review["independence"] = "same-session"
        put(path, review)
        self.assertIn("Missing current", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        reg["scope"]["selected_case_ids"] = []
        put(self.root / "qa/registry.json", reg)
        self.assertIn("no retained case", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_requirement_level_question_blocks_selected_cases(self):
        reg, _ = self.fixture()
        reg["questions"] = [{"id": "Q-001", "text": "Conflicting requirement authority", "status": "open", "owner": "unassigned",
                             "due_or_trigger": "before baseline", "impact_ids": ["REQ-001"], "blocks": ["baseline"], "decision_refs": []}]
        put(self.root / "qa/registry.json", reg)
        self.assertIn("Q-001: unresolved blocker", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_stale_approval_does_not_create_baseline(self):
        self.fixture()
        path = self.root / "qa/approvals/APP-001.json"
        approval = get(path)
        approval["artifact_digest"] = "previous-content"
        put(path, approval)
        result = self.run_tool("baseline", "--id", "BL-001", "--approval", "qa/approvals/APP-001.json", ok=False)
        self.assertIn("stale", result.stderr)
        self.assertFalse((self.root / "qa/baselines/BL-001.json").exists())

    def test_review_packet_and_render_dont_claim_execution(self):
        self.fixture()
        self.run_tool("review-pack", "--id", "REV-001")
        self.run_tool("review-pack", "--id", "REV-001", ok=False)
        self.run_tool("render")
        self.assertIn("不是執行報告", (self.root / "qa/test-cases.md").read_text(encoding="utf-8"))

    def test_review_handoff_preserves_design_and_question_budget(self):
        self.fixture()
        session = self.root / "qa/session.md"
        session.write_text("Synthetic session: default budget 10; asked 5; active.\n", encoding="utf-8")
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*")
                  if p.is_file() and ".git" not in p.relative_to(self.root).parts}
        original_digest = self.run_tool("digest").stdout.strip()
        self.run_tool("review-pack", "--id", "REV-HANDOFF")
        packet = get(self.root / "qa/review-packs/REV-HANDOFF/packet.json")
        self.assertEqual(packet["handoff"]["protocol_version"], 2)
        self.assertEqual(packet["handoff"]["target_skill"], "genai-test-review")
        self.assertEqual(packet["artifact_digest"], original_digest)
        self.assertEqual(self.run_tool("digest").stdout.strip(), original_digest)
        self.assertEqual(packet["review_input"]["cases"]["TC-001"], get(self.root / "qa/cases/TC-001.json"))
        for relative, content in before.items():
            self.assertEqual((self.root / relative).read_bytes(), content, str(relative))

    def prepared(self, *args):
        result = json.loads(self.run_tool("prepare-review", *args).stdout)
        return result, Path(result["pack_absolute_path"])

    def test_prepare_review_delivers_real_paths_without_changing_design(self):
        self.fixture()
        session = self.root / "qa/session.md"
        session.write_text("asked 5; awaiting continue choice", encoding="utf-8")
        before = self.run_tool("digest").stdout
        result, pack = self.prepared()
        self.assertEqual(result["pack_id"], "REV-002")  # Existing result already uses REV-001.
        self.assertTrue(Path(result["handoff_path"]).is_file())
        project_path, prompt_path = handoff_paths((pack / "HANDOFF.md").read_text(encoding="utf-8"))
        self.assertEqual(project_path, str(self.root.resolve()))
        self.assertEqual(prompt_path, str(pack / "PROMPT.md"))
        self.assertTrue(Path(project_path).is_dir())
        self.assertTrue(Path(prompt_path).is_file())
        self.assertEqual(get(self.root / "qa/review-handoff.json"), result)
        self.assertEqual(session.read_text(encoding="utf-8"), "asked 5; awaiting continue choice")
        self.assertEqual(self.run_tool("digest").stdout, before)
        template = get(pack / "REVIEW_TEMPLATE.json")
        self.assertEqual(template["rounds"], [])
        self.assertIsNone(template["independence"])
        self.assertIsNone(template["reviewer"])

    def test_prepare_review_reuses_verified_pack_and_preserves_old_versions(self):
        _, case = self.fixture()
        first, pack = self.prepared("--portable")
        frozen = {p.relative_to(pack): p.read_bytes() for p in pack.rglob("*") if p.is_file()}
        again, _ = self.prepared("--portable")
        self.assertTrue(again["reused"])
        self.assertEqual(again["pack_id"], first["pack_id"])
        case["title"] = "Updated design"
        put(self.root / "qa/cases/TC-001.json", case)
        changed, _ = self.prepared("--portable")
        self.assertNotEqual(changed["pack_id"], first["pack_id"])
        self.assertFalse(changed["reused"])
        for rel, data in frozen.items():
            self.assertEqual((pack / rel).read_bytes(), data)
        self.run_tool("check-review-pack", "--project", str(self.root), root=pack, ok=False)

    def test_review_focus_is_frozen_and_resolver_rejects_outdated_focus(self):
        self.fixture()
        focus = self.root / "qa/review-focus.md"
        focus.write_text("請查時間界線與等號。\n另查硬體觀測點。", encoding="utf-8")
        first, pack = self.prepared()
        self.assertEqual(get(pack / "packet.json")["review_focus"], focus.read_text(encoding="utf-8"))
        focus.write_text("新增重點：斷電恢復", encoding="utf-8")
        resolved = json.loads(self.run_tool("resolve-review").stdout)
        self.assertEqual(resolved["input_mode"], "direct-project")
        self.assertEqual(resolved["review_focus"], focus.read_text(encoding="utf-8"))
        second, _ = self.prepared()
        self.assertEqual(first["artifact_digest"], second["artifact_digest"])
        self.assertNotEqual(first["pack_id"], second["pack_id"])
        self.assertEqual(json.loads(self.run_tool("resolve-review").stdout)["pack_id"], second["pack_id"])

    def test_missing_prompt_is_not_silently_repaired_in_historical_pack(self):
        self.fixture()
        first, pack = self.prepared()
        (pack / "PROMPT.md").unlink()
        self.run_tool("check-review-pack", "--project", str(self.root), root=pack, ok=False)
        second, _ = self.prepared()
        self.assertNotEqual(first["pack_id"], second["pack_id"])
        self.assertFalse((pack / "PROMPT.md").exists())

    def test_portable_pack_verifies_after_move_without_original_project_or_skill(self):
        self.fixture()
        result, pack = self.prepared("--portable")
        moved = Path(self.temp.name) / "另一模型"
        with zipfile.ZipFile(result["archive_path"]) as archive:
            archive.extractall(moved)
        shutil.rmtree(self.root)
        p = subprocess.run([sys.executable, str(moved / "verify_pack.py"), "check-review-pack", str(moved)],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(json.loads(p.stdout)["artifact_digest"], result["artifact_digest"])
        manifest = get(moved / "manifest.json")
        for row in manifest["inputs"]:
            self.assertEqual(sha(moved / row["bundle_path"]), row["expected_sha256"])
        guide = (moved / "REVIEW_GUIDE.md").read_text(encoding="utf-8")
        self.assertIn("規格追溯", guide)
        for required in ("假想缺陷與斷言辨識力", "具體斷言", "無法評估", "隔離副本", "誤報"):
            self.assertIn(required, guide)

    def test_portable_manifest_and_copied_sources_are_verified(self):
        self.fixture()
        _, pack = self.prepared("--portable")
        manifest = get(pack / "manifest.json")
        payload = pack / manifest["inputs"][0]["bundle_path"]
        payload.write_text("replaced source", encoding="utf-8")
        result = self.run_tool("check-review-pack", root=pack, ok=False)
        self.assertIn("Package file missing/changed", result.stdout)

    def test_manifest_cannot_omit_dependency_or_relabel_changed_source(self):
        self.fixture()
        _, pack = self.prepared("--portable")
        original = get(pack / "manifest.json")
        missing = copy.deepcopy(original)
        missing["inputs"].pop()
        put(pack / "manifest.json", missing)
        self.assertIn("does not cover", self.run_tool("check-review-pack", root=pack, ok=False).stdout)
        wrong = copy.deepcopy(original)
        wrong["inputs"][0]["actual_sha256"] = "0" * 64
        put(pack / "manifest.json", wrong)
        self.assertIn("Inconsistent", self.run_tool("check-review-pack", root=pack, ok=False).stdout)

    def test_source_changes_invalidate_reference_and_current_portable_pack(self):
        self.fixture()
        first, pack = self.prepared("--portable")
        (self.root / "inputs/spec.md").write_text("Updated raw content without adoption", encoding="utf-8")
        self.assertIn("Project input changed", self.run_tool("check-review-pack", "--project", str(self.root), root=pack, ok=False).stdout)
        self.run_tool("check-review-pack", root=pack)  # Frozen copy itself remains intact.
        frozen = json.loads(self.run_tool("resolve-review", "--pack", first["pack_id"]).stdout)
        self.assertEqual(frozen["version_check"], "supplied-snapshot")
        self.assertTrue(any("not independently recomputed" in x for x in frozen["limitations"]))
        second, newer = self.prepared("--portable")
        self.assertNotEqual(first["pack_id"], second["pack_id"])
        self.assertEqual(second["status"], "verified-with-gaps")
        self.assertEqual(get(newer / "manifest.json")["inputs"][0]["status"], "changed")

    def test_missing_source_is_explicit_gap_not_fake_copy(self):
        self.fixture()
        (self.root / "inputs/spec.md").unlink()
        result, pack = self.prepared("--portable")
        self.assertEqual(result["status"], "verified-with-gaps")
        row = get(pack / "manifest.json")["inputs"][0]
        self.assertEqual(row["status"], "missing")
        self.assertIsNone(row["bundle_path"])
        self.assertIn("inputs/spec.md: missing", result["limitations"])

    def test_reference_pack_requires_project_even_when_files_exist_nearby(self):
        self.fixture()
        _, pack = self.prepared()
        self.assertIn("requires --project", self.run_tool("check-review-pack", root=pack, ok=False).stdout)
        self.run_tool("check-review-pack", "--project", str(self.root), root=pack)

    def test_resolve_no_pack_is_read_only_direct_project(self):
        self.fixture()
        shutil.rmtree(self.root / "qa/review-packs")
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = json.loads(self.run_tool("resolve-review").stdout)
        self.assertEqual(result["input_mode"], "direct-project")
        self.assertIsNone(result["review_pack_id"])
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_explicit_missing_or_historical_target_cannot_fall_back_to_current(self):
        self.fixture()
        self.run_tool("resolve-review", "--pack", "REV-MISSING", ok=False)
        result = self.run_tool("resolve-review", "--artifact-digest", "0" * 64, ok=False)
        self.assertIn("do not substitute", result.stderr)
        self.assertNotIn('"input_mode": "direct-project"', result.stdout)

    def test_explicit_portable_historical_version_uses_frozen_sources(self):
        reg, _ = self.fixture()
        first, pack = self.prepared("--portable")
        (self.root / "inputs/spec.md").write_text("new adopted specification", encoding="utf-8")
        reg["sources"][0]["sha256"] = sha(self.root / "inputs/spec.md")
        put(self.root / "qa/registry.json", reg)
        default = json.loads(self.run_tool("resolve-review").stdout)
        self.assertEqual(default["input_mode"], "direct-project")
        historical = json.loads(self.run_tool("resolve-review", "--pack", first["pack_id"]).stdout)
        self.assertEqual(historical["artifact_digest"], first["artifact_digest"])
        self.assertEqual(Path(historical["pack_path"]), pack)
        self.assertEqual(json.loads(self.run_tool("resolve-review", "--artifact-digest", first["artifact_digest"]).stdout)["pack_id"], first["pack_id"])

    def test_old_unverified_pack_is_preserved_with_direct_fallback(self):
        self.fixture()
        old = self.root / "qa/review-packs/REV-002"
        put(old / "packet.json", {"artifact_digest": self.run_tool("digest").stdout.strip(), "handoff": {"protocol_version": 1}})
        self.assertEqual(json.loads(self.run_tool("resolve-review").stdout)["input_mode"], "direct-project")
        result, _ = self.prepared()
        self.assertEqual(result["pack_id"], "REV-003")
        self.assertFalse((old / "manifest.json").exists())

    def test_corrupt_zip_is_preserved_and_prepare_allocates_new_pack(self):
        self.fixture()
        first, _ = self.prepared("--portable")
        archive = Path(first["archive_path"])
        archive.write_bytes(b"invalid zip")
        second, _ = self.prepared("--portable")
        self.assertNotEqual(first["pack_id"], second["pack_id"])
        self.assertEqual(archive.read_bytes(), b"invalid zip")

    def test_private_source_is_not_copied_and_payload_names_are_portable(self):
        reg, _ = self.fixture()
        source = self.root / "inputs/規格 #1 中文.md"
        source.write_text("Synthetic additional reference", encoding="utf-8")
        private = self.root / "inputs/credentials.json"
        private.write_text("Synthetic secret placeholder", encoding="utf-8")
        for sid, p in (("SRC-NAME", source), ("SRC-PRIVATE", private)):
            reg["sources"].append({"id": sid, "path": p.relative_to(self.root).as_posix(), "sha256": sha(p), "kind": "normative", "status": "unconfirmed"})
        put(self.root / "qa/registry.json", reg)
        result, pack = self.prepared("--portable")
        rows = get(pack / "manifest.json")["inputs"]
        secret = next(r for r in rows if r.get("source_id") == "SRC-PRIVATE")
        self.assertEqual(secret["status"], "excluded")
        self.assertIsNone(secret["bundle_path"])
        name = next(r for r in rows if r.get("source_id") == "SRC-NAME")
        self.assertTrue(name["bundle_path"].isascii())
        self.assertEqual((pack / name["bundle_path"]).read_bytes(), source.read_bytes())
        with zipfile.ZipFile(result["archive_path"]) as archive:
            self.assertNotIn(private.read_bytes(), [archive.read(n) for n in archive.namelist()])

    def test_pack_paths_reject_traversal_and_preserve_external_file(self):
        self.fixture()
        _, pack = self.prepared("--portable")
        external = Path(self.temp.name) / "external.txt"
        external.write_text("keep", encoding="utf-8")
        manifest = get(pack / "manifest.json")
        manifest["files"].append({"path": "../../external.txt", "sha256": sha(external)})
        put(pack / "manifest.json", manifest)
        self.assertIn("traversal", self.run_tool("check-review-pack", root=pack, ok=False).stdout)
        self.assertEqual(external.read_text(encoding="utf-8"), "keep")

    def test_returned_review_cannot_approve_findings_or_follow_changed_design(self):
        _, case = self.fixture()
        self.run_tool("review-pack", "--id", "REV-HANDOFF")
        packet = get(self.root / "qa/review-packs/REV-HANDOFF/packet.json")
        # Synthetic returned review, not a real independent or product review.
        returned = {"id": "REV-RETURNED", "artifact_digest": packet["artifact_digest"],
                    "reviewer": "synthetic-reviewer", "session": "synthetic-fresh-session",
                    "at": "2026-11-12T00:00:00Z", "independence": "fresh-session",
                    "rounds": ["traceability", "executable", "coverage", "consistency"],
                    "findings": [{"id": "F-001", "round": "executable", "case_ids": ["TC-001"],
                                  "rule_refs": ["AC-001"], "issue": "Synthetic observation gap",
                                  "evidence": "Synthetic fixture step 1", "proposal": "Design owner to resolve",
                                  "status": "open", "disposition": None}]}
        path = self.root / "qa/reviews/REV-RETURNED.json"
        put(path, returned)
        self.assertEqual(self.run_tool("digest").stdout.strip(), packet["artifact_digest"])
        self.assertIn("F-001: unresolved finding", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        case["title"] = "Revised synthetic design"
        put(self.root / "qa/cases/TC-001.json", case)
        self.assertNotEqual(self.run_tool("digest").stdout.strip(), packet["artifact_digest"])
        self.assertIn("Missing current independent review rounds", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.assertEqual(get(path), returned)
        self.assertEqual(get(self.root / "qa/review-packs/REV-HANDOFF/packet.json"), packet)

    def test_run_no_fake_pass_or_changed_evidence(self):
        self.fixture()
        self.run_tool("start-run", "--id", "RUN-001", "--case", "TC-001", "--sut-version", "build1", "--environment", "lab1")
        path = self.root / "qa/runs/RUN-001.json"
        run = get(path)
        self.assertEqual(run["status"], "NOT_RUN")
        self.run_tool("check-run", "--id", "RUN-001")
        run["status"] = "PASS"
        put(path, run)
        self.run_tool("check-run", "--id", "RUN-001", ok=False)
        evidence = self.root / "qa/evidence/run1.log"
        evidence.write_text("Synthetic fixture output ON")
        run.update({"started_at": "2026-11-09T00:00:00Z", "finished_at": "2026-11-09T00:00:01Z", "operator": "synthetic-runner"})
        run["steps"][0].update({"status": "PASS", "actual": "ON", "at": "2026-11-09T00:00:01Z",
                                "evidence": [{"path": "qa/evidence/run1.log", "sha256": sha(evidence)}]})
        put(path, run)
        self.run_tool("check-run", "--id", "RUN-001")
        evidence.write_text("altered")
        self.assertIn("hash mismatch", self.run_tool("check-run", "--id", "RUN-001", ok=False).stdout)
        run["case_snapshot"]["title"] = "changed"
        put(path, run)
        self.assertIn("snapshot changed", self.run_tool("check-run", "--id", "RUN-001", ok=False).stdout)

    def question_fixture(self, qid="Q-001", **fields):
        return {"id": qid, "text": "Which recovery behavior applies?", "status": "open", "owner": "unassigned",
                "due_or_trigger": "before affected execution", "impact_ids": ["TC-001"], "blocks": [], **fields}

    def test_question_handoff_sorts_gaps_and_preserves_design_and_interview(self):
        reg, _ = self.fixture()
        reg["questions"] = [self.question_fixture("Q-001", urgency="later"),
            self.question_fixture("Q-002", urgency="important", status="deferred", suggested_owner="Engineering"),
            self.question_fixture("Q-003"), self.question_fixture("Q-004", blocks=["execution"]),
            self.question_fixture("Q-005", status="resolved", decision_refs=["DEC-001"])]
        put(self.root / "qa/registry.json", reg)
        before = {p: sha(self.root / p) for p in ("qa/registry.json", "qa/session.md")}
        digest = self.run_tool("digest").stdout
        self.run_tool("export-questions")
        md = (self.root / "qa/questions.md").read_text(encoding="utf-8")
        self.assertTrue(md.index("## Q-004") < md.index("## Q-003") < md.index("## Q-002") < md.index("## Q-001"))
        self.assertNotIn("Q-005", md)
        self.assertIn("Engineering", md)
        self.assertIn("回答（待填）", md)
        self.assertIn("Question", md)
        self.run_tool("render")
        self.assertEqual(digest, self.run_tool("digest").stdout)
        self.assertEqual(before, {p: sha(self.root / p) for p in before})
        self.assertIn("questions.md", (self.root / "qa/report.html").read_text(encoding="utf-8"))

    def test_question_handoff_links_real_sources_and_escapes_content(self):
        reg, _ = self.fixture()
        path = self.root / "inputs/規格 #1%.md"  # legal on Windows, with URL metacharacters
        (self.root / "inputs/spec.md").rename(path)
        reg["sources"][0]["path"] = path.relative_to(self.root).as_posix()
        reg["questions"] = [self.question_fixture(source_refs=["SRC-SPEC"], source_citations=[self.cite()],
            analysis="<script>alert(1)</script> | [click](javascript:alert)", options=["A | B", "Other behavior"])]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("export-questions")
        md = (self.root / "qa/questions.md").read_text(encoding="utf-8")
        self.assertIn("%231%25.md", md)
        self.assertIn("Synthetic test rule", md)
        self.assertIn("whole file", md)
        self.assertNotIn("<script>", md)
        self.assertIn("&lt;script&gt;", md)
        self.assertIn("\\[click\\]", md)

    def test_question_optional_fields_validate_without_requiring_migration(self):
        reg, _ = self.fixture()
        reg["questions"] = [self.question_fixture()]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        for fields in ({"category": "invented"}, {"urgency": "low-risk"}, {"source_refs": ["SRC-MISSING"]},
                       {"options": [None]}, {"analysis": False}):
            with self.subTest(fields=fields):
                reg["questions"] = [self.question_fixture(**fields)]
                put(self.root / "qa/registry.json", reg)
                self.run_tool("check", ok=False)

    def test_empty_question_export_does_not_claim_no_gaps_or_complete_reading(self):
        self.run_tool("export-questions")
        md = (self.root / "qa/questions.md").read_text(encoding="utf-8")
        self.assertIn("不代表已讀完或規格沒有缺口", md)
        self.assertEqual(get(self.root / "qa/registry.json")["questions"], [])

    def test_review_pack_retains_question_observation_evidence_without_adopting_it(self):
        reg, _ = self.fixture()
        path = self.root / "inputs/observation.md"
        path.write_text("Synthetic display observation; not an approved product rule.", encoding="utf-8")
        source = {"id": "SRC-OBS", "path": "inputs/observation.md", "sha256": sha(path), "kind": "observation",
                  "status": "unconfirmed", "locator": "whole file"}
        source["readings"] = [self.reading_fixture(source)]
        reg["sources"].append(source)
        reg["questions"] = [self.question_fixture(source_refs=["SRC-OBS"], source_citations=[self.cite("SRC-OBS")])]
        put(self.root / "qa/registry.json", reg)
        self.run_tool("review-pack", "--id", "REV-QUESTION", "--portable")
        packet = get(self.root / "qa/review-packs/REV-QUESTION/packet.json")
        self.assertEqual(packet["question_evidence_source_ids"], ["SRC-OBS"])
        self.assertIn(source, packet["review_input"]["registry"]["sources"])
        self.assertEqual(packet["review_input"]["registry"]["questions"][0]["status"], "open")
        self.assertNotIn("SRC-OBS", packet["comparison_reference_ids"])
        self.run_tool("check-review-pack", root=self.root / "qa/review-packs/REV-QUESTION")

    def crosscutting_fixture(self, origin="integration"):
        reg, case = self.fixture()
        reg["risks"][0].update(requirement_ids=[], origin=origin, affected_areas=["output and downstream interface"],
                               assessment_status="confirmed", decision_refs=["DEC-001"])
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        return reg, case

    def test_crosscutting_risk_can_have_no_fake_requirement_and_pass_baseline(self):
        reg, _ = self.crosscutting_fixture()
        original = copy.deepcopy(reg["requirements"])
        self.run_tool("check", "--gate", "baseline")
        self.run_tool("render")
        self.assertEqual(get(self.root / "qa/registry.json")["requirements"], original)
        self.assertIn("跨領域風險", (self.root / "qa/report.html").read_text(encoding="utf-8"))

    def test_crosscutting_missing_basis_areas_or_confirmation_blocks_baseline(self):
        reg, _ = self.crosscutting_fixture()
        for changes in ({"affected_areas": []}, {"assessment_status": "proposed"},
                        {"source_refs": [], "source_citations": [], "decision_refs": [], "assessment_status": "proposed"}):
            with self.subTest(changes=changes):
                edited = copy.deepcopy(reg)
                edited["risks"][0].update(changes)
                put(self.root / "qa/registry.json", edited)
                self.refresh_review()
                self.run_tool("check")
                self.run_tool("check", "--gate", "baseline", ok=False)

    def test_crosscutting_unknown_origin_or_fake_confirmation_rejected(self):
        reg, _ = self.crosscutting_fixture()
        for changes in ({"origin": "anything"}, {"question_ids": ["Q-MISSING"]},
                        {"source_refs": ["SRC-HARNESS"], "source_citations": [self.cite("SRC-HARNESS")], "decision_refs": []}):
            with self.subTest(changes=changes):
                edited = copy.deepcopy(reg)
                edited["risks"][0].update(changes)
                put(self.root / "qa/registry.json", edited)
                self.run_tool("check", ok=False)

    def test_omission_risk_requires_link_to_missing_rule_and_respects_block(self):
        reg, _ = self.crosscutting_fixture("omission")
        self.assertIn("omission risk needs question_ids", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        reg["questions"] = [self.question_fixture(impact_ids=["RISK-001"], blocks=["baseline"])]
        reg["risks"][0]["question_ids"] = ["Q-001"]
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.assertIn("Q-001", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_new_methods_are_accepted_but_do_not_supply_missing_expected(self):
        reg, case = self.fixture()
        for technique in ("combinatorial", "error-guessing", "data-lifecycle", "measurement"):
            reg["coverage_items"][0]["technique"] = technique
            reg["design_choices"][0]["technique"] = technique
            put(self.root / "qa/registry.json", reg)
            self.run_tool("check")
        case["steps"][0]["checks"][0]["rule_refs"] = []
        put(self.root / "qa/cases/TC-001.json", case)
        self.run_tool("check", ok=False)

    def selection_fixture(self):
        reg, case = self.fixture()
        for cid, status in (("TC-002", "ready"), ("TC-003", "blocked"), ("TC-004", "retired")):
            row = copy.deepcopy(case)
            row.update(id=cid, status=status, ac_ids=[], risk_ids=[], scenario_ids=[], coverage_ids=[], steps=[], environment={}, data=[])
            put(self.root / f"qa/cases/{cid}.json", row)
        profile = {"schema_version": 1, "priority_order": ["P1", "P2"], "cases": {
            "TC-001": {"tags": ["regression"], "estimated_minutes": 30},
            "TC-002": {"priority": "P2", "tags": ["smoke"], "estimated_minutes": 15, "automation_candidate": False},
            "TC-003": {"tags": ["smoke"]}, "TC-004": {"tags": ["smoke"]}}}
        put(self.root / "qa/execution-profile.json", profile)
        return reg, profile

    def test_selection_union_retains_impacts_smoke_and_blocked_but_excludes_retired(self):
        reg, _ = self.selection_fixture()
        result = json.loads(self.run_tool("select-cases", "--changed", "REQ-001", "--tag", "smoke").stdout)
        rows = {r["case_id"]: r for r in result["cases"]}
        self.assertEqual(set(rows), {"TC-001", "TC-002", "TC-003"})
        self.assertIn("changed:REQ-001", rows["TC-001"]["reasons"])
        self.assertIn("tag:smoke", rows["TC-002"]["reasons"])
        self.assertEqual(rows["TC-003"]["status"], "blocked")
        self.assertFalse(rows["TC-002"]["in_design_scope"])
        self.assertEqual(result["excluded"][0]["case_id"], "TC-004")
        self.assertEqual(get(self.root / "qa/registry.json")["scope"], reg["scope"])

    def test_selection_tracks_source_question_and_decision_dependencies_with_cycles(self):
        reg, _ = self.selection_fixture()
        reg["questions"] = [self.question_fixture(source_refs=["SRC-SPEC"], impact_ids=["REQ-001"])]
        reg["decisions"][0]["affected_ids"] = ["Q-001"]
        put(self.root / "qa/registry.json", reg)
        for seed in ("SRC-SPEC", "Q-001", "DEC-001"):
            result = json.loads(self.run_tool("select-cases", "--changed", seed).stdout)
            self.assertIn("TC-001", [r["case_id"] for r in result["cases"]])

    def test_selection_default_is_current_scope_and_profile_is_optional(self):
        self.fixture()
        result = json.loads(self.run_tool("select-cases").stdout)
        self.assertEqual([r["case_id"] for r in result["cases"]], ["TC-001"])
        self.assertIsNone(result["execution_profile_sha256"])
        self.assertIsNone(result["cases"][0]["priority"])
        self.assertEqual(result["cases"][0]["unranked_risk_ids"], ["RISK-001"])

    def test_selection_uses_project_id_definitions_without_guessing_unknown_prefixes(self):
        reg, _ = self.fixture()
        reg["project"]["id_glossary"] = {"TC": {"english": None, "meaning": None, "purpose": None},
                                         "SEL": {"english": "Selection", "meaning": "本輪安排", "purpose": "人工建議清單"}}
        put(self.root / "qa/registry.json", reg)
        result = json.loads(self.run_tool("select-cases").stdout)
        self.assertEqual(result["id_legend"]["TC"]["english"], "待確認")
        self.assertEqual(result["id_legend"]["SEL"]["meaning"], "本輪安排")

    def test_selection_budget_does_not_drop_cases_or_claim_unknown_estimates_fit(self):
        self.selection_fixture()
        result = json.loads(self.run_tool("select-cases", "--changed", "REQ-001", "--tag", "smoke", "--budget-minutes", "20").stdout)
        self.assertEqual(len(result["cases"]), 3)
        self.assertEqual(result["known_estimated_minutes"], 45)
        self.assertEqual(result["budget_state"], "exceeded")
        self.assertEqual(result["unknown_duration_case_ids"], ["TC-003"])
        result = json.loads(self.run_tool("select-cases", "--tag", "smoke", "--budget-minutes", "60").stdout)
        self.assertEqual(result["budget_state"], "unknown")
        self.assertEqual(result["uncovered_selected_risk_ids"], ["RISK-001"])

    def test_execution_metadata_change_preserves_design_but_stales_selection(self):
        self.fixture()
        before = self.run_tool("digest").stdout
        self.run_tool("select-cases", "--save", "SEL-001")
        self.run_tool("check-selection", "--id", "SEL-001")
        put(self.root / "qa/execution-profile.json", {"schema_version": 1, "cases": {"TC-001": {"tags": ["smoke"]}}})
        self.assertEqual(before, self.run_tool("digest").stdout)
        self.run_tool("check", "--gate", "baseline")
        result = json.loads(self.run_tool("check-selection", "--id", "SEL-001", ok=False).stdout)
        self.assertFalse(result["checks"]["execution_profile"])
        self.assertTrue(result["checks"]["design"])

    def test_existing_case_fields_still_invalidate_design_and_saved_selection(self):
        _, case = self.fixture()
        self.run_tool("select-cases", "--save", "SEL-001")
        old = self.run_tool("digest").stdout
        case["tags"] = ["legacy-field-remains-design"]
        put(self.root / "qa/cases/TC-001.json", case)
        self.assertNotEqual(old, self.run_tool("digest").stdout)
        self.assertFalse(json.loads(self.run_tool("check-selection", "--id", "SEL-001", ok=False).stdout)["checks"]["design"])
        self.run_tool("check", "--gate", "baseline", ok=False)

    def test_selection_checks_source_bytes_even_if_registry_not_updated(self):
        self.fixture()
        self.run_tool("select-cases", "--save", "SEL-001")
        (self.root / "inputs/spec.md").write_text("Changed fixture bytes", encoding="utf-8")
        result = json.loads(self.run_tool("check-selection", "--id", "SEL-001", ok=False).stdout)
        self.assertFalse(result["checks"]["source_files"])
        self.assertIn("SRC-SPEC", json.loads(self.run_tool("select-cases").stdout)["warnings"][-1])

    def test_selection_rejects_unknown_changes_and_reports_unmapped_changes(self):
        reg, _ = self.fixture()
        self.run_tool("select-cases", "--changed", "REQ-MISSING", ok=False)
        reg["questions"] = [self.question_fixture(impact_ids=[])]
        put(self.root / "qa/registry.json", reg)
        result = json.loads(self.run_tool("select-cases", "--changed", "Q-001", "--budget-minutes", "60").stdout)
        self.assertEqual(result["cases"], [])
        self.assertEqual(result["unmapped_changed_ids"], ["Q-001"])
        self.assertEqual(result["budget_state"], "empty")

    def test_execution_profile_rejects_bad_types_and_design_overrides(self):
        self.fixture()
        for row in ({"estimated_minutes": True}, {"estimated_minutes": -1}, {"estimated_minutes": float("inf")},
                    {"tags": ["smoke", "smoke"]}, {"automation_candidate": "yes"}, {"priority": "P1"},
                    {"expected": "invented"}):
            with self.subTest(row=row):
                put(self.root / "qa/execution-profile.json", {"schema_version": 1, "cases": {"TC-001": row}})
                self.run_tool("select-cases", ok=False)
        put(self.root / "qa/execution-profile.json", {"schema_version": 1, "cases": {"TC-MISSING": {}}})
        self.run_tool("select-cases", ok=False)

    def test_selection_saved_proposal_is_immutable_and_rejects_path_escape(self):
        self.fixture()
        self.run_tool("select-cases", "--save", "SEL-001")
        path = self.root / "qa/selections/SEL-001.json"
        before = path.read_bytes()
        self.run_tool("select-cases", "--save", "SEL-001", ok=False)
        self.assertEqual(path.read_bytes(), before)
        self.run_tool("select-cases", "--save", "../outside", ok=False)
        self.run_tool("select-cases", "--budget-minutes", "nan", ok=False)
        self.run_tool("select-cases", "--budget-minutes", "0", ok=False)

    def test_path_escape_and_symlink_rejected(self):
        self.fixture()
        self.run_tool("baseline", "--id", "../oops", "--approval", "qa/approvals/APP-001.json", ok=False)
        try:
            (self.root / "outside").symlink_to(self.temp.name, target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks unavailable")
        self.run_tool("checkpoint", "-m", "reject symlink", "--include", "outside", ok=False)
        self.assertEqual(self.git("diff", "--cached"), "")

    def begin_recording(self, two_steps=False, required_dependencies=None):
        _, case = self.fixture()
        if two_steps:
            case['steps'].append({**copy.deepcopy(case['steps'][0]), 'n': 2})
        if required_dependencies is not None:
            case['environment']['required_dependencies'] = required_dependencies
        if two_steps or required_dependencies is not None:
            put(self.root / 'qa/cases/TC-001.json', case)
        self.run_tool('start-run', '--id', 'RUN-001', '--case', 'TC-001', '--sut-version', 'synthetic-build', '--environment', 'isolated fixture')
        evidence = self.root / 'qa/evidence/觀測 #1.log'
        evidence.write_text('Synthetic observation ON', encoding='utf-8')
        return get(self.root / 'qa/runs/RUN-001.json')

    def observation(self, n=1, **changes):
        row = {'n': n, 'status': 'PASS', 'actual': 'Observed ON in synthetic fixture',
               'at': '2026-11-14T10:00:01+08:00', 'evidence': ['qa/evidence/觀測 #1.log']}
        row.update(changes)
        return row

    def record_result(self, steps=None, ok=True, run_id='RUN-001', **extra):
        data = {'operator': 'synthetic-operator', 'steps': steps if steps is not None else [self.observation()], **extra}
        put(self.root / 'qa/result-input.json', data)
        return self.run_tool('record-run', '--id', run_id, '--input', 'qa/result-input.json', ok=ok)

    def test_peer_scope_limits_run_verdict_and_preserves_each_run_in_report(self):
        required = [{'key': 'radio', 'target': 'Fixture RU firmware 7', 'mode': 'real'},
                    {'key': 'clock', 'target': 'Fixture clock 2', 'mode': 'either'}]
        original = self.begin_recording(required_dependencies=required)
        self.run_tool('check')
        identity = 'qa/evidence/peer-identity.log'
        (self.root / identity).write_text('Fixture RU firmware 7 and clock 2', encoding='utf-8')
        observations = [{'key': peer['key'], 'target': peer['target'], 'mode': mode, 'evidence_paths': [identity]}
                        for peer, mode in zip(required, ('real', 'simulated'))]
        real, clock = observations
        trials = [
            ('RUN-001', [{**real, 'target': 'Simulator A', 'mode': 'simulated'}, clock], 'PASS', 'INCONCLUSIVE'),
            ('RUN-002', [real, clock], 'PASS', 'PASS'),
            ('RUN-003', [{**real, 'target': 'Fixture RU firmware 6'}, clock], 'PASS', 'INCONCLUSIVE'),
            ('RUN-004', [{**real, 'evidence_paths': []}, clock], 'PASS', 'INCONCLUSIVE'),
            ('RUN-005', None, 'FAIL', 'INCONCLUSIVE'),
            ('RUN-006', [real], 'PASS', 'INCONCLUSIVE'),
            ('RUN-007', None, 'BLOCKED', 'BLOCKED'),
            ('RUN-008', [real, clock], 'FAIL', 'FAIL')]
        for rid, peers, step_status, verdict in trials:
            with self.subTest(rid=rid):
                if rid != 'RUN-001':
                    self.run_tool('start-run', '--id', rid, '--case', 'TC-001',
                                  '--sut-version', 'synthetic-build', '--environment', 'isolated fixture')
                scope = {'actual_dependencies': peers} if peers is not None else {}
                self.record_result([self.observation(status=step_status)], run_id=rid, finish=True,
                                   started_at='2026-11-14T10:00:00+08:00', finished_at='2026-11-14T10:00:03+08:00', **scope)
                run = get(self.root / f'qa/runs/{rid}.json')
                self.assertEqual(run['steps'][0]['status'], step_status)
                self.assertEqual(run['status'], verdict)
                self.assertEqual(run['case_snapshot'], original['case_snapshot'])
                self.run_tool('check-run', '--id', rid)

        # A later case revision must not recast the simulator run or its original target.
        case = get(self.root / 'qa/cases/TC-001.json')
        case['revision'] += 1
        case['environment']['required_dependencies'][0]['target'] = 'Revised fixture RU firmware 8'
        put(self.root / 'qa/cases/TC-001.json', case)
        self.run_tool('render')
        page = ReportParser((self.root / 'qa/report.html').read_text(encoding='utf-8'))
        simulated = page.records['RUN-001']
        self.assertIn('Simulator A', simulated['text'])
        self.assertIn('Fixture RU firmware 7', simulated['text'])
        self.assertIn('INCONCLUSIVE', simulated['text'])
        self.assertNotIn('Revised fixture RU firmware 8', simulated['text'])
        self.assertNotIn('Simulator A', page.records['RUN-002']['text'])
        self.assertIn('#' + simulated['anchor'] + '-dependencies', page.records['TC-001']['links'])
        self.assertTrue(any(unquote(href).endswith(identity) for href in simulated['links']))
        self.assertTrue(all(link[1:] in page.ids for link in page.links if link.startswith('#')))

    def test_peer_scope_corrections_keep_fingerprints_and_reject_stale_or_tampered_proof(self):
        requirement = {'key': 'radio', 'mode': 'real', 'target': 'Bench radio A1'}
        self.begin_recording(required_dependencies=[requirement])
        dep_file = 'qa/evidence/radio-id.txt'
        (self.root / dep_file).write_text('Synthetic bench serial and firmware', encoding='utf-8')
        actual = {**requirement, 'evidence_paths': [dep_file]}
        mistaken = {**actual, 'mode': 'simulated'}
        self.record_result(finish=True, started_at='2026-11-14T10:00:00+08:00', finished_at='2026-11-14T10:00:03+08:00',
                           actual_dependencies=[mistaken])
        path = self.root / 'qa/runs/RUN-001.json'
        before = path.read_bytes()
        self.record_result([], finish=True, actual_dependencies=[actual], ok=False)
        self.record_result([], finish=True, reason='Fix transcription', expected_revision=0, actual_dependencies=[actual], ok=False)
        self.assertEqual(path.read_bytes(), before)
        self.record_result([], finish=True, reason='Original bench record identifies physical radio', expected_revision=1,
                           actual_dependencies=[actual])
        run = get(path)
        self.assertEqual(run['status'], 'PASS')
        self.assertEqual(run['recording_events'][-1]['before']['actual_dependencies'], json.loads(before)['actual_dependencies'])
        self.assertEqual(run['recording_events'][-1]['after']['actual_dependencies'], run['actual_dependencies'])
        self.assertEqual(run['actual_dependencies'][0]['evidence'], [{'path': dep_file, 'sha256': sha(self.root / dep_file)}])
        self.run_tool('check-run', '--id', 'RUN-001')
        (self.root / dep_file).write_text('Replaced historical log', encoding='utf-8')
        original = path.read_bytes()
        self.run_tool('check-run', '--id', 'RUN-001', ok=False)
        self.record_result([], finish=True, reason='Attempt to overwrite changed evidence', actual_dependencies=[actual], ok=False)
        self.assertEqual(original, path.read_bytes())

    def test_peer_scope_validation_and_legacy_record(self):
        frozen = self.begin_recording()
        path = self.root / 'qa/cases/TC-001.json'
        case = get(path)
        dependency = {'key': 'radio', 'target': 'Bench radio A1', 'mode': 'real'}
        for bad in ([dependency, dependency], [{**dependency, 'mode': 'automatic'}], [{**dependency, 'target': ''}]):
            case['environment']['required_dependencies'] = bad
            put(path, case)
            self.run_tool('check', ok=False)
        case['environment']['required_dependencies'] = [dependency]
        put(path, case)
        self.run_tool('check')
        for peers in ([{**dependency, 'evidence_paths': ['../outside']}], [{**dependency, 'evidence_paths': ['qa/evidence/absent.txt']}],
                      [{**dependency, 'mode': 'automatic', 'evidence_paths': []}]):
            self.record_result([], actual_dependencies=peers, ok=False)
        self.assertEqual(get(self.root / 'qa/runs/RUN-001.json'), frozen)
        self.record_result(finish=True, started_at='2026-11-14T10:00:00+08:00', finished_at='2026-11-14T10:00:03+08:00')
        run = get(self.root / 'qa/runs/RUN-001.json')
        self.assertEqual(run['status'], 'PASS')
        self.assertEqual(run['case_snapshot'], frozen['case_snapshot'])
        self.run_tool('check-run', '--id', 'RUN-001')

    def test_record_run_progress_finalization_preserves_all_snapshots(self):
        before = self.begin_recording(two_steps=True)
        first = json.loads(self.record_result(started_at='2026-11-14T10:00:00+08:00', expected_revision=0).stdout)
        self.assertEqual(first['recording_status'], 'in-progress')
        self.assertEqual(first['status'], 'NOT_RUN')
        self.assertNotIn('design_snapshot', first)
        self.run_tool('check-run', '--id', 'RUN-001')
        self.record_result([self.observation(2, at='2026-11-14T10:00:02+08:00')], finish=True,
                           finished_at='2026-11-14T10:00:03+08:00', expected_revision=1)
        after = get(self.root / 'qa/runs/RUN-001.json')
        self.assertEqual(after['status'], 'PASS')
        self.assertEqual(after['recording_revision'], 2)
        for k in ('design_snapshot', 'case_snapshot', 'registry_snapshot', 'artifact_digest', 'case_digest', 'registry_digest'):
            self.assertEqual(before[k], after[k])
        self.assertEqual(after['steps'][0]['evidence'][0]['sha256'], sha(self.root / 'qa/evidence/觀測 #1.log'))
        self.run_tool('check-run', '--id', 'RUN-001')

    def test_record_run_unknown_time_is_incomplete_not_current_time(self):
        self.begin_recording()
        self.record_result([self.observation(at=None, time_unknown_reason='Historical log has no time')])
        path = self.root / 'qa/runs/RUN-001.json'
        run = get(path)
        self.assertIsNone(run['steps'][0]['at'])
        self.assertTrue(run['recording_events'][0]['recorded_at'])
        original = path.read_bytes()
        self.record_result([], finish=True, started_at='2026-11-14T10:00:00+08:00', finished_at='2026-11-14T10:00:03+08:00', ok=False)
        self.assertEqual(original, path.read_bytes())

    def test_record_run_rejects_forged_fields_missing_evidence_and_stale_writes(self):
        self.begin_recording()
        path = self.root / 'qa/runs/RUN-001.json'
        original = path.read_bytes()
        for changes in ({'design_snapshot': {}}, {'expected_revision': 9}, {'finish': 'yes'}):
            self.record_result(ok=False, **changes)
            self.assertEqual(original, path.read_bytes())
        for step in (self.observation(n=99), self.observation(evidence=[]), self.observation(evidence=['../outside']),
                     self.observation(at='2026-11-14T10:00:01'), self.observation(status='NOT_RUN'),
                     self.observation(evidence=['qa/evidence/missing.log'])):
            self.record_result([step], ok=False)
            self.assertEqual(original, path.read_bytes())
        self.assertFalse((self.root / 'qa/runs/RUN-001.json.lock').exists())

    def test_record_run_correction_preserves_old_actual_and_requires_reason(self):
        self.begin_recording()
        self.record_result(finish=True, started_at='2026-11-14T10:00:00+08:00', finished_at='2026-11-14T10:00:03+08:00')
        path = self.root / 'qa/runs/RUN-001.json'
        original = path.read_bytes()
        corrected = self.observation(actual='Corrected transcription: output OFF', status='FAIL')
        self.record_result([corrected], ok=False)
        self.assertEqual(original, path.read_bytes())
        self.record_result([corrected], finish=True, reason='Transcription correction; not a rerun', expected_revision=1)
        run = get(path)
        self.assertEqual(run['status'], 'FAIL')
        self.assertIn('ON', run['recording_events'][1]['changes'][0]['before']['actual'])
        self.assertEqual(run['recording_events'][0], json.loads(original)['recording_events'][0])
        self.run_tool('check-run', '--id', 'RUN-001')

    def test_record_run_early_stop_and_time_order(self):
        self.begin_recording(two_steps=True)
        self.record_result([self.observation(status='BLOCKED', actual='Fixture power unavailable', evidence=[])],
                           started_at='2026-11-14T10:00:00+08:00')
        path = self.root / 'qa/runs/RUN-001.json'; original = path.read_bytes()
        self.record_result([], finish=True, finished_at='2026-11-14T10:00:03+08:00', ok=False)
        self.record_result([], finish=True, reason='Cannot continue', finished_at='2026-11-14T09:00:03+08:00', ok=False)
        self.assertEqual(original, path.read_bytes())
        self.record_result([], finish=True, reason='Fixture unavailable; remaining step not executed', finished_at='2026-11-14T10:00:03+08:00')
        run = get(path)
        self.assertEqual(run['status'], 'BLOCKED')
        self.assertEqual(run['steps'][1]['status'], 'NOT_RUN')

    def test_record_run_lock_and_changed_evidence_do_not_overwrite(self):
        self.begin_recording()
        path = self.root / 'qa/runs/RUN-001.json'; original = path.read_bytes()
        lock = self.root / 'qa/runs/RUN-001.json.lock'; lock.write_text('other writer')
        self.record_result(ok=False)
        self.assertEqual(lock.read_text(), 'other writer')
        self.assertEqual(original, path.read_bytes())
        lock.unlink()
        self.record_result()
        original = path.read_bytes()
        (self.root / 'qa/evidence/觀測 #1.log').write_text('Changed evidence')
        self.record_result([], finish=True, started_at='2026-11-14T10:00:00+08:00', finished_at='2026-11-14T10:00:03+08:00', ok=False)
        self.assertEqual(original, path.read_bytes())

    def test_report_results_show_history_frozen_expected_and_bidirectional_links(self):
        self.begin_recording()
        self.record_result(finish=True, started_at='2026-11-14T10:00:00+08:00', finished_at='2026-11-14T10:00:03+08:00')
        rev = get(self.root / 'qa/reviews/REV-001.json')
        rev['checked_case_ids'] = ['TC-001']
        rev['findings'] = [{'id': 'F-001', 'case_ids': ['TC-001'], 'issue': 'Synthetic finding', 'status': 'fixed'}]
        put(self.root / 'qa/reviews/REV-001.json', rev)
        case = get(self.root / 'qa/cases/TC-001.json'); case['revision'] = 2
        case['steps'][0]['checks'][0]['expected'] = 'NEW DRAFT EXPECTED'
        put(self.root / 'qa/cases/TC-001.json', case)
        historical = {str(p): p.read_bytes() for p in (self.root / 'qa/runs').glob('*.json')}
        self.run_tool('render')
        page = ReportParser((self.root / 'qa/report.html').read_text(encoding='utf-8'))
        run = page.records['RUN-001']
        self.assertIn('歷史版本', run['text'])
        self.assertIn('output ON', run['text'])
        self.assertNotIn('NEW DRAFT EXPECTED', run['text'])
        self.assertIn('#' + run['anchor'], page.records['TC-001']['links'])
        self.assertIn('#' + page.records['TC-001']['anchor'], run['links'])
        self.assertIn('F-001', page.records['REV-001']['text'])
        self.assertTrue(any('%23' in x for x in run['links']))
        self.assertTrue(all(x[1:] in page.ids for x in page.links if x.startswith('#')))
        for path, content in historical.items(): self.assertEqual(Path(path).read_bytes(), content)

    def test_report_invalid_results_and_unsafe_evidence_are_visible_not_executed(self):
        self.begin_recording()
        self.record_result([self.observation(actual='<script>alert(1)</script>')])
        path = self.root / 'qa/runs/RUN-001.json'
        run = get(path); run['steps'][0]['evidence'][0]['path'] = '../outside'
        put(path, run)
        (self.root / 'qa/reviews/REV-BROKEN.json').write_text('{broken')
        self.run_tool('render')
        text = (self.root / 'qa/report.html').read_text(encoding='utf-8')
        page = ReportParser(text)
        self.assert_only_offline_filter_script(page)
        self.assertIn('紀錄檢查有缺口', page.records['RUN-001']['text'])
        self.assertIn('登錄中', page.records['RUN-001']['text'])
        self.assertIn('REV-BROKEN', page.records)
        self.assertNotIn('../../outside', page.links)

    def test_baseline_tracks_each_review_round_for_each_selected_case(self):
        reg, case = self.fixture()
        put(self.root / "qa/cases/TC-002.json", {**case, "id": "TC-002"})
        reg["scope"]["selected_case_ids"].append("TC-002")
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        approval_path = self.root / "qa/approvals/APP-001.json"
        put(approval_path, {**get(approval_path), "case_ids": ["TC-001", "TC-002"]})
        review = get(self.root / "qa/reviews/REV-001.json")
        other = self.root / "qa/reviews/REV-002.json"
        put(other, {**review, "id": other.stem, "checked_case_ids": [], "limitations": ["TC-002 not examined"]})
        baseline_args = ("--id", "BL-001", "--approval", "qa/approvals/APP-001.json")
        self.assertIn("coverage for TC-002", self.run_tool("baseline", *baseline_args, ok=False).stderr)
        self.assertFalse((self.root / "qa/baselines/BL-001.json").exists())
        put(other, {**review, "id": other.stem, "checked_case_ids": ["TC-002"], "rounds": ["coverage"]})
        remaining = json.loads(self.run_tool("check", "--gate", "baseline", ok=False).stdout)["errors"]
        self.assertEqual(len(remaining), 3)
        self.assertTrue(all("TC-002" in msg and "coverage for" not in msg for msg in remaining))
        put(other, {**review, "id": other.stem, "checked_case_ids": ["TC-002"]})
        self.run_tool("baseline", *baseline_args)

    def test_legacy_review_with_unknown_case_scope_does_not_credit_a_new_baseline(self):
        self.fixture()
        path = self.root / "qa/reviews/REV-001.json"
        old = get(path)
        del old["checked_case_ids"]
        put(path, old)
        self.run_tool("check")
        self.run_tool("render")
        self.assertIn("traceability for TC-001", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.assertEqual(get(path), old)

    def test_overlapping_registry_writers_retry_without_losing_updates(self):
        reg, _ = self.fixture()
        put(self.root / "qa/first.json", self.qa_pair())
        second = self.qa_pair(id="QA-002")
        reading = self.reading_input(reg["sources"][0])
        put(self.root / "qa/second.json", second)
        put(self.root / "qa/reading.json", reading)
        started, release = Event(), Event()
        original_load = qa_project.load

        def pause_after_read(root):
            loaded = original_load(root)
            started.set()
            if not release.wait(15):
                raise RuntimeError("Timed out waiting for overlapping writer")
            return loaded

        argv = [str(TOOL), "record-qa", str(self.root), "--input", "qa/first.json"]
        commands = [("record-qa", "--input", "qa/second.json"),
                    ("record-reading", "--source", "SRC-SPEC", "--input", "qa/reading.json")]
        with ThreadPoolExecutor(max_workers=1) as workers, patch.object(sys, "argv", argv), patch.object(qa_project, "load", pause_after_read):
            first = workers.submit(qa_project.main)
            try:
                self.assertTrue(started.wait(10))
                for command in commands:
                    self.assertIn("retry", self.run_tool(*command, ok=False).stderr)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=10), 0)
        for command in commands:
            self.run_tool(*command)
        registry = get(self.root / "qa/registry.json")
        self.assertEqual([r["id"] for r in registry["interactions"]], ["QA-001", "QA-002"])
        self.assertEqual([r["seq"] for r in registry["sources"][0]["readings"]], [1, 2])

    def test_selection_follows_method_rows_comparisons_and_their_sources(self):
        reg, comparison = self.contract_assessment_fixture()
        case = get(self.root / "qa/cases/TC-001.json")
        # Same parent requirement but a separate AC and method.
        reg["acceptance"].append({**reg["acceptance"][0], "id": "AC-002"})
        put(self.root / "qa/cases/TC-002.json", {**case, "id": "TC-002", "ac_ids": ["AC-002"],
            "coverage_ids": [], "steps": [], "status": "draft"})
        reg["contract_assessments"].append({"id": "CMP-REQ", "requirement_ids": ["REQ-001"],
            "clause": "The requirement-wide comparison is pending.", "status": "not-assessed"})
        put(self.root / "qa/registry.json", reg)
        self.run_tool("check")
        for seed in ("DES-001", comparison["id"], "SRC-OBS", "SRC-DOC", "CMP-REQ"):
            with self.subTest(seed=seed):
                result = json.loads(self.run_tool("select-cases", "--changed", seed).stdout)
                expected = ["TC-001", "TC-002"] if seed == "CMP-REQ" else ["TC-001"]
                self.assertEqual([c["case_id"] for c in result["cases"]], expected)
                self.assertEqual(result["unmapped_changed_ids"], [])
                self.assertTrue(all("changed:" + seed in c["reasons"] for c in result["cases"]))

    def test_ready_case_validates_test_data_rows_and_explicit_exceptions(self):
        _, case = self.fixture()
        path = self.root / "qa/cases/TC-001.json"
        row = case["data"][0]
        for data in ([{}], ["unspecified"], {"name": "not a list"}, [{"reason": "TBD"}],
                     [{**row, "basis": ""}], [{**row, "unit": ""}], [{k: v for k, v in row.items() if k != "value"}]):
            with self.subTest(data=data):
                put(path, {**case, "data": data})
                self.assertIn("TC-001", self.run_tool("check", ok=False).stdout)
        put(path, {**case, "data": [{}]})
        self.refresh_review()
        self.assertIn("TC-001.data[1]", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        for data in ([{**row, "value": 0, "unit": "1"}], [{**row, "value": False}],
                     [{**row, "value": "", "value_reason": "Exercise an empty input field"}],
                     [{"reason": "The button reads the device state without additional input."}]):
            with self.subTest(data=data):
                put(path, {**case, "data": data})
                self.run_tool("check")
        put(path, {**case, "status": "draft", "data": [{}]})
        self.run_tool("check")

    def test_clean_checkpoint_tags_existing_commit_without_creating_or_moving_a_commit(self):
        self.run_tool("checkpoint", "-m", "Save design")
        head = self.git("rev-parse", "HEAD").strip()
        args = ("-m", "Label saved design", "--tag", "qa-baseline-BL-001")
        self.assertEqual(self.run_tool("checkpoint", *args).stdout.strip(), head)
        self.assertEqual(self.git("rev-parse", "qa-baseline-BL-001^{}").strip(), head)
        self.assertEqual(self.git("rev-parse", "HEAD").strip(), head)
        tag = self.git("rev-parse", "refs/tags/qa-baseline-BL-001")
        self.run_tool("checkpoint", *args, ok=False)
        self.assertEqual(self.git("rev-parse", "refs/tags/qa-baseline-BL-001"), tag)

    def test_report_baseline_binding_and_legacy_review_scope(self):
        self.fixture()
        self.run_tool('baseline', '--id', 'BL-001', '--approval', 'qa/approvals/APP-001.json')
        review_path = self.root / 'qa/reviews/REV-LEGACY.json'
        legacy = get(self.root / 'qa/reviews/REV-001.json')
        legacy.pop('checked_case_ids')
        put(review_path, {**legacy, 'id': review_path.stem})
        self.run_tool('render')
        page = ReportParser((self.root / 'qa/report.html').read_text(encoding='utf-8'))
        self.assertIn('對應目前完整設計', page.records['BL-001']['text'])
        self.assertIn('未知／未提供', page.records['REV-LEGACY']['text'])
        self.assertIn('#' + page.records['BL-001']['anchor'], page.records['TC-001']['links'])
        self.assertNotIn('#' + page.records['REV-LEGACY']['anchor'], page.records['TC-001']['links'])


    def test_audit_01_reference_blocker_follows_selected_oracle(self):
        reg = self.derived_oracle_fixture()
        q = self.question_fixture(impact_ids=["SRC-OTHER"], blocks=["baseline"])
        reg["questions"] = [q]
        path = self.root / "qa/registry.json"
        put(path, reg)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")
        q["impact_ids"] = ["SRC-REFERENCE"]
        put(path, reg)
        self.refresh_review()
        proposal = json.loads(self.run_tool("select-cases", "--changed", "SRC-REFERENCE").stdout)
        self.assertEqual([c["case_id"] for c in proposal["cases"]], ["TC-001"])
        self.assertIn("Q-001: unresolved blocker", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        q.update(status="resolved", decision_refs=["DEC-001"])
        put(path, reg)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")

    def test_dependency_closure_keeps_nested_cycles_scoped(self):
        rows = {"TC-A": {"steps": [{"checks": [{"basis": "AC-A"}]}]},
                "AC-A": {"oracle": {"reference_refs": ["SRC-A"]}},
                "SRC-A": {"decision_refs": ["DEC-A"]}, "DEC-A": {"ac_ids": ["AC-A"]},
                "SRC-B": {"ac_ids": ["AC-A"]}}
        self.assertEqual(qa_project.dependency_closure(rows, {"TC-A"}), set(rows) - {"SRC-B"})

    def test_invalid_blocker_shapes_and_other_stages(self):
        reg, _ = self.fixture()
        for blocks, impacts, blocked in [("baseline", ["TC-001"], True), (["typo"], ["TC-001"], True),
                                         (["baseline"], "TC-001", True), (["baseline"], [{}], True),
                                         (["baseline"], ["ALL"], True), (["execution", "release"], ["ALL"], False),
                                         (["execution"], ["TC-999"], False)]:
            with self.subTest(blocks=blocks, impacts=impacts):
                reg["questions"] = [self.question_fixture(blocks=blocks, impact_ids=impacts)]
                put(self.root / "qa/registry.json", reg)
                self.refresh_review()
                report = qa_project.inspect(self.root, "baseline")
                self.assertEqual(bool(report["errors"]), blocked, report)
                if blocked:
                    self.assertIn("Q-001", str(report["errors"]))

    def test_audit_02_unknown_impact_cannot_silently_pass_baseline(self):
        reg, _ = self.fixture()
        reg["questions"] = [self.question_fixture(impact_ids=["TC-999"], blocks=["baseline"])]
        put(self.root / "qa/registry.json", reg)
        self.refresh_review()
        self.assertIn("TC-999", self.run_tool("check").stdout)
        report = json.loads(self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        self.assertTrue(any("Q-001" in e and "TC-999" in e for e in report["errors"]))

    def test_audit_03_self_check_needs_disposition_but_never_earns_rounds(self):
        reg, case = self.fixture()
        put(self.root / "qa/cases/TC-002.json", {**case, "id": "TC-002"})
        self.refresh_review()
        independent = self.root / "qa/reviews/REV-001.json"
        path = self.root / "qa/reviews/REV-002.json"
        finding = {"id": "F-002", "round": "coverage", "case_ids": ["TC-002"], "rule_refs": [],
                   "issue": "Synthetic gap", "evidence": "Step 1", "proposal": "Check again", "status": "open"}
        review = {**get(independent), "id": path.stem, "independence": "same-session", "findings": [finding]}
        put(path, review)
        self.run_tool("check", "--gate", "baseline")
        finding["case_ids"] = ["TC-001"]
        put(path, review)
        self.assertIn("F-002: unresolved finding", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        finding.update(case_ids=["TC-002"], rule_refs=["AC-001"])
        put(path, review)
        self.assertIn("F-002: unresolved finding", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        finding.update(status="dismissed", disposition={**reg["requirements"][0]["confirmation"],
                                                        "reason": "Synthetic counterexample disproved"})
        put(path, review)
        self.run_tool("check", "--gate", "baseline")
        independent.unlink()
        self.assertIn("Missing current independent", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def test_audit_04_empty_approval_must_not_create_baseline(self):
        self.fixture()
        path = self.root / "qa/approvals/APP-001.json"
        confirmation = "qa/approvals/confirmation.md"
        put(path, {**get(path), "evidence_ref": confirmation})
        for payload in (b"", b"   \r\n\t", "\ufeff　\n".encode()):
            (self.root / confirmation).write_bytes(payload)
            self.run_tool("baseline", "--id", "BL-001", "--approval", "qa/approvals/APP-001.json", ok=False)
            self.assertFalse((self.root / "qa/baselines/BL-001.json").exists())

    def test_freeze_approval_hash_and_detect_replacement_without_editing_history(self):
        self.fixture()
        path = self.root / "qa/approvals/APP-001.json"
        ref = "qa/approvals/raw.md"
        evidence = self.root / ref
        evidence.write_bytes(b"Synthetic approval")
        original = {**get(path), "evidence_ref": ref + "#section"}
        args = ("baseline", "--id", "BL-001", "--approval", "qa/approvals/APP-001.json")
        baseline = self.root / "qa/baselines/BL-001.json"
        for invalid in ({"at": "yesterday"}, {"at": "2026-12-13T11:00:00"}, {"evidence_sha256": "0" * 64}):
            put(path, {**original, **invalid})
            self.run_tool(*args, ok=False)
            self.assertFalse(baseline.exists())
        put(path, original)
        self.run_tool(*args)
        self.assertEqual(get(path), original)
        frozen = get(baseline)
        self.assertEqual(frozen["approval"]["evidence_sha256"], sha(evidence))
        self.assertEqual(frozen["artifact_digest"], original["artifact_digest"])
        del frozen["approval"]["evidence_sha256"]
        put(self.root / "qa/baselines/BL-OLD.json", {**frozen, "id": "BL-OLD"})
        evidence.write_bytes(b"Changed synthetic evidence")
        before = baseline.read_bytes()
        self.run_tool("render")
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        self.assertIn("Baseline approval evidence missing or changed", html)
        self.assertIn("歷史核可證據指紋未知", html)
        self.assertEqual(baseline.read_bytes(), before)

    def automation_fixture(self):
        _, case = self.fixture()
        case["type"] = "automated"
        case["automation"] = {"command": "synthetic-runner", "binding_refs": ["SRC-HARNESS"],
                              "source_citations": [self.cite("SRC-HARNESS")],
                              "status": "generated-not-run", "dependencies": []}
        return case

    def test_audit_05_automation_status_and_dependencies_checked_separately(self):
        case = self.automation_fixture()
        path = self.root / "qa/cases/TC-001.json"
        put(path, case)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")
        for field, invalid in (("status", "invalid-enum"), ("dependencies", "tool"), ("dependencies", [" "]),
                               ("dependencies", None), ("status", None)):
            with self.subTest(field=field, invalid=invalid):
                changed = copy.deepcopy(case)
                if invalid is None:
                    del changed["automation"][field]
                else:
                    changed["automation"][field] = invalid
                put(path, changed)
                self.refresh_review()
                report = json.loads(self.run_tool("check", "--gate", "baseline", ok=False).stdout)
                self.assertTrue(any("automation" in e and field in e for e in report["errors"]))

    def test_automated_observation_and_older_optional_metadata(self):
        case = self.automation_fixture()
        path = self.root / "qa/cases/TC-001.json"
        meta = case["automation"]
        del meta["status"], meta["dependencies"]
        put(path, case)
        self.assertIn("automation", self.run_tool("check").stdout)
        self.run_tool("render")
        meta.update(status="verified-executed", dependencies=["synthetic runtime"])
        put(path, case)
        self.refresh_review()
        self.assertIn("observation evidence", self.run_tool("check", "--gate", "baseline", ok=False).stdout)
        reg = get(self.root / "qa/registry.json")
        evidence = self.root / "inputs/synthetic.log"
        evidence.write_text("Synthetic run output ON", encoding="utf-8")
        source = {"id": "SRC-OBS", "kind": "observation", "status": "confirmed",
                  "locator": "whole file", "path": "inputs/synthetic.log", "sha256": sha(evidence)}
        source["readings"] = [self.reading_fixture(source)]
        reg["sources"].append(source)
        put(self.root / "qa/registry.json", reg)
        meta["source_refs"] = ["SRC-OBS"]
        meta["source_citations"].append(self.cite("SRC-OBS"))
        put(path, case)
        self.refresh_review()
        self.run_tool("check", "--gate", "baseline")
        evidence.write_text("Other version", encoding="utf-8")
        self.assertIn("observation evidence", self.run_tool("check", "--gate", "baseline", ok=False).stdout)

    def completed_recording(self):
        self.begin_recording()
        self.record_result(finish=True, started_at="2026-11-14T10:00:00+08:00",
                           finished_at="2026-11-14T10:00:03+08:00")
        self.run_tool("check-run", "--id", "RUN-001")
        return self.root / "qa/runs/RUN-001.json"

    def check_damaged_result(self, key, value):
        path = self.completed_recording()
        put(path, {**get(path), key: value})
        report = json.loads(self.run_tool("check-run", "--id", "RUN-001", ok=False).stdout)
        self.assertTrue(any(key.lower() in e.lower() for e in report["errors"]), report)
        self.run_tool("render")
        html = (self.root / "qa/report.html").read_text(encoding="utf-8")
        self.assertIn("紀錄檢查有缺口", ReportParser(html).records["RUN-001"]["text"])

    def test_audit_06a_run_identity(self):
        self.check_damaged_result("id", "RUN-999")

    def test_audit_06b_run_build(self):
        self.check_damaged_result("sut_version", "")

    def test_audit_06c_run_environment(self):
        self.check_damaged_result("environment", "")

    def test_record_run_preserves_legacy_observations_without_inventing_events(self):
        original = self.begin_recording(two_steps=True)
        path = self.root / "qa/runs/RUN-001.json"
        evidence = "qa/evidence/觀測 #1.log"
        original["steps"][0] = self.observation(evidence=[{"path": evidence, "sha256": sha(self.root / evidence)}])
        put(path, original)
        self.run_tool("check-run", "--id", "RUN-001")
        self.record_result([self.observation(2)], finish=True, started_at="2026-11-14T10:00:00+08:00",
                           finished_at="2026-11-14T10:00:03+08:00")
        run = get(path)
        self.assertEqual(run["recording_origin"]["steps"], original["steps"])
        self.assertEqual([x["n"] for x in run["recording_events"][0]["changes"]], [2])
        self.assertEqual(run["status"], "PASS")
        self.run_tool("check-run", "--id", "RUN-001")
        del run["recording_origin"]
        put(path, run)
        self.run_tool("check-run", "--id", "RUN-001", ok=False)

    def test_record_run_replay_rejects_wrong_initial_state_or_duplicate_steps(self):
        path = self.completed_recording()
        base = get(path)
        for corruption in ("before", "duplicate", "unknown", "no-policy"):
            with self.subTest(corruption=corruption):
                run = copy.deepcopy(base)
                changes = run["recording_events"][0]["changes"]
                if corruption == "before":
                    changes[0]["before"]["actual"] = "forged"
                elif corruption == "duplicate":
                    changes.extend(copy.deepcopy(changes))
                elif corruption == "unknown":
                    changes[0]["n"] = 99
                else:
                    del run["recording_policy"]
                put(path, run)
                self.assertTrue(json.loads(self.run_tool("check-run", "--id", "RUN-001", ok=False).stdout)["errors"])

    def test_audit_06d_recorded_step_must_have_history(self):
        path = self.completed_recording()
        run = get(path)
        run["recording_events"][0]["changes"] = []
        put(path, run)
        original = path.read_bytes()
        self.assertIn("step", self.run_tool("check-run", "--id", "RUN-001", ok=False).stdout.lower())
        self.record_result([], finish=True, reason="Synthetic correction", ok=False)
        self.assertEqual(path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
