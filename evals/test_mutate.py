"""Real synthetic runs plus adversarial controls for the mutation evaluator."""
import copy
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import mutate as m
from mutation.report import render


def record(name="first"):
    return m.load(m.BANK / (name + ".json"))


def design(name="fees", cases=None):
    example = {"id": "TC-01", "purpose": "full blocks", "input": {
        "minutes": 15, "member": False, "weekend": False}, "expect": {"blocks": 0}}
    return {"suites": [{"product": name, "cases": [example] if cases is None else cases}]}


def variants(block):
    return {r["id"]: r for r in block["rows"]}


class MutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.first = m.evaluate(record())
        cls.short = m.evaluate(record("short"))
        cls.by_product = {p["product"]: p for p in cls.first["products"]}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.folder = self.tmp / "封存 #1 & 50%"

    def cli(self, *args, code=0):
        proc = subprocess.run([sys.executable, "-X", "utf8", str(Path(m.__file__)), *args],
                              encoding="utf-8", capture_output=True, timeout=90)
        self.assertEqual(proc.returncode, code, proc.stderr + proc.stdout[:300])
        return proc.stdout

    def stage(self):
        m.stage(self.folder)
        for suite in record()["suites"]:
            m.save(self.folder / "responses" / (suite["product"] + ".json"), suite)

    def test_frozen_designs_reproduce_and_are_different_trials(self):
        for report, size in ((self.first, 32), (self.short, 16)):
            self.assertEqual(report["cases"], size)
            self.assertEqual(report["status"], "COMPLETE")
            self.assertEqual(report["summary"]["score"], m.rate(24, 24))
            self.assertEqual(report["summary"]["counts"]["EQUIVALENT"], 4)
            self.assertTrue(all(not p["invalid_cases"] for p in report["products"]))
            self.assertEqual(report["provenance"]["origin"], "blind")
        self.assertNotEqual(self.first["suite_sha256"], self.short["suite_sha256"])
        self.assertNotEqual(self.first["inputs"]["tasks"], self.short["inputs"]["tasks"])
        self.assertEqual(self.first["inputs"]["products_sha256"], self.short["inputs"]["products_sha256"])
        self.assertEqual(self.first["curve"][3]["score"], m.rate(15, 24))

    def test_finite_domain_size_and_phenotypes(self):
        sizes = {"fees": 484, "sorter": 39, "links": 14641, "panel": 340}
        # Distinct-output counts are part of the fixed experiment's regression record.
        expected = {"fees": [16, 408, 45, 60, 75, 150, 0],
                    "sorter": [25, 13, 25, 25, 24, 12, 0],
                    "links": [10657, 2541, 4641, 414, 13696, 14641, 0],
                    "panel": [120, 55, 12, 37, 78, 11, 0]}
        for name, block in self.by_product.items():
            self.assertEqual(block["domain_size"], sizes[name])
            self.assertEqual([r["differing_inputs"] for r in block["rows"]], expected[name])

    def test_all_witnesses_independently_replay(self):
        for name, block in self.by_product.items():
            product = m.PRODUCTS[name]
            for row in block["rows"]:
                with self.subTest(change=row["id"]):
                    obs = row["witness"]
                    if row["status"] == "EQUIVALENT":
                        self.assertIsNone(obs)
                        self.assertFalse(row["killed_by"])
                        continue
                    x = obs["input"]
                    self.assertEqual(product.execute(x, None), obs["original"])
                    self.assertEqual(product.execute(x, row["id"]), obs["mutant"])
                    self.assertNotEqual(obs["original"], obs["mutant"])
                    self.assertTrue(obs["fields"])

    def test_every_recorded_kill_has_a_real_failed_assertion(self):
        for block in self.first["products"]:
            for row in block["rows"]:
                ids = []
                for case, actual in zip(block["cases"], row["observations"], strict=True):
                    wrong = [f for f, v in case["expect"].items() if actual["observed"][f] != v]
                    self.assertEqual(actual["failed"], wrong)
                    if wrong:
                        ids.append(case["id"])
                self.assertEqual(row["killed_by"], ids)

    def test_same_label_and_different_label_reveal_different_results(self):
        cases = [{"id": "TC-01", "purpose": "second event", "input": {"scans": ["BLUE", "BLUE"]},
                  "expect": {"lane": "NORTH", "event": 2}}]
        def trial():
            return variants(m.measure("sorter", m.PRODUCTS["sorter"], cases))["S05"]
        self.assertEqual(trial()["gap"], "INPUT_GAP")
        cases[0]["input"]["scans"][0] = "GREEN"
        self.assertEqual(trial()["killed_by"], ["TC-01"])
        cases[0]["expect"] = {"event": 2}
        self.assertEqual(trial()["gap"], "UNASSERTED_OUTPUT")

    def test_aggregate_can_hide_one_slow_channel(self):
        block = self.by_product["links"]
        row = variants(block)["L04"]
        i = next(i for i, c in enumerate(block["cases"]) if c["input"]["mbps"] == [9, 7, 8, 8])
        self.assertFalse(block["baseline"][i]["observed"]["ok"])
        self.assertTrue(row["observations"][i]["observed"]["ok"])
        self.assertEqual(row["observations"][i]["failed"], ["ok"])

    def test_fee_boundaries_and_cap_order(self):
        p = m.PRODUCTS["fees"]
        x = dict(member=True, weekend=False, minutes=120)
        self.assertEqual(p.execute(x, None)["total"], 25)
        self.assertEqual(p.execute(x, "F03")["total"], 20)
        for n, price in ((15, 0), (16, 5), (45, 5), (46, 15)):
            self.assertEqual(p.execute({**x, "minutes": n}, None)["total"], price)

    def test_reboot_and_reset_between_cases(self):
        p = m.PRODUCTS["panel"]
        x = {"actions": ["HIGH", "SAVE", "LOW", "BOOT"]}
        self.assertEqual(p.execute(x, None)["saved"], 1)
        self.assertEqual(p.execute(x, "P06")["saved"], 0)
        self.assertEqual(p.execute({"actions": ["BOOT"]}, None)["value"], 0)
        self.assertEqual(p.execute(x, None), p.reference(x))

    def test_status_only_control_observes_differences_but_cannot_kill(self):
        data = record()
        original = copy.deepcopy(data)
        result = m.control(data)
        self.assertEqual(data, original)
        self.assertEqual(result["provenance"]["origin"], "status-only")
        self.assertEqual(result["summary"]["score"], m.rate(0, 24))
        self.assertEqual(result["summary"]["counts"]["SURVIVED"], 24)
        for block in result["products"]:
            for row in block["rows"]:
                if row["status"] == "SURVIVED":
                    self.assertEqual(row["gap"], "UNASSERTED_OUTPUT")
        with self.assertRaises(ValueError):
            m.control(design())

    def test_supplement_preserves_prefix_and_separates_gains(self):
        data, extra = record(), record("followup")
        initial = copy.deepcopy(data)
        result = m.augment(data, extra, 4)
        self.assertEqual(data, initial)
        self.assertEqual(result["before"]["summary"]["score"], m.rate(15, 24))
        self.assertEqual(result["before"]["cases"], 16)
        self.assertEqual(result["cases"], 20)
        self.assertEqual(result["summary"]["score"], m.rate(24, 24))
        self.assertEqual(result["newly_killed"], ["F03", "F05", "F06", "S06", "L01", "L05", "P02", "P03", "P06"])
        self.assertEqual(result["provenance"]["origin"], "informed")
        self.assertTrue(all(r["gap"] == "INPUT_GAP" for b in result["before"]["products"]
                            for r in b["rows"] if r["status"] == "SURVIVED"))
        with self.assertRaisesRegex(ValueError, "duplicate ID"):
            m.augment(data, extra)

    def test_zero_denominator_and_partial_run_are_not_perfect(self):
        with patch.object(m, "PRODUCTS", {k: m.PRODUCTS[k] for k in ("fees", "panel")}):
            empty = m.evaluate({"suites": []})
            self.assertEqual(empty["status"], "NOT_RUN")
            self.assertEqual(empty["summary"]["score"], m.rate(0, 0))
            self.assertEqual(empty["summary"]["coverage"], m.rate(0, 12))
            self.assertIn("UNKNOWN", render(empty))
            partial = m.evaluate(design())
            self.assertEqual(partial["status"], "PARTIAL")
            self.assertEqual(partial["summary"]["coverage"], m.rate(6, 12))
            self.assertEqual(partial["summary"]["score"], m.rate(1, 6))

    def test_wrong_expectation_invalidates_the_whole_product(self):
        data = design()
        data["suites"][0]["cases"][0]["expect"] = {"blocks": 1}
        with patch.object(m, "PRODUCTS", {"fees": m.PRODUCTS["fees"]}):
            result = m.evaluate(data)
        self.assertEqual(result["status"], "INVALID_BASELINE")
        self.assertEqual(result["summary"]["score"], m.rate(0, 0))
        self.assertEqual(result["products"][0]["invalid_cases"], ["TC-01"])
        self.assertEqual(result["summary"]["counts"]["INVALID_BASELINE"], 7)
        self.assertIn("TC-01", render(result))

    def test_reject_reference_drift_even_when_submitted_cases_do_not_cover_it(self):
        p = m.PRODUCTS["fees"]
        def drift(x, change):
            obs = p.execute(x, change)
            if x["minutes"] == 119:
                obs["total"] = 42
            return obs
        with self.assertRaisesRegex(ValueError, "original disagrees"):
            m.measure("fees", replace(p, execute=drift), design()["suites"][0]["cases"])

    def test_crash_never_counts_as_kill_and_other_mutants_still_run(self):
        p = m.PRODUCTS["fees"]
        def crash(x, change):
            if change == "F02":
                raise RuntimeError("synthetic failure")
            return p.execute(x, change)
        with patch.object(m, "PRODUCTS", {"fees": replace(p, execute=crash)}):
            result = m.evaluate(design())
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["summary"]["counts"]["ERROR"], 1)
        self.assertEqual(result["summary"]["score"], m.rate(1, 5))
        self.assertEqual(result["summary"]["coverage"], m.rate(5, 6))
        self.assertIn("synthetic failure", render(result))

    def test_untested_mutation_is_not_equivalent_just_because_not_detected(self):
        block = m.measure("fees", m.PRODUCTS["fees"], design()["suites"][0]["cases"])
        self.assertEqual(variants(block)["F03"]["status"], "SURVIVED")
        self.assertEqual(variants(block)["F07"]["status"], "EQUIVALENT")

    def test_boolean_and_integer_are_distinct_and_missing_field_is_observable(self):
        self.assertEqual(m.differences({"ok": True}, {"ok": 1}), ["ok"])
        self.assertEqual(m.differences({"value": 0}, {"value": False}), ["value"])
        self.assertEqual(m.differences({"free": False}, {}), ["free"])
        self.assertFalse(m.differences({"free": False}, {"free": False, "total": 1}))

    def test_strict_input_domains_expected_types_and_assertion_names(self):
        for field, val in (("input", {}), ("input", dict(minutes=True, member=False, weekend=True)),
                           ("input", dict(minutes=121, member=False, weekend=False)),
                           ("input", dict(minutes=0, member=0, weekend=False)), ("expect", {}),
                           ("expect", {"free": 1}), ("expect", {"blocks": True}),
                           ("expect", {"unknown": 0}), ("purpose", "   "), ("id", "TC-x")):
            with self.subTest(field=field, value=val), self.assertRaises(ValueError):
                data = design()
                data["suites"][0]["cases"][0][field] = val
                m.evaluate(data)

    def test_reject_duplicate_cases_unknown_products_and_code_fields(self):
        for kind in ("duplicate", "product", "unknown", "external"):
            data = design()
            suite = data["suites"][0]
            if kind == "duplicate":
                suite["cases"] *= 2
            elif kind == "product":
                data["suites"].append(suite)
            elif kind == "unknown":
                suite["product"] = "real-product"
            else:
                suite["cases"][0]["command"] = "not executable"
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                m.unpack(data)

    def test_duplicating_a_killer_does_not_increase_mutation_score(self):
        cases = design()["suites"][0]["cases"]
        def score(rows):
            return m.measure("fees", m.PRODUCTS["fees"], rows)["summary"]
        self.assertEqual(score(cases), score(cases + [{**cases[0], "id": "TC-02"}]))

    def test_stage_limits_blind_packets_and_protects_previous_runs(self):
        m.stage(self.folder, 4)
        tasks = self.folder / "tasks"
        self.assertEqual({p.stem for p in tasks.iterdir()}, set(m.PRODUCTS))
        for name, p in m.PRODUCTS.items():
            text = (tasks / (name + ".txt")).read_text(encoding="utf-8")
            self.assertIn("最多 4 案", text)
            self.assertNotIn("突變", text)
            for change in p.changes.values():
                self.assertNotIn(change, text)
        for location in (self.folder, m.BANK / "must-not-write"):
            with self.assertRaises(ValueError):
                m.stage(location)
        for limit in (0, -1, True, 9):
            with self.assertRaises(ValueError):
                m.task("fees", limit)

    def test_freeze_binding_rejects_edited_answers_and_stale_tasks(self):
        self.stage()
        out = self.tmp / "cases.json"
        def freeze():
            return m.freeze(self.folder, "test", "fixture", "synthetic", out)
        freeze()
        raw = m.load(out)
        self.assertEqual(m.unpack(raw), m.unpack(record()))
        self.assertEqual(raw["provenance"]["responses_sha256"]["fees"], m.sha(self.folder / "responses/fees.json"))
        with self.assertRaises(FileExistsError):
            freeze()
        raw["suites"][0]["cases"][0]["purpose"] += "edited"
        with self.assertRaisesRegex(ValueError, "Changed frozen"):
            m.unpack(raw)
        out.unlink()
        (self.folder / "tasks/panel.txt").write_text("leaked", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "altered task"):
            freeze()
        self.assertFalse(out.exists())

    def test_wrong_budget_incomplete_sessions_and_changed_fixture(self):
        self.stage()
        response = self.folder / "responses/fees.json"
        data = m.load(response)
        response.unlink()
        def freeze():
            m.freeze(self.folder, "test", "fixture", "synthetic", self.tmp / "save.json")
        with self.assertRaisesRegex(ValueError, "Missing or extra"):
            freeze()
        data["cases"].append(data["cases"][0])
        m.save(response, data)
        with self.assertRaisesRegex(ValueError, "budget"):
            freeze()
        frozen = record()
        frozen["provenance"]["inputs"]["products_sha256"] = "0" * 64
        frozen["sha256"] = m.digest({k: v for k, v in frozen.items() if k != "sha256"})
        with self.assertRaisesRegex(ValueError, "original tasks"):
            m.unpack(frozen)

    def test_data_only_html_special_characters_and_immutability(self):
        data = design()
        attack = '</script><img src=x onerror="window.injected=true">中文 & 測試'
        data["suites"][0]["cases"][0]["purpose"] = attack
        with patch.object(m, "PRODUCTS", {"fees": m.PRODUCTS["fees"]}):
            r = m.evaluate(data)
        before = copy.deepcopy(r)
        page = render(r)
        self.assertNotIn("<img", page)
        self.assertIn("中文 &amp; 測試", page)
        self.assertNotIn("https://", page)
        self.assertEqual(before, r)

    def test_cli_exits_json_and_non_overwriting_report(self):
        target = self.tmp / "報告 & 50%.html"
        source = m.BANK / "first.json"
        old = m.sha(source)
        result = json.loads(self.cli("run", "--limit", "4", "--json", "--html", target))
        self.assertEqual(result["summary"]["score"], m.rate(15, 24))
        self.assertIn("15/24", target.read_text(encoding="utf-8"))
        self.cli("run", "--limit", "4", "--fail-on-survivor", code=1)
        self.cli("run", "--html", target, code=2)
        self.cli("run", "--limit", "0", code=2)
        self.assertEqual(old, m.sha(source))
        no_cases = self.tmp / "empty.json"
        m.save(no_cases, {"suites": []})
        self.cli("run", no_cases, code=3)
        no_cases.write_text('{"suites":[], "suites":[]}', encoding="utf-8")
        self.cli("run", no_cases, code=2)
