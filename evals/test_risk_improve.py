"""Policy matching, exact budget, first-attempt integrity and offline report controls."""
from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from improvement import planning, risk, risk_cmd, risk_lab, trial
from test_improve import command

m = risk.m


def fixture(name="gateway"):
    return m.load(risk_cmd.EXAMPLES / (name + ".json"))


def row(result, key):
    return next(x for x in result["targets"] if x["id"] == key)


def target(key, values, minimum=1):
    return dict(id=key, kind="risk", basis="合成測試依據", minimum=minimum,
                rules=[dict(input=dict(value=v), expect=dict(ok=True)) for v in values])


def suite():
    return dict(format=risk.FORMAT, scope="示範", targets=[target("A", [1, 3]), target("B", [2, 3])],
                cases=[dict(id=c, input=dict(value=v), expect=dict(ok=True), minutes=n)
                       for c, v, n in (("one", 1, 2), ("two", 2, 3), ("both", 3, 9))],
                original=["one", "two"], proposed=["one"])


class ComparisonTests(unittest.TestCase):
    def test_no_dropping_mandatory_risk_to_fit_budget(self):
        report = risk.evaluate(fixture())
        self.assertEqual(report["status"], "BUDGET_SHORTFALL")
        self.assertIsNone(report["recommendation"])
        self.assertEqual(report["original"]["coverage"], m.rate(6, 6))
        self.assertEqual(report["proposed"]["coverage"], m.rate(3, 6))
        self.assertEqual(report["proposed"]["missing"], {"BOUND-01": 1, "BUG-17": 1, "HW-01": 1})
        self.assertEqual(report["budget"]["extra_cases"], 1)
        self.assertEqual(report["budget"]["minimum_minutes"], 14)
        self.assertIsNone(report["budget"]["extra_minutes"])

    def test_valid_repair_includes_setup_and_replays(self):
        data = fixture()
        before = deepcopy(data)
        report = risk.evaluate(data, cap=5)
        self.assertEqual(data, before)
        self.assertEqual(report["status"], "REPAIR_AVAILABLE")
        chosen = report["recommendation"]["ids"]
        self.assertLess(chosen.index("LAB"), chosen.index("TC-REAL"))
        self.assertNotIn("AI-SIM", chosen)
        self.assertEqual(report["recommendation"]["coverage"], m.rate(6, 6))
        self.assertEqual(set(report["omit"]), {"AI-101", "AI-SIM"})
        data["proposed"] = chosen
        self.assertEqual(risk.evaluate(data, cap=5)["status"], "PROTECTED")

    def test_meeting_policy_never_trims_existing_proposal(self):
        data = dict(suite(), proposed=["two", "one", "both"])
        r = risk.evaluate(data)
        self.assertEqual(r["status"], "PROTECTED")
        self.assertEqual(r["budget"]["minimum_cases"], 1)
        self.assertEqual(r["recommendation"]["count"], 3)
        self.assertFalse(r["omit"])

    def test_uncovered_in_original_stays_in_denominator(self):
        d = suite()
        d["targets"].append(target("C", [4]))
        x = risk.evaluate(d)
        self.assertEqual(x["status"], "UNSUPPORTED")
        self.assertIsNone(x["budget"]["minimum_cases"])
        self.assertEqual(row(x, "C")["state"], "EXISTING_GAP")
        self.assertEqual(row(x, "B")["state"], "REGRESSION")
        self.assertEqual(row(x, "B")["sole_original"], "two")
        self.assertEqual(x["proposed"]["coverage"], m.rate(1, 3))

    def test_recovery_and_redundancy_are_separate(self):
        d = dict(suite(), original=["one"], proposed=["one", "both"])
        d["targets"][0]["minimum"] = 2
        r = risk.evaluate(d)
        self.assertEqual(r["transitions"], {"RECOVERED": 2})
        d["proposed"] = ["both"]
        r = risk.evaluate(d)
        self.assertEqual(r["proposed"]["missing"], {"A": 1})
        self.assertEqual(r["budget"]["minimum_cases"], 2)

    def test_one_case_can_support_multiple_targets_without_double_counting(self):
        d = suite()
        d["targets"][0]["rules"] *= 2
        d["targets"][0]["minimum"] = 2
        r = risk.evaluate(d)
        self.assertEqual(row(r, "A")["proposed"], ["one"])
        self.assertEqual(r["proposed"]["missing"]["A"], 1)
        self.assertEqual(r["budget"]["minimum_cases"], 2)

    def test_conflicting_revisions_cannot_inflate_support(self):
        d = suite()
        d["cases"][0]["input"] = d["cases"][1]["input"]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            risk.evaluate(d)
        d["cases"][0]["expect"]["x"] = 1
        with self.assertRaisesRegex(ValueError, "combine revisions"):
            risk.evaluate(d)
        d["original"] = ["two"]
        d["targets"] = [target("B", [2], 2)]
        self.assertEqual(risk.evaluate(d)["budget"]["unsupported"], {"B": 1})

    def test_incompatible_revisions_cannot_fake_joint_coverage(self):
        d = suite()
        d["cases"][0]["input"] = d["cases"][1]["input"]
        d["cases"][0]["expect"] = {"state": "done"}
        d["original"] = ["two"]
        d["cases"].pop()
        d["targets"][0]["rules"] = [dict(input=dict(value=2), expect=dict(state="done"))]
        r = risk.evaluate(d)
        self.assertEqual(r["status"], "INCOMPATIBLE")
        self.assertIsNone(r["recommendation"])

    def test_setup_used_early_still_excludes_a_later_revision(self):
        # A -> B -> C. A is both a prerequisite of B and a revision of C.
        d = suite()
        first, middle, last = d["cases"]
        first.update(id="a", expect={"saved": True})
        middle.update(id="b", requires=["a"])
        last.update(id="c", requires=["b"], input={"value": 1})
        d.update(original=["a", "b"], proposed=["a", "b"], targets=[target("A", [1])])
        self.assertEqual(risk.evaluate(d)["status"], "INCOMPATIBLE")
        first["input"] = {"value": 0}
        self.assertEqual(risk.evaluate(d)["recommendation"]["ids"], ["a", "b", "c"])

    def test_wrong_or_missing_one_of_device_tuple_never_satisfies_rule(self):
        for field, other in (("mode", "simulated"), ("mode", "mock"), ("mode", "stub"),
                             ("firmware", "3.1"), ("model", "Gate-B"), ("peer", "Hub R2")):
            d = fixture()
            d["cases"][4]["device"][field] = other
            d["cases"].pop()
            d["proposed"] = d["original"]
            r = risk.evaluate(d, cap=5)
            self.assertEqual(r["status"], "UNSUPPORTED")
            self.assertEqual(r["budget"]["unsupported"], {"HW-01": 1})
        d = fixture()
        del d["cases"][4]["device"]
        self.assertEqual(risk.evaluate(d)["status"], "UNSUPPORTED")
        self.assertEqual(risk.evaluate(fixture(), cap=5)["status"], "REPAIR_AVAILABLE")

    def test_identical_hardware_wrong_assertion_not_credited(self):
        d = fixture()
        d["cases"][4]["expect"]["duplicates"] = 1
        v = risk.evaluate(d)
        self.assertIn("TC-REAL", v["budget"]["unavailable"])
        c = next(c for c in v["cases"] if c["id"] == "TC-REAL")
        self.assertTrue(c["conflicts"])
        self.assertFalse(c["eligible"])

    def test_status_only_and_split_claims_fail_defect_check(self):
        d = fixture()
        d["cases"][5]["expect"] = {"status": 200}
        d["cases"].append(dict(id="extra", input={"size": 102}, expect={"last": "prior", "stored": 100}))
        d["proposed"].append("extra")
        r = risk.evaluate(d)
        self.assertEqual(row(r, "BUG-17")["state"], "REGRESSION")
        self.assertEqual(row(r, "AC-01")["state"], "REGRESSION")
        self.assertEqual(row(r, "BUG-17")["original"], ["TC-101"])

    def test_defect_requires_real_difference_and_same_context(self):
        d = fixture()
        for bad in ({"last": "prior"}, {"other": "new"}, {}, None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                d["targets"][-1]["rules"][0]["failure"] = bad
                risk.evaluate(d)
        d = fixture()
        d["cases"][2]["input"]["mode"] = "other"
        self.assertEqual(risk.evaluate(d)["budget"]["unsupported"], {"BUG-17": 1})

    def test_boolean_and_number_are_different(self):
        d = suite()
        d["cases"][0]["input"]["value"] = True
        self.assertEqual(risk.evaluate(d)["proposed"]["coverage"], m.rate(0, 2))
        d = suite()
        d["cases"][0]["expect"]["ok"] = 1
        self.assertIn("one", risk.evaluate(d)["proposed"]["blocked"])

    def test_unknown_fields_cannot_grant_credit(self):
        for bad in (None, "", "UNKNOWN", "待確認", " ? ", float("nan")):
            d = fixture()
            d["cases"][0]["expect"]["stored"] = bad
            with self.assertRaises(ValueError):
                risk.evaluate(d)
        d = fixture()
        d["cases"][0]["covers"] = ["RISK-01"]
        with self.assertRaisesRegex(ValueError, "Unknown field"):
            risk.evaluate(d)
        d = fixture()
        d["targets"][0]["basis"] = "UNKNOWN"
        with self.assertRaises(ValueError):
            risk.evaluate(d)

    def test_malformed_policies(self):
        for field, bad in (("minimum", 0), ("minimum", False), ("kind", "guess"), ("rules", []),
                           ("basis", "TBD"), ("rules", [dict(input={}, expect={})])):
            d = suite()
            d["targets"][0][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                risk.evaluate(d)
        for d in (dict(suite(), targets=[]), dict(suite(), proposed=["unknown"]),
                  dict(suite(), original=["one", "one"]), dict(suite(), scope="UNKNOWN")):
            with self.assertRaises(ValueError):
                risk.evaluate(d)

    def test_escaped_user_data_cannot_change_page(self):
        d = fixture()
        text = '測試 <img src=x></script><script>throw 1</script>'
        d["scope"] = d["targets"][0]["basis"] = d["cases"][1]["note"] = text
        d["cases"][0]["id"] = d["original"][0] = text
        page = risk_cmd.render(risk.evaluate(d))
        self.assertEqual(page.count("<script>"), 1)
        self.assertNotIn("<img", page)
        self.assertIn("&lt;img", page)
        self.assertNotIn("https://", page)


class BudgetTests(unittest.TestCase):
    def test_cheapest_and_smallest_are_different(self):
        result = risk.evaluate(suite(), cap=1, minutes=5)
        b = result["budget"]
        self.assertEqual(result["status"], "BUDGET_SHORTFALL")
        self.assertEqual((b["minimum_cases"], b["minimum_minutes"]), (1, 5))
        self.assertEqual((b["cases_under_time"], b["minutes_under_cap"]), (2, 9))
        self.assertEqual((b["extra_cases"], b["extra_minutes"]), (1, 4))
        self.assertIsNone(result["recommendation"])
        self.assertEqual(risk.evaluate(suite(), cap=2, minutes=5)["recommendation"]["count"], 2)
        self.assertEqual(risk.evaluate(suite(), cap=1, minutes=9)["recommendation"]["count"], 1)

    def test_zero_count_and_decimal_minute_edges(self):
        self.assertEqual(risk.evaluate(suite(), cap=0)["budget"]["extra_cases"], 1)
        d = suite()
        d["cases"][0]["minutes"] = 0.001
        self.assertEqual(risk.evaluate(d, minutes=3)["budget"]["extra_minutes"], 0.001)
        self.assertEqual(risk.evaluate(d, minutes=3.001)["status"], "REPAIR_AVAILABLE")
        for cap, minutes in ((True, 1), (-1, None), (2, 1.0001), (2, 0), (2, float("inf"))):
            with self.assertRaises(ValueError):
                risk.evaluate(d, cap=cap, minutes=minutes)

    def test_missing_duration_kept_unknown_and_no_time_needed_for_count(self):
        d = suite()
        d["cases"][0]["minutes"] = None
        r = risk.evaluate(d, minutes=5)
        self.assertEqual(r["status"], "UNKNOWN_DURATION")
        self.assertIsNone(r["budget"]["minimum_minutes"])
        self.assertIsNone(r["recommendation"])
        self.assertEqual(r["budget"]["minimum_cases"], 1)
        self.assertEqual(risk.evaluate(d)["status"], "REPAIR_AVAILABLE")

    def test_blocked_prerequisite_and_explicit_required(self):
        d = fixture()
        d["cases"][3].update(available=False, required=True)
        r = risk.evaluate(d)
        self.assertEqual(r["status"], "UNSUPPORTED")
        self.assertEqual(r["budget"]["blocked_required"], ["LAB"])
        self.assertIn("TC-REAL", r["budget"]["unavailable"])
        self.assertIn("HW-01", r["budget"]["unsupported"])
        self.assertIsNone(r["budget"]["extra_cases"])

    def test_ready_prerequisite_not_selected_cannot_support_draft(self):
        d = dict(suite(), proposed=["both"])
        d["cases"][-1]["requires"] = ["one"]
        d["cases"][1]["required"] = True
        r = risk.evaluate(d)
        self.assertEqual(r["proposed"]["blocked"], ["both"])
        self.assertEqual(r["proposed"]["missing_required"], ["two"])
        self.assertEqual(r["proposed"]["coverage"], m.rate(0, 2))
        self.assertEqual(r["budget"]["minimum_cases"], 2)

    def test_dependency_cycle_or_missing_predecessor(self):
        for name in ("ghost", "one"):
            d = suite()
            d["cases"][0]["requires"] = [name]
            with self.assertRaises(ValueError):
                risk.evaluate(d)

    def test_no_candidate_and_zero_proposal(self):
        d = dict(suite(), cases=[], original=[], proposed=[])
        self.assertEqual(risk.evaluate(d)["status"], "UNSUPPORTED")
        d = dict(suite(), proposed=[])
        self.assertEqual(risk.evaluate(d)["proposed"]["coverage"]["percent"], 0)

    def test_reordering_inputs_does_not_change_budget(self):
        d = fixture()
        r = risk.evaluate(d)
        d["cases"].reverse()
        d["targets"].reverse()
        self.assertEqual(r["budget"], risk.evaluate(d)["budget"])

    def test_search_overflow_never_approximates_a_minimum(self):
        with patch.object(planning, "frontier", return_value=(None, 300001)):
            x = risk.evaluate(suite())
            self.assertEqual(x["status"], "LIMIT_EXCEEDED")
            self.assertIsNone(x["recommendation"])
            self.assertIsNone(x["budget"]["minimum_cases"])
        self.assertIsNone(planning.frontier(["a"], {"a": dict(covers=[], scenario="x")}, {"a": []},
                                            {"a": 1}, {}, set(), limit=0)[0])

    def test_exact_cost_frontier_against_independent_subsets(self):
        gen = random.Random(5173)
        for _ in range(100):
            n = gen.randint(2, 8)
            items = [dict(id=str(i), input=dict(value=i), expect=dict(ok=True), minutes=gen.randint(1, 9),
                          required=gen.random() < .13, available=gen.random() > .10,
                          requires=[str(j) for j in range(i) if gen.random() < .12]) for i in range(n)]
            allowed = [set(gen.sample(range(n), gen.randint(1, n))) for _ in range(gen.randint(1, 4))]
            minimum = [gen.randint(1, min(2, len(a))) for a in allowed]
            targets = [target(str(i), sorted(group), minimum[i]) for i, group in enumerate(allowed)]
            cap, minutes = gen.randint(0, n), gen.randint(3, 24)
            v = risk.evaluate(dict(suite(), cases=items, targets=targets, original=[], proposed=[]), cap, minutes)
            costs = {}
            for size in range(n + 1):
                for indexes in combinations(range(n), size):
                    picked = set(indexes)
                    if any(x["required"] and i not in picked for i, x in enumerate(items)):
                        continue
                    if any(not items[i]["available"] or any(int(p) not in picked for p in items[i]["requires"])
                           for i in picked):
                        continue
                    if any(len(group & picked) < count for group, count in zip(allowed, minimum)):
                        continue
                    cost = sum(items[i]["minutes"] for i in picked)
                    costs[size] = min(cost, costs.get(size, cost))
            want = [(size, cost) for size, cost in sorted(costs.items())
                    if all(cost < v for i, v in costs.items() if i < size)]
            self.assertEqual([(p["count"], p["minutes"]) for p in v["budget"]["frontier"]], want)
            self.assertEqual(v["recommendation"] is not None, any(i <= cap and v <= minutes for i, v in want))


class LabTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.policy = risk_cmd.EXAMPLES / "fees.json"

    def test_brief_omits_scoring_data_and_hidden_answers(self):
        for name in trial.PRODUCTS:
            plan = fixture(name)
            text = risk_lab.brief(plan)
            self.assertIn(plan["scope"], text)
            self.assertIn(plan["targets"][0]["basis"], text)
            self.assertNotIn("domain_sha256", text)
            self.assertNotIn("killed_by", text)
            self.assertNotIn("control-", text)
            self.assertNotIn("F06", text)
        path = self.root / "任務.txt"
        digest = json.loads(command("risk-brief", self.policy, "--out", path))
        self.assertEqual(m.sha(path), digest["sha256"])
        command("risk-brief", self.policy, "--out", path, code=2)

    def test_literal_unknown_tag_is_allowed_only_in_sorter_lab(self):
        self.assertIn("UNKNOWN", risk_lab.brief(fixture("sorter")))
        d = suite()
        d["cases"][0]["input"]["value"] = "UNKNOWN"
        with self.assertRaises(ValueError):
            risk.evaluate(d)

    def test_all_products_public_replay_and_domain_bound(self):
        for p in trial.PRODUCTS:
            data = dict(product=p, cases=trial.baseline()[p]["cases"])
            result = risk_lab.assess(fixture(p), data, {})
            self.assertEqual(result["source"]["domain"], len(list(m.PRODUCTS[p].domain())))
            self.assertEqual(result["detection"]["public"]["original"]["score"],
                             result["detection"]["public"]["proposed"]["score"])
            self.assertNotIn("opened", result["detection"])
            self.assertEqual(len([x for x in result["targets"] if x["kind"] == "mutation"]),
                             result["detection"]["public"]["original"]["score"]["numerator"])

    def test_full_search_restores_boundaries_and_each_old_and_new_detection(self):
        data = fixture("fees")
        revised = m.unpack(m.load(m.BANK / "short.json"))["fees"]
        v = risk_lab.assess(data, dict(product="fees", cases=revised), {})
        self.assertEqual(v["status"], "REPAIR_AVAILABLE")
        self.assertEqual(row(v, "BOUND-0")["state"], "REGRESSION")
        self.assertEqual(v["budget"]["minimum_cases"], 4)
        chosen = [c for c in v["cases"] if c["id"] in v["recommendation"]["ids"]]
        self.assertTrue({0, 15} <= {c["input"]["minutes"] for c in chosen})
        self.assertEqual(v["detection"]["public"]["recommendation"]["score"], m.rate(6, 6))
        for c in chosen:
            self.assertEqual(c["expect"], m.PRODUCTS["fees"].execute(c["input"], None))
        self.assertEqual(risk_lab.assess(data, dict(product="fees", cases=revised), {}, cap=3)["status"],
                         "BUDGET_SHORTFALL")

    def test_public_baseline_cannot_be_falsified(self):
        for op in ("wrong", "partial", "duplicate"):
            data = dict(product="fees", cases=deepcopy(trial.baseline()["fees"]["cases"]))
            if op == "wrong":
                data["cases"][0]["expect"]["total"] = -1
            elif op == "partial":
                del data["cases"][0]["expect"]["total"]
            else:
                data["cases"][0]["input"] = data["cases"][1]["input"]
            with self.assertRaises(ValueError):
                risk_lab.assess(fixture("fees"), data, {})

    def test_lab_contradiction_and_public_id_collision(self):
        data = dict(product="fees", cases=trial.baseline()["fees"]["cases"])
        for field in ("expect", "id"):
            policy = fixture("fees")
            if field == "expect":
                policy["targets"][0]["rules"][0]["expect"]["free"] = False
            else:
                policy["targets"][0]["id"] = "F01"
            with self.assertRaises(ValueError):
                risk_lab.assess(policy, data, {})

    def test_cli_frozen_trial_and_disclosure(self):
        folder = self.root / "trial"
        challenge = trial.control()
        frozen = trial.sample(folder, challenge)
        seal = self.root / "frozen.json"
        data = self.root / "challenge.json"
        prior = self.root / "prior.json"
        m.save(seal, frozen)
        m.save(data, challenge)
        m.new_file(prior, "[]")
        key = next(k for k, j in trial.staged(folder)["tasks"].items()
                   if j["product"] == "fees" and j["arm"] == "feedback")
        args = ["risk", self.policy, "--trial", folder, "--frozen", seal, "--task", key,
                "--challenge", data, "--exclude", prior, "--json"]
        result = json.loads(command(*args, code=3))
        self.assertEqual(result["source"]["mode"], "EXPLORATORY")
        self.assertEqual(result["source"]["frozen"], frozen["sha256"])
        self.assertEqual(row(result, "control-fees")["state"], "REGRESSION")
        self.assertIn("opened", result["detection"])
        self.assertIn("僅供探索", risk_cmd.render(result))
        path = folder / "responses" / (key + ".json")
        path.write_bytes(path.read_bytes() + b" ")
        command(*args, code=2)
        command("risk", self.policy, "--challenge", data, "--exclude", prior, code=2)

    def test_cli_uses_new_files_and_exit_codes(self):
        dest = self.root / "結果 + & # 100%.html"
        out = self.root / "report.json"
        report = json.loads(command("risk", "--max-cases", 5, "--json", "--html", dest, "--out", out, code=3))
        self.assertEqual(report, m.load(out))
        self.assertIn("REPAIR_AVAILABLE", dest.read_text(encoding="utf-8"))
        before = m.sha(dest)
        command("risk", "--html", dest, code=2)
        self.assertEqual(m.sha(dest), before)
        d = fixture()
        d["proposed"] = report["recommendation"]["ids"]
        path = self.root / "pass.json"
        m.save(path, d)
        self.assertIn("PROTECTED", command("risk", path, "--max-cases", 5))
        self.assertIn("BUDGET_SHORTFALL", command("risk", path, code=3))
        command("risk", path, "--task", "x", code=2)
        command("risk", path, "--max-cases", -1, code=2)
        self.assertTrue(json.loads(command("risk-check"))["valid"])

    def test_cli_unverified_answer_tag_and_corruption(self):
        path = self.root / "response.json"
        m.save(path, dict(product="fees", cases=trial.baseline()["fees"]["cases"]))
        args = ["risk", self.policy, "--answer", path, "--json"]
        result = json.loads(command(*args))
        self.assertEqual(result["source"]["origin"], "unverified")
        self.assertEqual(result["source"]["response_sha256"], m.sha(path))
        path.write_text('{"cases":[],"cases":[]}', encoding="utf-8")
        command(*args, code=2)


if __name__ == "__main__":
    unittest.main()
