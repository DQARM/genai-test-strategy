"""Exactness, scope, offline evaluation and leakage controls for suite optimization."""
from collections import Counter
from copy import deepcopy
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import optimize as opt
from optimization import solver as s
from optimization.report import render

m, exp = opt.mut, opt.exp
HERE = Path(__file__).resolve().parent


def scenario(rows, targets="ABC"):
    return {"format": s.FORMAT, "targets": [dict(id=t, kind="risk") for t in targets],
            "cases": [dict(id=i, covers=list(links), minutes=cost) for i, links, cost in rows]}


def example():
    return m.load(HERE / "optimization/example.json")


def exhaustive(pool, count, budget, compact):
    """Independent small-pool oracle. Directly inspect every possible membership vector."""
    best = None
    for bits in itertools.product([False, True], repeat=len(pool["cases"])):
        cases = [case for case, use in zip(pool["cases"], bits) if use]
        ids = {row["id"] for row in cases}
        total = sum(row["minutes"] for row in cases)
        if len(ids) > count or total > budget:
            continue
        if any(row.get("required") and row["id"] not in ids for row in pool["cases"]):
            continue
        if any(not row.get("available", True) or set(row.get("requires", [])) - ids for row in cases):
            continue
        scores = Counter(i for row in cases for i in row["covers"])
        if any(scores[t["id"]] < t["minimum"] for t in pool["targets"]):
            continue
        metrics = [tuple(-sum(scores[t["id"]] >= cutoff for t in pool["targets"] if t["priority"] == n)
                         for n in (1, 2)) for cutoff in (1, 2)]
        price = (len(ids), total)
        key = (metrics[0], price, metrics[1], sorted(ids)) if compact else (*metrics, price, sorted(ids))
        if best is None or key < best:
            best = key
    return None if best is None else best[-1]


