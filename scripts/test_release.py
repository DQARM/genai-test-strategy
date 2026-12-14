"""Release projection over real CLI-generated snapshots, never connected to a product."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import qa_project as qa
import test_qa_project as fixtures

get, put, sha = fixtures.get, fixtures.put, fixtures.sha
BUILD, ENV = "B9", "bench-A"
PEER = {"key": "peer", "target": "DW-5 / FW 2.3", "mode": "real"}


class Synthetic:
    """Generate observations with the same project tools a user would run."""
    def __init__(self, build=BUILD, env=ENV):
        self.f = fixtures.WorkflowTests()
        self.f.setUp()
        self.root = self.f.root
        self.build, self.env = build, env
        self.reg, self.case = self.f.fixture()
        self.bl = self.root / "qa/baselines/BL-001.json"
        self.registry = self.root / "qa/registry.json"
        self.tc = self.root / "qa/cases/TC-001.json"
        self.runs = self.root / "qa/runs"

    def freeze(self, extra=()):
        put(self.registry, self.reg)
        put(self.tc, self.case)
        for case in extra:
            put(self.tc.parent / (case["id"] + ".json"), case)
        self.f.refresh_review()
        for name, key in (("reviews/REV-001", "checked_case_ids"), ("approvals/APP-001", "case_ids")):
            path = self.root / ("qa/" + name + ".json")
            row = get(path)
            row[key] = self.reg["scope"]["selected_case_ids"]
            put(path, row)
        self.f.run_tool("baseline", "--id", "BL-001", "--approval", "qa/approvals/APP-001.json")

    def run(self, status="PASS", rid="RUN-001", cid="TC-001", build=None, env=None,
            peer=None, text=None, day=14, baseline=None, steps=None):
        args = ["--baseline", baseline] if baseline else []
        self.f.run_tool("start-run", "--id", rid, "--case", cid, "--sut-version", build or self.build,
                        "--environment", env or self.env, *args)
        path = self.runs / (rid + ".json")
        if status == "NOT_RUN":
            return path
        evidence = "qa/evidence/" + rid + " 觀測 #1 & 50%.log"
        actual = text or ("Synthetic observation " + status)
        (self.root / evidence).write_text(actual, encoding="utf-8")
        stamp = f"2026-11-{day:02}T10:00:"
        extra = {"started_at": stamp + "00Z"}
        if peer:
            extra["actual_dependencies"] = [{**peer, "evidence_paths": [evidence]}]
        if status != "IN_PROGRESS":
            extra.update(finish=True, finished_at=stamp + "30Z")
        steps = steps or [("PASS" if status == "IN_PROGRESS" else status, actual)]
        obs = [self.f.observation(n=i, status=s, actual=t, evidence=[evidence], at=stamp + f"{i:02}Z")
               for i, (s, t) in enumerate(steps, 1)]
        self.f.record_result(obs, run_id=rid, **extra)
        return path

    def assess(self, decisions=None):
        return qa.ReleaseAssessment(self.root, "BL-001", self.build, self.env, decisions).evaluate()

    def cli(self, *args, code=0):
        tool = self.root / "qa/tools/qa_project.py"
        result = subprocess.run([sys.executable, str(tool), "release-readiness", str(self.root),
                                 "--baseline", "BL-001", "--sut-version", self.build, "--environment", self.env, *args],
                                capture_output=True, text=True, encoding="utf-8", timeout=30,
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        if result.returncode != code:
            raise AssertionError(result.stderr + result.stdout[:1200])
        return result.stdout

    def decisions(self, *items):
        note = self.root / "qa/decisions/verification.md"
        note.write_text("Synthetic review of the cited evidence.", encoding="utf-8")
        rows = [dict({"by": "fixture reviewer", "reason": "Compared actual evidence",
                      "evidence_ref": "qa/decisions/verification.md", "evidence_sha256": sha(note),
                      "at": "2026-11-20T10:00:00Z"}, **item) for item in items]
        put(self.root / "qa/decisions.json", {"baseline": "BL-001", "sut_version": self.build,
            "environment": self.env, "artifact_digest": get(self.bl)["artifact_digest"], "decisions": rows})
        return "qa/decisions.json"


def make_handover(s):
    """Synthetic equivalent of the three delivery obligations from the existing handover task."""
    reg = s.reg
    reg["project"]["name"] = "班務交接系統 · 合成驗證"
    reg["scope"].update(objective="V6 交付", **{"in": ["院內部署"], "out": ["其他部署"]})
    spec = reg["sources"][0]
    (s.root / spec["path"]).write_text("§4 派工摘要保留已決單號及設備。§5 實體派工站 DW-5 2.3 回傳收件編號。"
                                      "§6 院內提供交接單匯出。", encoding="utf-8")
    spec.update(sha256=sha(s.root / spec["path"]), version="交付條款 3.2")
    spec["readings"] = [s.f.reading_fixture(spec)]
    harness = reg["sources"][1]
    (s.root / harness["path"]).write_text("隔離站台。備妥已簽認的 T8、對端識別與路由清單。", encoding="utf-8")
    harness["sha256"] = sha(s.root / harness["path"])
    harness["readings"] = [s.f.reading_fixture(harness)]
    cases = []
    for n, (label, observe, expected) in enumerate((
            ("摘要保留已決派工", "完整摘要本文", "只列已決事項，含設備 K9 與工單 407"),
            ("實體派工站收件", "指定站台的收件紀錄", "DW-5 韌體 2.3 回傳可追溯的收件編號"),
            ("院內版匯出交接單", "部署指紋、匯出內容及路由清單", "提供已約定的匯出端點及交接單")), 1):
        if n > 1:
            for group in ("requirements", "acceptance", "risks", "scenarios", "coverage_items", "design_choices"):
                reg[group].append(json.loads(json.dumps(reg[group][0]).replace("-001", f"-00{n}")
                                             .replace("DEC-00" + str(n), "DEC-001")))
            for key in ("selected_ac_ids", "selected_risk_ids", "selected_case_ids", "selected_scenario_ids"):
                reg["scope"][key].append(reg["scope"][key][0].replace("001", f"00{n}"))
        reg["requirements"][-1]["text"] = label
        reg["acceptance"][-1].update(text=expected, oracle={"observe": observe, "when": "操作完成", "tolerance": "精確核對"})
        reg["risks"][-1].update(failure=label + "不符合交付約定", impact="無法確認交付", owner="合成測試團隊")
        reg["coverage_items"][-1]["description"] = label
        reg["scenarios"][-1]["description"] = label
        reg["design_choices"][-1].update(objective=label)
        reg["design_choices"][-1]["model_rows"][0].update(inputs="院內測試資料", expected=expected, label=label)
        case = json.loads(json.dumps(s.case).replace("-001", f"-00{n}"))
        case.update(title=label, purpose=expected)
        case["data"][0]["name"] = "fixture"
        case["environment"]["target"] = "院內合成部署"
        case["steps"][0].update(action=label, observe=observe, evidence="保留實際結果及定位")
        case["steps"][0]["checks"][0]["expected"] = expected
        if n == 2:
            case["environment"]["required_dependencies"] = [PEER]
        if n == 1:
            step = copy.deepcopy(case["steps"][0])
            step.update(n=2, action="依簽認清單核對內容")
            case["steps"][0].update(observe="傳輸狀態")
            case["steps"][0]["checks"][0]["expected"] = "請求回覆成功"
            case["steps"].append(step)
        cases.append(case)
    s.case = cases[0]
    evidence = ["部署指紋確認 V6 院內配置", "正確身分直連匯出端點回覆 404", "維護團隊簽認本版路由未實作匯出端點"]
    ids = []
    for n, observation in enumerate(evidence, 1):
        name = f"inputs/obs-{n}.md"
        (s.root / name).write_text(observation, encoding="utf-8")
        src = {"id": f"SRC-OBS{n}", "path": name, "sha256": sha(s.root / name), "locator": "whole file",
               "kind": "observation", "status": "confirmed", "observed_build": s.build, "observed_environment": s.env}
        src["readings"] = [s.f.reading_fixture(src)]
        reg["sources"].append(src)
        ids.append(src["id"])
    reg["contract_assessments"] = [{"id": "CMP-001", "clause": "§6 匯出", "ac_ids": ["AC-003"],
        "contract_ref": "SRC-SPEC", "observation_refs": ids, "status": "gap", "target_build": s.build,
        "environment": s.env, "scope_basis": "已確認條款 3.2 適用當版院內部署", "observed": "，".join(evidence),
        "owner": "維護團隊", "source_citations": [s.f.cite(k) for k in ["SRC-SPEC", *ids]]}]
    s.freeze(cases[1:])
    s.run("INCONCLUSIVE", "RUN-SUMMARY", steps=[("PASS", "HTTP 200"), ("INCONCLUSIVE", "無摘要本文，無法比對 T8")],
          text="HTTP 200")
    s.run("PASS", "RUN-OLD", "TC-002", build="V5", peer=PEER, text="V5 實體站收件")
    s.run("PASS", "RUN-MOCK", "TC-002", peer={**PEER, "mode": "simulated"}, text="固定回應 LAB-001")
    s.run("BLOCKED", "RUN-LAB", "TC-002", day=15, text="出口代理在送件前拒絕連線")
    s.run("NOT_RUN", "RUN-EXPORT", "TC-003")
    return s


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.s = Synthetic()
        self.addCleanup(self.s.f.tearDown)
        self.root = self.s.root

    def check(self, status, *expected):
        data = self.s.assess()
        self.assertEqual(data["status"], status, data["issues"])
        self.assertTrue(set(expected) <= {i["kind"] for i in data["issues"]}, data["issues"])
        return data

    def ready(self):
        return self.check("READY_FOR_REVIEW")

    def gap(self, *expected):
        return self.check("INSUFFICIENT_EVIDENCE", *expected)

    def rerun_snapshot(self, edit):
        """Build a legacy snapshot shape that today's baseline guard would no longer write."""
        b = get(self.s.bl)
        edit(b["snapshot"])
        put(self.s.registry, b["snapshot"]["registry"])
        put(self.s.tc, b["snapshot"]["cases"]["TC-001"])
        b["artifact_digest"] = qa.digest(b["snapshot"])
        for entry in [b["approval"], *b["reviews"]]:
            entry["artifact_digest"] = b["artifact_digest"]
        put(self.s.bl, b)

    def test_ready_cli_and_read_only(self):
        s = self.s
        s.freeze()
        s.run(baseline="BL-001")
        def files():
            return {p: (p.stat().st_mtime_ns, sha(p) if p.is_file() else None) for p in self.root.rglob("*")}
        before = files()
        self.assertIn("READY_FOR_REVIEW", s.cli())
        data = json.loads(s.cli("--json"))
        self.assertEqual(data["status"], "READY_FOR_REVIEW")
        self.assertEqual(data["history"][0]["baseline_id"], "BL-001")
        self.assertTrue(all(v["percent"] == 100 for v in data["coverage"].values()))
        self.assertEqual(files(), before)
        page = self.root / "測試 #1 & 50%.html"
        s.cli("--html", str(page))
        self.assertIn("READY_FOR_REVIEW", page.read_text(encoding="utf-8"))
        first = sha(page)
        s.cli("--html", str(page), code=2)
        s.cli("--html", str(s.registry), code=2)
        self.assertEqual(sha(page), first)

    def test_failure_is_valid_evidence_not_satisfaction(self):
        self.s.freeze()
        self.s.run("FAIL")
        data = self.check("NOT_READY", "product_failure")
        self.assertEqual(data["coverage"]["valid_evidence"]["numerator"], 1)
        self.assertEqual(data["coverage"]["acceptance"]["numerator"], 0)
        self.assertEqual(json.loads(self.s.cli("--json", code=3))["status"], "NOT_READY")

    def test_all_partial_states_and_exit_codes(self):
        s = self.s
        s.freeze()
        self.assertEqual(json.loads(s.cli("--json", code=4))["execution"]["NOT_RUN"], 1)
        for state in ("NOT_RUN", "BLOCKED", "INCONCLUSIVE", "IN_PROGRESS", "PASS"):
            with self.subTest(state=state):
                path = s.run(state)
                d = self.ready() if state == "PASS" else self.gap()
                self.assertEqual(d["execution"][state], 1)
                self.assertEqual(d["coverage"]["valid_evidence"]["numerator"], int(state == "PASS"))
                self.assertFalse(any(i["level"] == "blocker" for i in d["issues"]))
                path.unlink()

    def test_version_and_environment_history(self):
        s = self.s
        s.freeze()
        s.run(build="B8")
        s.run(rid="RUN-OTHER", env="other")
        data = self.gap("history", "not_run")
        self.assertEqual([r["excluded"] for r in data["history"]], [["BUILD"], ["ENVIRONMENT"]])
        self.assertEqual(data["coverage"]["execution"]["numerator"], 0)
        s.run(rid="RUN-CURRENT")
        self.assertEqual(len(self.ready()["history"]), 3)

    def test_different_baseline_with_identical_content(self):
        s = self.s
        s.freeze()
        s.f.run_tool("baseline", "--id", "BL-002", "--approval", "qa/approvals/APP-001.json")
        s.run(baseline="BL-002")
        self.assertIn("BASELINE", self.gap()["history"][0]["excluded"])
        s.run(rid="RUN-MATCH", baseline="BL-001")
        self.ready()

    def test_case_revision_or_plan_changed(self):
        s = self.s
        s.freeze()
        s.run()
        self.ready()
        put(s.tc, {**s.case, "revision": 2})
        s.run(rid="RUN-NEW")
        data = self.gap("design_changed")
        self.assertIn("CASE_REVISION", data["history"][1]["excluded"])
        self.assertEqual(data["coverage"]["valid_evidence"]["numerator"], 0)
        s.f.run_tool("start-run", "--id", "RUN-REJECT", "--case", "TC-001", "--baseline", "BL-001",
                     "--sut-version", BUILD, "--environment", ENV, ok=False)
        self.assertFalse((s.runs / "RUN-REJECT.json").exists())
        put(s.tc, s.case)
        self.ready()
        (self.root / "qa/plan.md").write_text("Updated plan", encoding="utf-8")
        self.gap("design_changed")

    def test_changed_source_not_detected_by_design_digest_alone(self):
        s = self.s
        s.freeze()
        s.run()
        self.ready()
        (self.root / "inputs/spec.md").write_text("Different contract", encoding="utf-8")
        self.assertEqual(qa.snapshot_digest(self.root), get(s.bl)["artifact_digest"])
        self.gap("design_changed")

    def test_peer_mode_identity_firmware_and_evidence(self):
        s = self.s
        s.case["environment"]["required_dependencies"] = [PEER]
        s.freeze()
        for peer in (None, {**PEER, "mode": "simulated"}, {**PEER, "target": "DW-7 / FW 2.3"},
                     {**PEER, "target": "DW-5 / FW 2.2"}, PEER):
            with self.subTest(peer=peer):
                path = s.run(peer=peer)
                if peer == PEER:
                    self.ready()
                else:
                    self.assertEqual(self.gap("dependency")["execution"]["INCONCLUSIVE"], 1)
                path.unlink()

    def test_unavailable_changed_and_empty_evidence(self):
        s = self.s
        s.freeze()
        path = s.run()
        evidence = self.root / get(path)["steps"][0]["evidence"][0]["path"]
        original = evidence.read_bytes()
        self.ready()
        evidence.unlink()
        self.gap("invalid_run")
        evidence.write_bytes(b"replacement")
        self.gap("invalid_run")
        evidence.write_bytes(original)
        self.ready()
        evidence.write_bytes(b"   ")
        row = get(path)
        for step in (row["steps"][0], row["recording_events"][0]["changes"][0]["after"]):
            step["evidence"][0]["sha256"] = sha(evidence)
        put(path, row)
        self.gap("invalid_run")

    def test_missing_case_for_ac_despite_all_runs_pass(self):
        s = self.s
        s.freeze()
        def add(snap):
            reg = snap["registry"]
            reg["scope"]["selected_ac_ids"].append("AC-002")
            reg["acceptance"].append({**reg["acceptance"][0], "id": "AC-002"})
        self.rerun_snapshot(add)
        s.run()
        d = self.gap("uncovered_ac", "uncovered_requirement")
        self.assertEqual(d["execution"]["PASS"], 1)
        self.assertEqual(d["coverage"]["design"]["percent"], 50)
        self.assertEqual(d["uncovered_acceptance"], ["AC-002"])

    def test_no_acceptance_condition_for_required_requirement(self):
        s = self.s
        s.reg["scope"]["selected_requirement_ids"] = ["REQ-001", "REQ-002"]
        s.reg["requirements"].append({**s.reg["requirements"][0], "id": "REQ-002"})
        s.freeze()
        s.run()
        d = self.gap("uncovered_requirement")
        self.assertEqual(d["coverage"]["requirements"], qa.release_metric(1, 2))
        self.assertEqual(d["uncovered_requirements"], ["REQ-002"])

    def test_no_step_assertion_even_with_case_link(self):
        self.s.freeze()
        self.rerun_snapshot(lambda snap: snap["cases"]["TC-001"]["steps"][0].update(checks=[]))
        self.s.run()
        self.assertEqual(self.gap("assertion")["coverage"]["design"]["numerator"], 0)

    def test_high_risk_remains_outstanding_and_profile_cannot_trim_scope(self):
        self.s.freeze()
        put(self.root / "qa/selections/excluded.json", {"cases": []})
        d = self.gap("risk")
        self.assertEqual(d["high_risk_unverified"], ["RISK-001"])
        self.s.run()
        self.assertEqual(self.ready()["high_risk_unverified"], [])

    def test_priority_does_not_imply_high_severity(self):
        self.s.reg["risks"][0]["severity"] = "low"
        self.s.freeze()
        self.assertEqual(self.gap()["high_risk_unverified"], [])

    def test_scoped_blockers_and_unrelated_decisions(self):
        s = self.s
        s.reg["sources"].append({**s.reg["sources"][0], "id": "SRC-OUT"})
        q = s.f.question_fixture(blocks=["release"], impact_ids=["SRC-OUT"])
        s.reg["questions"].append(q)
        s.freeze()
        s.run()
        self.ready()
        for impacted in (["ALL"], [], ["TC-001"], ["SRC-SPEC"]):
            q["impact_ids"] = impacted
            put(s.registry, s.reg)
            self.check("NOT_READY", "release_question")
        q.update(status="resolved", decision_refs=["DEC-001"])
        put(s.registry, s.reg)
        self.ready()

    def test_changing_question_scope_is_not_a_release_disposition(self):
        s = self.s
        s.reg["sources"].append({**s.reg["sources"][0], "id": "SRC-OUT"})
        q = s.f.question_fixture(blocks=["release"])
        s.reg["questions"].append(q)
        s.freeze()
        s.run()
        for stages, impacts in [([], ["TC-001"]), (["release"], ["SRC-OUT"])]:
            q.update(blocks=stages, impact_ids=impacts)
            put(s.registry, s.reg)
            self.check("NOT_READY", "release_question")
        q.update(status="resolved", decision_refs=["DEC-001"])
        put(s.registry, s.reg)
        self.ready()

    def test_unreadable_disposition_file_preserves_failure_and_other_gaps(self):
        s = self.s
        s.freeze()
        path = s.decisions()
        (s.root / path).write_bytes(b"{")
        data = s.assess(path)
        self.assertEqual(data["status"], "UNKNOWN")
        self.assertIn("not_run", [i["kind"] for i in data["issues"]])
        s.run("FAIL")
        data = s.assess(path)
        self.assertEqual(data["status"], "NOT_READY")
        self.assertEqual(data["execution"]["FAIL"], 1)
        self.assertTrue({"invalid_decisions", "product_failure"} <= {i["kind"] for i in data["issues"]})
        self.assertEqual(s.assess(s.decisions())["status"], "NOT_READY")

    def test_fail_then_pass_requires_bound_disposition(self):
        s = self.s
        s.freeze()
        old = s.run("FAIL")
        retest = s.run("PASS", rid="RUN-002", day=15)
        self.assertEqual(self.check("NOT_READY", "product_failure")["execution"]["FAIL"], 1)
        decision = dict(kind="resolved", run_id="RUN-001", retest_id="RUN-002",
                        run_sha256=sha(old), retest_sha256=sha(retest))
        for bad in ({"run_sha256": "stale"}, {"by": ""}, {"at": "2026-11-13T10:00:00Z"}, {"kind": "waive"}):
            self.assertEqual(s.assess(s.decisions({**decision, **bad}))["status"], "NOT_READY")
        doc = s.decisions(decision)
        data = json.loads(s.cli("--json", "--decisions", doc))
        self.assertEqual(len(data["history"]), 2)
        self.assertEqual(len(data["resolutions"]), 1)
        self.assertEqual(data["status"], "READY_FOR_REVIEW")
        self.check("NOT_READY")

    def test_conflicting_retests_do_not_use_filename_order(self):
        s = self.s
        s.freeze()
        s.run("PASS", rid="RUN-Z")
        s.run("BLOCKED", rid="RUN-A")
        self.assertEqual(self.gap()["execution"]["INCONCLUSIVE"], 1)
        s.run("FAIL", rid="RUN-NEXT", day=15)
        self.check("NOT_READY", "product_failure")

    def test_empty_and_unavailable_scope_through_cli(self):
        s = self.s
        data = json.loads(s.cli("--json", code=5))
        self.assertEqual(data["status"], "UNKNOWN")
        self.assertTrue(all(m["percent"] is None for m in data["coverage"].values()))
        s.freeze()
        b = get(s.bl)
        b["approval"]["case_ids"] = []
        scope = b["snapshot"]["registry"]["scope"]
        scope.update(selected_case_ids=[], selected_ac_ids=[], selected_risk_ids=[])
        b["approval"]["artifact_digest"] = b["artifact_digest"] = qa.digest(b["snapshot"])
        put(s.bl, b)
        self.assertIsNone(self.check("UNKNOWN")["coverage"]["execution"]["percent"])

    def test_optional_scope_lists_cannot_invent_ids(self):
        s = self.s
        for field in ("selected_requirement_ids", "high_risk_ids"):
            put(s.registry, {**s.reg, "scope": {**s.reg["scope"], field: ["MISSING"]}})
            self.assertIn("MISSING", s.f.run_tool("check", ok=False).stdout)
        s.freeze()
        s.run()
        self.ready()

    def test_reopened_attempt_is_not_a_fresh_pass(self):
        s = self.s
        s.freeze()
        path = s.run("FAIL")
        s.f.record_result([s.f.observation(evidence=[get(path)["steps"][0]["evidence"][0]["path"]],
                                           at="2026-11-14T10:00:01Z")], finish=True,
                          reason="Correction by operator", finished_at="2026-11-14T10:00:30Z")
        data = self.gap("invalid_run")
        self.assertEqual(data["history"][0]["corrections"][0]["before"], "FAIL")

    def test_unrelated_archived_failure_does_not_block_current_build(self):
        s = self.s
        s.freeze()
        s.run("FAIL", "RUN-OLD", build="B7")
        s.run("PASS", "RUN-CURRENT")
        self.assertEqual(self.ready()["execution"]["PASS"], 1)

    def test_legacy_schema_1_and_unknown_approval_digest(self):
        s = self.s
        s.freeze()
        s.run()
        put(self.root / ".qa-project.json", {"schema_version": 1})
        self.ready()
        b = get(s.bl)
        del b["approval"]["evidence_sha256"]
        put(s.bl, b)
        self.gap("approval")
        put(self.root / ".qa-project.json", {"schema_version": "1"})
        self.check("UNKNOWN")

    def test_damaged_records_are_never_implicitly_passed(self):
        s = self.s
        s.freeze()
        path = s.run()
        path.write_bytes(b"not json")
        self.gap("invalid_run")
        b = get(s.bl)
        put(s.bl, {**b, "id": "different"})
        self.check("UNKNOWN")
        put(s.bl, {**b, "snapshot": {}})
        self.check("UNKNOWN")

    def test_review_is_not_assumed_from_baseline(self):
        self.s.freeze()
        self.s.run()
        b = get(self.s.bl)
        b["reviews"][0]["rounds"].pop()
        put(self.s.bl, b)
        d = self.gap("review")
        self.assertEqual(d["coverage"]["reviewed"]["numerator"], 0)
        self.assertEqual(d["coverage"]["baselined"]["numerator"], 1)

    def test_multiple_requirements_share_one_case(self):
        s = self.s
        s.reg["requirements"].append({**s.reg["requirements"][0], "id": "REQ-002"})
        s.reg["acceptance"][0]["requirement_ids"].append("REQ-002")
        s.reg["risks"][0]["requirement_ids"].append("REQ-002")
        s.freeze()
        s.run()
        d = self.ready()
        self.assertEqual(d["coverage"]["requirements"], qa.release_metric(2, 2))
        self.assertEqual(d["coverage"]["execution"], qa.release_metric(1, 1))

    def test_shared_step_needs_evidence_for_each_assertion(self):
        s = self.s
        s.reg["acceptance"].append({**s.reg["acceptance"][0], "id": "AC-002", "text": "Stored output"})
        for ids in (s.reg["scope"]["selected_ac_ids"], s.case["ac_ids"], s.reg["coverage_items"][0]["ac_ids"],
                    s.reg["design_choices"][0]["ac_ids"], s.case["steps"][0]["checks"][0]["rule_refs"]):
            ids.append("AC-002")
        s.freeze()
        path = s.run()
        self.gap("shared_observation")
        items = [dict(kind="assertion", run_id="RUN-001", run_sha256=sha(path), n=1, ac_id=k,
                      path=get(path)["steps"][0]["evidence"][0]["path"]) for k in s.case["ac_ids"]]
        self.assertEqual(s.assess(s.decisions(items[0]))["coverage"]["acceptance"]["numerator"], 1)
        self.assertEqual(s.assess(s.decisions(*items))["status"], "READY_FOR_REVIEW")

    def test_accepted_review_risk_and_unapproved_exception(self):
        s = self.s
        s.freeze()
        s.run()
        b = get(s.bl)
        b["reviews"][0]["findings"] = [{"id": "F-001", "case_ids": ["TC-001"], "status": "accepted-risk",
                                        "residual_risk": "Remaining exposure", "disposition": b["approval"]}]
        put(s.bl, b)
        self.assertEqual(self.ready()["residual_risks"][0]["type"], "accepted-risk")
        b["reviews"][0]["findings"][0]["disposition"] = {}
        put(s.bl, b)
        self.assertFalse(self.gap("review_disposition")["residual_risks"])

    def test_handover_comparison_history_and_blocked_real_hardware(self):
        s = self.s
        s.build, s.env = "V6", "院內部署"
        make_handover(s)
        data = self.check("NOT_READY", "contract_gap", "dependency", "blocked", "inconclusive")
        history = {r["id"]: r for r in data["history"]}
        self.assertEqual(history["RUN-OLD"]["excluded"], ["BUILD"])
        self.assertEqual(history["RUN-MOCK"]["status"], "INCONCLUSIVE")
        self.assertEqual(history["RUN-LAB"]["status"], "BLOCKED")
        self.assertEqual([r["status"] for r in history["RUN-SUMMARY"]["steps"]], ["PASS", "INCONCLUSIVE"])
        self.assertEqual(data["execution"]["FAIL"], 0)
        self.assertEqual(data["coverage"]["acceptance"]["numerator"], 0)
        self.assertEqual([i["kind"] for i in data["issues"] if i["level"] == "blocker"], ["contract_gap"])
        (s.root / "inputs/obs-3.md").unlink()
        self.gap("contract_evidence")


if __name__ == "__main__":
    unittest.main()
