"""Offline source analysis with actual registered bytes, baselines and disposable observations."""
import copy
import json
import unittest

import qa_project as qa
from test_release import Synthetic, get, make_handover, put, sha


def origin(note, *parents, assumptions=()):
    return {"method": "generated" if parents else "original", "parents": list(parents),
            "note": note, "assumptions": list(assumptions)}


def register(s, sid, text, *parents, kind="harness", assumptions=()):
    path = "inputs/" + sid + " 測試 & 50%.txt"
    (s.root / path).write_text(text, encoding="utf-8")
    src = {"id": sid, "kind": kind, "status": "confirmed", "locator": "完整合成文件",
           "path": path, "sha256": sha(s.root / path), "version": "1",
           "lineage": origin("合成產生紀錄 " + sid, *parents, assumptions=assumptions)}
    src["readings"] = [s.f.reading_fixture(src)]
    s.reg["sources"].append(src)
    return src


def control(s):
    s.reg["sources"][0]["lineage"] = origin("已簽認的產品承諾")
    register(s, "SRC-IMPL", "實作紀錄：輸出狀態由模組設定。")
    register(s, "SRC-TEST", "測試人員設計的狀態轉移步驟。")
    check = s.case["steps"][0]["checks"][0]
    check["source_roles"] = {"implementation": ["SRC-IMPL"], "test": ["SRC-TEST"], "expected": ["SRC-SPEC"]}
    return check


def demo(s):
    """Four assertions on one agreed control output. Do not turn a shared root into a veto."""
    s.reg["project"]["name"] = "設備輸出控制 · 合成驗證"
    check = control(s)
    s.reg["sources"][-1]["lineage"]["note"] = '合成案例 <img src="x" onerror="window.unsafe=1"> </script>'
    register(s, "SRC-MANUAL", "介面手冊記載成功後輸出 ON。", kind="normative")
    register(s, "SRC-API", "OpenAPI 的成功回應範例為 ON。", "SRC-MANUAL")
    register(s, "SRC-MOCK", "對端模擬程式固定回應 ON。", "SRC-API")
    register(s, "SRC-GEN", "產生的測試查核狀態欄位。", "SRC-API")
    register(s, "SRC-ORACLE", "由回應範例擷取的參照值 ON。", "SRC-API")
    register(s, "SRC-MODULE", "依預設初態開發的模組。", assumptions=["DEFAULT-OFF"])
    register(s, "SRC-BENCH", "另一份測試台操作文件。", assumptions=["DEFAULT-OFF"])
    checks = s.case["steps"][0]["checks"]
    checks.append(copy.deepcopy(check))
    check["source_roles"] = {"implementation": ["SRC-MOCK"], "test": ["SRC-GEN"], "expected": ["SRC-ORACLE"]}
    checks.append({**check, "source_roles": {"implementation": ["SRC-MODULE"], "test": ["SRC-BENCH"],
                                             "expected": ["SRC-SPEC"]}})
    checks.append({k: v for k, v in check.items() if k != "source_roles"})
    s.freeze()
    s.run(baseline="BL-001", text="Synthetic observation: output ON")