class ExactTests(unittest.TestCase):
    def test_fixed_seed_against_exhaustive_oracle(self):
        rng = random.Random(8417)
        for trial in range(80):
            pool = scenario([(str(i), rng.sample("ABCD", rng.randrange(3)), rng.randint(1, 5))
                             for i in range(7)], "ABCD")
            for t in pool["targets"]:
                t.update(priority=rng.randint(1, 2), minimum=rng.choice([0, 0, 0, 1, 2]))
            for j, row in enumerate(pool["cases"]):
                row.update(required=rng.random() < .07, available=rng.random() > .09,
                           requires=[str(j-1)] if j and rng.random() < .14 else [])
            count, cost = rng.randrange(8), rng.randint(1, 20)
            for compact in (True, False):
                expect = exhaustive(pool, count, cost, compact)
                got = s.solve(pool, max_cases=count, minutes=cost, compact=compact)
                self.assertEqual(expect, None if got["selected"] is None else sorted(got["selected"]), trial)

    def test_exact_counterexample_to_greedy(self):
        pool = scenario([("a", "ABCD", 1), ("b", "ABE", 2), ("c", "CDF", 2)], "ABCDEF")
        self.assertEqual(s.solve(pool)["selected"], ["b", "c"])

    def test_compact_vs_budget_and_sole_support(self):
        pool = scenario([("a", "ABC", 1), ("b", "AB", 2)])
        self.assertEqual(s.solve(pool)["singletons"], 3)
        choice = s.solve(pool, max_cases=2)
        self.assertEqual(choice["singletons"], 1)
        self.assertEqual(choice["cases"][0]["sole_targets"], ["C"])
        self.assertEqual(choice["cases"][1]["reason"], "BACKUP")
        self.assertEqual(s.solve(pool, max_cases=2, compact=True)["selected"], ["a"])

    def test_unmapped_and_dropped_are_distinct(self):
        chosen = s.solve(example(), minutes=14)
        self.assertEqual(chosen["unmapped"], ["RISK-03"])
        self.assertEqual(chosen["lost"], ["AC-02"])
        self.assertEqual(chosen["coverage"], m.rate(3, 5))
        self.assertEqual(chosen["retention"], m.rate(3, 4))
        self.assertEqual(chosen["by_kind"]["risk"], m.rate(1, 2))
        self.assertEqual(chosen["estimated_minutes"], 14)

    def test_priority_before_low_cost_breadth(self):
        pool = scenario([("a", "AB", 1), ("b", "C", 4)])
        self.assertEqual(s.solve(pool, max_cases=1)["selected"], ["a"])
        for t in pool["targets"]:
            t["priority"] = 1 if t["id"] == "C" else 5
        self.assertEqual(s.solve(pool, max_cases=1)["selected"], ["b"])
        self.assertEqual(s.solve(pool, max_cases=1, protect=["A"])["selected"], ["a"])

    def test_prerequisite_closure_precedes_required_case(self):
        pool = scenario([("Z", "", 1), ("B", "", 2), ("A", "ABC", 3)])
        pool["cases"][2].update(requires=["B"])
        pool["cases"][1].update(requires=["Z"])
        plan = s.solve(pool, keep=["A"])
        self.assertEqual(plan["selected"], ["Z", "B", "A"])
        self.assertEqual(plan["estimated_minutes"], 6)
        self.assertEqual(s.solve(pool, max_cases=2, keep=["A"])["status"], "INFEASIBLE")
        pool["cases"][0]["available"] = False
        self.assertEqual(s.solve(pool, keep=["A"])["unavailable"], ["A", "B", "Z"])

    def test_minimum_multiplicity_and_joint_infeasibility(self):
        self.assertEqual(s.solve(example(), minutes=13)["status"], "INFEASIBLE")
        self.assertEqual(s.solve(example(), protect=["RISK-03"])["status"], "INFEASIBLE")
        result = s.solve(example(), minutes=18)
        self.assertIn("TC-05", result["selected"])
        self.assertEqual([c["id"] for c in result["cases"] if c["at_minimum"]], ["TC-02", "TC-03"])

    def test_missing_cost_never_free(self):
        pool = scenario([("a", "AB", 1), ("b", "C", None)])
        self.assertIsNone(s.solve(pool)["estimated_minutes"])
        self.assertEqual(s.solve(pool, minutes=5)["status"], "UNKNOWN_DURATION")
        pool["cases"][1]["available"] = False
        self.assertEqual(s.solve(pool, minutes=5)["lost"], ["C"])

    def test_fractional_minute_boundary(self):
        pool = scenario([("a", "AB", .1), ("b", "C", .2)])
        self.assertEqual(s.solve(pool, minutes=.3)["coverage"], m.rate(3, 3))
        self.assertEqual(s.solve(pool, minutes=.299)["lost"], ["C"])

    def test_zero_budget_empty_scope_excluded_pool(self):
        self.assertEqual(s.solve(example(), max_cases=0)["status"], "INFEASIBLE")
        pool = scenario([("a", "ABC", 2)])
        self.assertEqual(s.solve(pool, max_cases=0)["coverage"], m.rate(0, 3))
        pool["cases"][0]["available"] = False
        self.assertEqual(s.solve(pool)["status"], "NO_DATA")
        self.assertIsNone(s.solve(scenario([], ""))["original"]["coverage"]["percent"])

    def test_duplicate_targets_do_not_make_cases_interchangeable(self):
        pool = scenario([("A", "ABC", 1), ("B", "CAB", 1)])
        result = s.solve(pool, keep=["B"])
        self.assertEqual(result["selected"], ["B"])
        self.assertEqual(result["cases"][1]["same_coverage"], ["A"])
        self.assertEqual(result["cases"][1]["reason"], "REQUIRED")

    def test_deterministic_tie_and_no_mutation(self):
        pool = scenario([("b", "ABC", 1), ("a", "ABC", 1)])
        snapshot = deepcopy(pool)
        self.assertEqual(s.solve(pool)["selected"], ["a"])
        self.assertEqual(pool, snapshot)
        pool["cases"].reverse()
        self.assertEqual(s.solve(pool)["selected"], ["a"])

    def test_no_silent_greedy_fallback(self):
        with patch.object(s, "MAX_WORK", 4):
            result = s.solve(scenario([("a", "AB", 1), ("b", "BC", 1)]))
            self.assertEqual(result["status"], "LIMIT_EXCEEDED")
            self.assertIsNone(result["selected"])

    def test_data_validation(self):
        for change in (dict(id="TC-02"), dict(minutes=True), dict(minutes=0), dict(minutes=1.00001),
                       dict(minutes=float("inf")), dict(minutes=float("nan")), dict(covers=["X"]),
                       dict(covers=["AC-01"]*2), dict(requires=["TC-02"]), dict(available=1),
                       dict(requires=["missing"]), dict(script="untrusted")):
            data = example()
            data["cases"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                s.solve(data)
        for args in [dict(minutes=-1), dict(max_cases=True), dict(max_cases=-1),
                     dict(keep=["?"]), dict(protect=["missing"])]:
            with self.assertRaises(ValueError):
                s.solve(example(), **args)

    def test_reject_partial_priorities_and_duplicate_target(self):
        for change in (dict(id="AC-01"), dict(minimum=-1), dict(priority=True), dict(kind="unknown")):
            data = example()
            data["targets"][0].update(change)
            with self.assertRaises(ValueError):
                s.solve(data)
        data = example()
        del data["targets"][1]["priority"]
        with self.assertRaises(ValueError):
            s.solve(data)


def control(frozen, product="fees", change=None):
    """Synthetic indicator for CLI tests, unrelated to the private challenges."""
    p = m.PRODUCTS[product]
    reference = [p.reference(x) for x in p.domain()]
    observed = deepcopy(reference)
    if change:
        observed = [p.execute(x, change) for x in p.domain()]
    else:
        observed[0]["status"] = 202
    info = dict(id="DEMO", product=product, domain_size=len(observed), domain_sha256=m.digest(observed),
                changes=[[i, v] for i, v in enumerate(observed) if v != reference[i]])
    payload = dict(format="held-out-observations-v1", frozen_sha256=frozen["sha256"], rows=[info])
    return dict(payload, sha256=m.digest(payload))


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = exp.benchmark()
        cls.known = {r["name"]: r for r in cls.frozen["plans"]}
        cls.designs = {b: m.unpack(m.load(m.BANK / (b + ".json"))) for b in ("first", "short")}

    def test_compact_preserves_known_but_weakens_backup(self):
        self.assertEqual(self.known["compact"]["known"], self.known["full"]["known"])
        self.assertLess(len(self.known["compact"]["selected"]), len(self.known["full"]["selected"]))
        self.assertGreater(self.known["compact"]["singletons"], self.known["full"]["singletons"])
        self.assertTrue(self.known["prefix"]["lost"])

    def test_budget_and_separate_design_namespaces(self):
        self.assertEqual(self.known["short"]["batch"], "short")
        self.assertEqual(self.known["prefix"]["batch"], "first")
        self.assertLessEqual(self.known["time"]["minutes"], self.known["full"]["minutes"] / 2)
        self.assertNotEqual(self.known["diverse"]["selected"], self.known["budget"]["selected"])

    def test_frozen_cannot_see_holdout(self):
        snapshot = deepcopy(self.frozen)
        private = control(snapshot)
        result = exp.assess(snapshot, private)
        self.assertTrue(all(r["holdout"] == m.rate(0, 1) and r["retained"] == m.rate(0, 0)
                            for r in result["plans"]))
        self.assertEqual(snapshot, self.frozen)
        self.assertNotIn("DEMO", json.dumps(snapshot))

    def test_detection_from_observations_not_claimed_hit(self):
        info = control(self.frozen)["rows"][0]
        p = m.PRODUCTS["fees"]
        observed = [p.reference(x) for x in p.domain()]
        observed[1]["status"] = 202
        info.update(changes=[[1, observed[1]]], domain_sha256=m.digest(observed))
        results = exp.score_rows(self.frozen, [info], self.designs)
        self.assertEqual(results[0]["detected"]["DEMO"], ["fees/TC-01"])
        self.assertEqual(results[2]["missed"], ["DEMO"])
        self.assertEqual(results[2]["lost_vs_full"], ["DEMO"])

    def test_invalid_observation_contract(self):
        row = control(self.frozen)["rows"][0]
        for change in (dict(id="F03"), dict(domain_size=1), dict(domain_sha256="other"),
                       dict(changes=[]), dict(changes=[[99, {}]]), dict(changes=row["changes"]*2),
                       dict(changes=[[-1, row["changes"][0][1]]]), dict(killed_by=["TC-01"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                exp.score_rows(self.frozen, [{**row, **change}], self.designs)
        with self.assertRaises(ValueError):
            exp.score_rows(self.frozen, [], self.designs)

    def test_renamed_public_and_repeated_behaviors_rejected(self):
        with self.assertRaisesRegex(ValueError, "previously known"):
            exp.score_rows(self.frozen, control(self.frozen, change="F03")["rows"], self.designs)
        row = control(self.frozen)["rows"][0]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            exp.score_rows(self.frozen, [row, dict(row, id="new")], self.designs)

    def test_modified_plan_and_missing_binding_rejected(self):
        edited = deepcopy(self.frozen)
        edited["plans"][0]["selected"].pop()
        data = control(self.frozen)
        with patch.object(exp, "benchmark", return_value=self.frozen):
            with self.assertRaises(ValueError):
                exp.assess(edited, data)
            data["frozen_sha256"] = "changed"
            with self.assertRaises(ValueError):
                exp.assess(self.frozen, data)

    def test_unverified_public_results_rejected(self):
        with self.assertRaises(ValueError):
            exp.build({"status": "NOT_RUN"})

    def test_unknown_type_or_same_as_original_observation_rejected(self):
        row = control(self.frozen)["rows"][0]
        ref = m.PRODUCTS["fees"].reference(next(m.PRODUCTS["fees"].domain()))
        for value in (ref, dict(ref, free=1), dict(ref, status=202.0)):
            with self.assertRaises(ValueError):
                exp.score_rows(self.frozen, [dict(row, changes=[[0, value]])], self.designs)


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.pool = self.root / "估時 空白 #1.json"
        m.save(self.pool, example())

    def cli(self, *args, code=0):
        process = subprocess.run([sys.executable, "-X", "utf8", str(HERE/"optimize.py"), *args],
                                 capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(process.returncode, code, process.stdout + process.stderr)
        return process.stdout

    def test_time_limit_and_exit_codes(self):
        args = ["plan", "--pool", self.pool, "--json"]
        result = json.loads(self.cli(*args, "--minutes", "14"))
        self.assertEqual(result["status"], "OPTIMAL")
        self.assertEqual(json.loads(self.cli(*args, "--minutes", "10", code=3))["status"], "INFEASIBLE")
        self.cli(*args, "--minutes", "nan", code=2)
        self.cli(*args, "--max-cases", "-1", code=2)
        self.cli(*args, "--protect", "RISK-03", code=3)

    def test_json_html_exclusive_and_read_only(self):
        original = self.pool.read_bytes()
        html, out = self.root / "檢查 #1 & 50%.html", self.root / "plan.json"
        self.cli("plan", "--pool", self.pool)
        self.assertEqual(list(self.root.iterdir()), [self.pool])
        raw = self.cli("plan", "--pool", self.pool, "--json", "--html", html, "--out", out)
        self.assertEqual(json.loads(raw), m.load(out))
        self.assertEqual(render(m.load(out)), html.read_text(encoding="utf8"))
        self.cli("plan", "--pool", self.pool, "--out", self.pool, code=2)
        self.cli("plan", "--html", html, code=2)
        self.assertEqual(original, self.pool.read_bytes())

    def test_unknown_or_nondata_input(self):
        for raw in ('{}', '{"cases":[],"cases":[]}', '{"format":"mutation-report-v1"}', '{"cases":[null]}'):
            self.pool.write_text(raw, encoding="utf8")
            self.cli("plan", "--pool", self.pool, code=2)

    def test_escaped_case_content_and_no_external_resource(self):
        payload = example()
        payload["cases"][0]["note"] = "</script><img src=x><script>window.injected=true</script>"
        data = s.solve(payload)
        data["source"] = {"scope": "test"}
        html = render(data)
        self.assertNotIn("<img", html)
        self.assertEqual(html.count("<script>"), 1)
        self.assertNotIn("http://", html)
        self.assertNotIn("innerHTML", html)

    def test_freeze_and_assess_from_disk(self):
        path, data = self.root / "frozen.json", self.root / "control.json"
        self.cli("freeze", "--out", path)
        frozen = m.load(path)
        m.save(data, control(frozen))
        result = json.loads(self.cli("assess", path, data, "--json"))
        self.assertEqual(result["frozen_sha256"], frozen["sha256"])
        self.assertTrue(all(p["holdout"]["denominator"] == 1 for p in result["plans"]))
        self.cli("plan", "--pool", data, code=2)

    def test_selection_round_trip_cannot_promote_blocked_or_out_of_scope(self):
        sys.path.insert(0, str(HERE.parent / "scripts"))
        try:
            from test_qa_project import WorkflowTests
        finally:
            sys.path.pop(0)
        fixture = WorkflowTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.selection_fixture()
        raw = fixture.run_tool("select-cases", "--changed", "REQ-001", "--tag", "smoke",
                               "--budget-minutes", "30").stdout
        before = m.sha(fixture.root / "qa/registry.json")
        self.pool.write_text(raw, encoding="utf8")
        result = json.loads(self.cli("plan", "--selection", self.pool, "--json"))
        self.assertEqual(result["minutes"], 30)
        self.assertEqual(result["selected"], ["TC-001"])
        self.assertEqual(result["unavailable"], ["TC-002", "TC-003"])
        self.assertEqual(result["source"]["excluded"][0]["case_id"], "TC-004")
        self.assertEqual(before, m.sha(fixture.root / "qa/registry.json"))
        self.assertEqual(result["source"]["selection_sha256"], m.digest(json.loads(raw)))

    def test_ready_but_blocked_and_riskless_cases(self):
        row = dict(case_id="TC-1", risk_ids=["RISK-1"], blockers=["Q-1"], estimated_minutes=20,
                   in_design_scope=True, status="ready")
        data = dict(kind="execution-selection-proposal", schema_version=1, artifact_digest="demo",
                    uncovered_selected_risk_ids=["RISK-2"], cases=[
                        row, dict(row, case_id="TC-2", risk_ids=[], blockers=[])])
        proposal = s.solve(opt.from_selection(data))
        self.assertEqual(proposal["selected"], ["TC-2"])
        self.assertEqual(proposal["unavailable"], ["TC-1"])
        self.assertEqual(proposal["unmapped"], ["RISK-2"])
        self.assertEqual(proposal["lost"], ["RISK-1"])
        data["schema_version"] = True
        with self.assertRaises(ValueError):
            opt.from_selection(data)

    def test_default_cli_respects_case_and_target(self):
        plan = json.loads(self.cli("plan", "--max-cases", "16", "--conditions", "--keep", "fees/TC-01",
                                   "--protect", "L01", "--json"))
        self.assertIn("fees/TC-01", plan["selected"])
        self.assertNotIn("L01", plan["lost"])
        self.assertIn("condition", plan["by_kind"])


if __name__ == "__main__":
    unittest.main()