class SameSourceTests(unittest.TestCase):
    def setUp(self):
        self.s = s = Synthetic()
        self.addCleanup(s.f.tearDown)
        self.check = control(s)
        self.roles = self.check["source_roles"]
        self.impl, self.test = s.reg["sources"][-2:]

    def analyze(self):
        return qa.source_analysis(self.s.root, {"registry": self.s.reg, "cases": {"TC-001": self.s.case}}, [])

    def row(self, status):
        data = self.analyze()
        self.assertFalse(data["problems"])
        self.assertEqual(data["counts"][status], 1, data["assertions"])
        return data["assertions"][0]

    def test_matching_normative_rule_and_expected_is_not_itself_a_trap(self):
        row = self.row("DISTINCT_ROOTS")
        self.assertEqual(row["cross_check_candidates"], ["SRC-SPEC"])
        self.assertEqual(row["roots"]["expected"], ["SRC-SPEC"])
        self.assertEqual(row["decision_refs"], ["DEC-001"])
        self.assertFalse(row["observations"])

    def test_direct_implementation_oracle_reuse(self):
        self.roles["expected"] = ["SRC-IMPL"]
        result = self.row("SAME_SOURCE")
        self.assertTrue(any(p["left"] == "implementation" and p["right"] == "expected"
                            and p["status"] == "SAME_SOURCE" for p in result["pairs"]))
        self.assertEqual(result["cross_check_candidates"], ["SRC-SPEC"])

    def test_different_bytes_common_grandparent_and_real_alternative(self):
        s = self.s
        register(s, "SRC-DOC", "Endpoint manual")
        register(s, "SRC-API", "Generated OpenAPI", "SRC-DOC")
        register(s, "SRC-STUB", "Generated simulator", "SRC-API")
        register(s, "SRC-CASES", "Generated tests", "SRC-API")
        self.roles.update(implementation=["SRC-STUB"], test=["SRC-CASES"])
        row = self.row("SAME_SOURCE")
        match = next(m for p in row["pairs"] for m in p["matches"] if m["value"] == "SRC-DOC")
        self.assertEqual(match["left_path"], ["SRC-STUB", "SRC-API", "SRC-DOC"])
        self.assertEqual(match["right_path"], ["SRC-CASES", "SRC-API", "SRC-DOC"])
        self.assertEqual(row["cross_check_candidates"], ["SRC-SPEC"])
        self.assertEqual(len({x["sha256"] for x in s.reg["sources"]}), len(s.reg["sources"]))

    def test_diamond_graph_uses_unique_roots_and_retains_all_edges(self):
        register(self.s, "SRC-B", "B", "SRC-IMPL")
        register(self.s, "SRC-C", "C", "SRC-IMPL")
        self.test["lineage"] = origin("two inputs", "SRC-C", "SRC-B")
        data = self.analyze()
        self.assertEqual(data["sources"]["SRC-TEST"]["parents"], ["SRC-B", "SRC-C"])
        self.assertEqual(self.row("SAME_SOURCE")["roots"]["test"], ["SRC-IMPL"])
        self.assertEqual(data, self.analyze())

    def test_same_bytes_with_different_ids_and_paths(self):
        register(self.s, "SRC-DUP", (self.s.root / self.impl["path"]).read_text(encoding="utf-8"))
        self.test["lineage"] = origin("generated by duplicate", "SRC-DUP")
        row = self.row("SAME_SOURCE")
        self.assertIn(self.impl["sha256"], [m["value"] for p in row["pairs"] for m in p["matches"]])
        self.assertNotEqual(self.impl["path"], self.s.reg["sources"][-1]["path"])

    def test_shared_assumption_requires_explicit_matching_ids(self):
        self.impl["lineage"]["assumptions"] = ["initial-state"]
        self.test["lineage"]["assumptions"] = ["different-initial-state"]
        self.row("DISTINCT_ROOTS")
        self.test["lineage"]["assumptions"] = ["initial-state"]
        row = self.row("SHARED_ASSUMPTION")
        self.assertIn("initial-state", str(row["pairs"]))

    def test_no_parent_metadata_never_implies_independence(self):
        self.row("DISTINCT_ROOTS")
        del self.test["lineage"]
        self.assertIn("SRC-TEST: UNRECORDED", self.row("UNKNOWN")["problems"])
        self.check.pop("source_roles")
        row = self.row("UNKNOWN")
        self.assertEqual(row["missing_roles"], ["implementation", "test", "expected"])
        self.assertEqual(row["roles"]["rule"], ["SRC-SPEC"])

    def test_missing_and_malformed_relationships(self):
        for bad in ({"parents": []}, "original", [], origin("missing", "SRC-NO"),
                    origin("duplicate", "SRC-IMPL2", "SRC-IMPL2"), origin("bad", None),
                    {**origin("unsupported"), "typo": "parent"}, {**origin("orphan"), "method": "generated"}):
            with self.subTest(data=bad):
                self.test["lineage"] = bad
                self.assertTrue(self.row("UNKNOWN")["problems"])
        self.test["lineage"] = origin("restored")
        self.row("DISTINCT_ROOTS")

    def test_cycles_are_visible_and_local(self):
        register(self.s, "SRC-LOOP", "Cycle", "SRC-LOOP")
        self.row("DISTINCT_ROOTS")
        self.test["lineage"] = origin("cycle", "SRC-LOOP")
        self.assertIn("CYCLE", str(self.row("UNKNOWN")["problems"]))
        self.test["lineage"] = origin("self", "SRC-TEST")
        self.assertIn("CYCLE", str(self.row("UNKNOWN")["problems"]))

    def test_shared_fact_does_not_hide_unknown_branch(self):
        self.test["lineage"] = origin("partial ancestry", "SRC-IMPL", "SRC-NONE")
        row = self.row("SAME_SOURCE")
        self.assertIn("SRC-NONE: MISSING_SOURCE", row["problems"])
        self.assertEqual(row["cross_check_candidates"], [])

    def test_invalid_roles_are_diagnostics_not_an_approval(self):
        for bad in (None, False, [], {"oracle": ["SRC-TEST"]}, {**self.roles, "test": "SRC-TEST"},
                    {**self.roles, "test": ["SRC-TEST", "SRC-TEST"]}, {**self.roles, "test": [7]}):
            with self.subTest(bad=bad):
                self.check["source_roles"] = bad
                self.assertTrue(self.row("UNKNOWN")["problems"])

    def test_changed_missing_empty_and_unread_sources(self):
        s = self.s
        path = s.root / self.impl["path"]
        before = path.read_bytes()
        self.row("DISTINCT_ROOTS")
        path.write_bytes(b"new version")
        self.assertIn("HASH_UNVERIFIED", str(self.row("UNKNOWN")["problems"]))
        path.unlink()
        self.row("UNKNOWN")
        path.write_bytes(before)
        self.row("DISTINCT_ROOTS")
        self.impl["readings"] = []
        self.row("UNKNOWN")
        path.write_text("   ", encoding="utf-8")
        self.impl.update(sha256=sha(path), readings=[s.f.reading_fixture(self.impl)])
        self.assertIn("HASH_UNVERIFIED", str(self.row("UNKNOWN")["problems"]))

    def test_mixed_oracle_basis_reuses_existing_reference_refs(self):
        self.s.reg["acceptance"][0]["oracle"]["reference_refs"] = ["SRC-IMPL"]
        row = self.row("SAME_SOURCE")
        self.assertEqual(row["roles"]["expected"], ["SRC-IMPL", "SRC-SPEC"])

    def test_legacy_contract_derivation_and_contradictory_claim(self):
        del self.test["lineage"]
        self.s.reg["contract_assessments"] = [{"id": "CMP-A", "ac_ids": ["AC-001"],
                                             "contract_ref": "SRC-SPEC", "derived_refs": ["SRC-TEST"]}]
        self.assertEqual(self.row("SAME_SOURCE")["roots"]["test"], ["SRC-SPEC"])
        self.test["lineage"] = origin("original claimed")
        self.assertIn("CONTRACT_LINEAGE_CONFLICT", str(self.row("SAME_SOURCE")["problems"]))

    def test_unrelated_assessment_does_not_supply_an_oracle(self):
        self.s.reg["contract_assessments"] = [{"id": "CMP-OUT", "ac_ids": ["AC-OUT"],
                                             "contract_ref": "SRC-SPEC", "derived_refs": ["SRC-HARNESS"]}]
        self.assertFalse(self.row("DISTINCT_ROOTS")["comparisons"])

    def test_rule_changes_and_multiple_assertions_are_separate(self):
        self.s.reg["acceptance"].append({**self.s.reg["acceptance"][0], "id": "AC-002"})
        self.s.reg["acceptance"].append({**self.s.reg["acceptance"][0], "id": "AC-003"})
        self.s.case["steps"][0]["checks"].append({**self.check, "rule_refs": ["AC-002"],
                                               "source_roles": {**self.roles, "expected": ["SRC-IMPL"]}})
        data = self.analyze()
        self.assertEqual([(r["ac_id"], r["check"], r["status"]) for r in data["assertions"]],
                         [("AC-001", 1, "DISTINCT_ROOTS"), ("AC-002", 2, "SAME_SOURCE"), ("AC-003", None, "UNKNOWN")])

    def test_no_cross_check_candidate_if_observation_has_same_upstream(self):
        self.roles["observation"] = ["SRC-OBS"]
        obs = register(self.s, "SRC-OBS", "Independent record", kind="observation")
        self.assertEqual(self.row("DISTINCT_ROOTS")["cross_check_candidates"], ["SRC-SPEC"])
        obs["lineage"] = origin("derived output", "SRC-SPEC")
        self.assertEqual(self.row("SAME_SOURCE")["cross_check_candidates"], [])

    def test_multiple_criteria_on_one_assertion_share_only_declared_roles(self):
        self.s.reg["acceptance"].append({**self.s.reg["acceptance"][0], "id": "AC-002",
                                          "source_refs": ["SRC-TEST"]})
        self.check["rule_refs"] = ["AC-002", "AC-001"]
        rows = self.analyze()["assertions"]
        self.assertEqual([(r["check"], r["ac_id"], r["status"]) for r in rows],
                         [(1, "AC-001", "DISTINCT_ROOTS"), (1, "AC-002", "SAME_SOURCE")])

    def test_no_positive_inference_from_incomplete_design(self):
        self.assertTrue(self.row("DISTINCT_ROOTS")["cross_check_candidates"])
        del self.roles["implementation"]
        self.assertFalse(self.row("UNKNOWN")["cross_check_candidates"])
        self.roles["implementation"] = ["SRC-IMPL"]
        self.impl["lineage"] = None
        self.assertIn("SRC-IMPL: INVALID_LINEAGE", self.row("UNKNOWN")["problems"])

    def test_non_normative_expected_needs_human_review(self):
        self.roles["expected"] = ["SRC-OBS"]
        register(self.s, "SRC-OBS", "prior output", kind="observation")
        self.assertIn("CHECK_ORACLE_AUTHORITY", str(self.row("UNKNOWN")["problems"]))

    def test_offline_cli_no_writes_and_baseline_frozen(self):
        s = self.s
        s.freeze()
        s.run()
        def files():
            return {p: (p.stat().st_mtime_ns, sha(p)) for p in s.root.rglob("*") if p.is_file()}
        before = files()
        current = s.f.run_tool("same-source", "--json")
        self.assertIn("DISTINCT_ROOTS", s.f.run_tool("same-source").stdout)
        self.assertEqual(json.loads(current.stdout)["assertions"][0]["reviews"][0]["independence"], "human")
        self.assertEqual(files(), before)
        self.roles["expected"] = ["SRC-IMPL"]
        put(s.tc, s.case)
        now = json.loads(s.f.run_tool("same-source", "--json").stdout)
        old = json.loads(s.f.run_tool("same-source", "--json", "--baseline", "BL-001").stdout)
        self.assertEqual(now["counts"]["SAME_SOURCE"], 1)
        self.assertEqual(now["assertions"][0]["reviews"], [])
        self.assertEqual(old["counts"]["DISTINCT_ROOTS"], 1)
        self.assertTrue(old["assertions"][0]["reviews"])
        self.assertNotEqual(now["artifact_digest"], old["artifact_digest"])

    def test_empty_corrupt_baseline_and_malformed_input(self):
        s = self.s
        s.freeze()
        for name in ("BL-MISSING", "BL-001"):
            if name == "BL-001":
                bl = get(s.bl)
                bl["snapshot"]["registry"]["project"]["name"] = "other"
                put(s.bl, bl)
            p = s.f.run_tool("same-source", "--baseline", name, "--json", ok=False)
            self.assertEqual(p.returncode, 5)
            self.assertTrue(json.loads(p.stdout)["problems"])
        s.registry.write_text("{", encoding="utf-8")
        self.assertEqual(s.f.run_tool("same-source", "--json", ok=False).returncode, 5)
        self.assertEqual(s.f.run_tool("same-source", "--baseline", "../elsewhere", ok=False).returncode, 2)

    def test_html_escaped_data_and_exclusive_create(self):
        s = self.s
        self.impl["lineage"]["note"] = '</script><img src="x" onerror="window.unsafe=1">'
        put(s.registry, s.reg)
        put(s.tc, s.case)
        page = s.root / "同源 & #10 %.html"
        data = json.loads(s.f.run_tool("same-source", "--json", "--html", str(page)).stdout)
        self.assertEqual(data["counts"]["DISTINCT_ROOTS"], 1)
        text = page.read_text(encoding="utf-8")
        self.assertNotIn("<img", text)
        self.assertIn("&lt;img", text)
        first = sha(page)
        self.assertEqual(s.f.run_tool("same-source", "--html", str(page), ok=False).returncode, 2)
        self.assertEqual(first, sha(page))

    def test_release_evidence_reused_as_oracle_and_old_build_excluded(self):
        s = self.s
        s.freeze()
        original = (s.root / "inputs/spec.md").read_text(encoding="utf-8")
        s.run(rid="RUN-OLD", build="B7", text=original)
        s.run(text=original)
        report = s.assess()
        self.assertEqual(report["status"], "READY_FOR_REVIEW")
        row = report["same_source"]["assertions"][0]
        self.assertEqual(row["status"], "SAME_SOURCE")
        self.assertEqual([o["run_id"] for o in row["observations"]], ["RUN-001"])
        self.assertIn("run", [p["right"] for p in row["pairs"]])
        self.assertFalse(row["cross_check_candidates"])

    def test_dependency_issue_does_not_turn_into_source_confirmation(self):
        s = self.s
        self.roles["observation"] = ["SRC-PROBE"]
        src = register(s, "SRC-PROBE", "captured result", kind="observation")
        src.update(observed_build="B7", observed_environment=s.env)
        s.freeze()
        s.run("IN_PROGRESS")
        report = s.assess()
        self.assertEqual(report["status"], "INSUFFICIENT_EVIDENCE")
        row = report["same_source"]["assertions"][0]
        self.assertIn("OBSERVATION_SCOPE", str(row["problems"]))
        self.assertEqual(row["observations"], [])

    def test_advice_preserves_real_fail_and_coverage(self):
        self.roles["expected"] = ["SRC-IMPL"]
        self.s.freeze()
        self.s.run("FAIL")
        report = self.s.assess()
        self.assertEqual(report["status"], "NOT_READY")
        self.assertEqual(report["execution"]["FAIL"], 1)
        self.assertEqual(report["same_source"]["counts"]["SAME_SOURCE"], 1)
        self.assertEqual(report["coverage"]["valid_evidence"]["numerator"], 1)
        self.assertEqual([i["kind"] for i in report["issues"] if i["level"] == "blocker"], ["product_failure"])


class SourceIntegrationTests(unittest.TestCase):
    def test_case_15_handover_preserves_blocker_without_guessing_origins(self):
        s = Synthetic("V6", "院內部署")
        self.addCleanup(s.f.tearDown)
        make_handover(s)
        d = s.assess()
        self.assertEqual(d["status"], "NOT_READY")
        self.assertEqual(d["same_source"]["counts"]["UNKNOWN"], 4)
        rows = d["same_source"]["assertions"]
        self.assertEqual(rows[-1]["comparisons"], ["CMP-001"])
        self.assertEqual(rows[-1]["roles"]["observation"], ["SRC-OBS1", "SRC-OBS2", "SRC-OBS3"])
        self.assertEqual(rows[2]["observations"], [])
        self.assertEqual([r["status"] for r in rows[:2] for r in r["observations"]], ["PASS", "INCONCLUSIVE"])

    def test_all_four_states_and_no_veto(self):
        s = Synthetic()
        self.addCleanup(s.f.tearDown)
        demo(s)
        report = json.loads(s.cli("--json"))
        self.assertEqual(report["status"], "READY_FOR_REVIEW")
        self.assertEqual(report["same_source"]["counts"], dict.fromkeys(qa.SOURCE_STATES, 1))
        self.assertEqual(report["issues"], [])


if __name__ == "__main__":
    unittest.main()
