"""First attempts, withheld evidence and regression-preserving test revisions."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import improve
from improvement import repair, trial as t
from improvement.report import render

m = t.m


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def first(p):
    return dict(product=p, cases=deepcopy(t.baseline()[p]["cases"]))


def replace(row, p, x):
    row.update(input=x, expect=m.PRODUCTS[p].reference(x))


def command(*argv, code=0):
    with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
        try:
            status = improve.main(list(map(str, argv)))
        except SystemExit as exc:
            status = exc.code
        if status != code:
            raise AssertionError((code, status, err.getvalue(), out.getvalue()[:200]))
        return out.getvalue()


class ProtocolTests(unittest.TestCase):
    def test_prompt_diff_contains_only_known_misses(self):
        for p in t.PRODUCTS:
            review = t.packet(p, "review")
            feedback = t.packet(p, "feedback")
            self.assertIn((m.BANK / "briefs" / (p + ".txt")).read_text(encoding="utf-8").strip(), review)
            self.assertNotIn("control-", feedback)
            for r in t.baseline()[p]["rows"]:
                self.assertNotIn(r["change"], review)
                self.assertEqual(r["change"] in feedback, r["status"] == "SURVIVED")
            self.assertEqual(review.split("可以調整")[1], feedback.split("可以調整")[1])

    def test_round_bounds_and_full_pairs(self):
        for n in (True, 0, -1, 21, 1.5):
            with self.assertRaises(ValueError):
                t.slots(n)
        self.assertEqual(len(set(t.slots(20))), 160)
        self.assertEqual(len(t.slots(1)), 8)

    def test_must_exclude_previously_used_behavior_not_just_id(self):
        data = t.control()
        row = data["rows"][0]
        previous = {k: row[k] for k in ("product", "domain_sha256")}
        self.assertEqual(t.lock(data, [])["previous"], 0)
        row["id"] = "completely-renamed"
        with self.assertRaisesRegex(ValueError, "Reused"):
            t.lock(data, [previous])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            t.lock(data, [previous] * 2)

    def test_empty_unbalanced_and_duplicate_groups(self):
        data = t.control()
        for rows in ([], data["rows"][:-1], data["rows"] * 2):
            with self.assertRaises(ValueError):
                t.lock(dict(data, rows=rows), [])

    def test_typed_challenge_detects_tamper_and_renamed_public_behavior(self):
        data = t.control()
        row = data["rows"][0]
        row["changes"][0][1]["status"] = True
        with self.assertRaises(ValueError):
            t.lock(data, [])
        p = m.PRODUCTS[row["product"]]
        domain = list(p.domain())
        for key in (None, next(iter(p.changes))):
            values = [p.execute(x, key) for x in domain]
            row.update(domain_sha256=m.digest(values),
                       changes=[[i, y] for i, y in enumerate(values) if y != p.reference(domain[i])])
            with self.assertRaises(ValueError):
                t.lock(data, [])

    def test_fixed_slots_unique_inputs_and_product(self):
        data = first("fees")
        self.assertEqual(len(t.validate_answer("fees", data)), 4)
        for edit in ("duplicate", "extra", "empty", "order", "wrong", "id", "unknown"):
            bad = deepcopy(data)
            cases = bad["cases"]
            if edit == "duplicate":
                cases[1]["input"] = cases[0]["input"]
            elif edit == "extra":
                cases.append(cases[0])
            elif edit == "empty":
                cases.clear()
            elif edit == "order":
                cases.reverse()
            elif edit == "wrong":
                bad["product"] = "links"
            elif edit == "id":
                cases[-1]["id"] = "TC-99"
            else:
                bad["score"] = 100
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                t.validate_answer("fees", bad)

    def test_steps_fixed_per_product_not_per_case(self):
        for p, key in (("sorter", "scans"), ("panel", "actions")):
            data = first(p)
            cases = data["cases"]
            cases[0]["input"][key].append(cases[0]["input"][key][0])
            with self.assertRaisesRegex(ValueError, "Operation budget"):
                t.validate_answer(p, data)
            cases[0]["input"], cases[1]["input"] = first(p)["cases"][1]["input"], first(p)["cases"][0]["input"]
            for c in cases:
                replace(c, p, c["input"])
            self.assertEqual(t.steps(p, t.validate_answer(p, data)), t.steps(p, first(p)["cases"]))

    def test_full_typed_assertions_even_when_status_correct(self):
        data = first("fees")
        for want in ({"status": 200}, dict(data["cases"][0]["expect"], blocks=False),
                     dict(data["cases"][0]["expect"], free=1)):
            item = deepcopy(data)
            item["cases"][0]["expect"] = want
            with self.assertRaises(ValueError):
                t.validate_answer("fees", item)
        data["cases"][0]["input"]["minutes"] = -1
        with self.assertRaises(ValueError):
            t.validate_answer("fees", data)

    def test_paired_net_zero_still_exposes_regression_and_unique_counts(self):
        a = {"m": ["a", "b"], "n": [], "o": ["c"], "p": []}
        b = {"m": [], "n": ["a", "c"], "o": ["b"], "p": []}
        delta = t.compare(a, b)
        self.assertEqual(delta["score"], m.rate(2, 4))
        self.assertEqual((delta["gained"], delta["lost"], delta["net"]), (["n"], ["m"], 0))
        self.assertEqual(delta["missed"], ["p"])
        self.assertEqual(delta["preservation"], m.rate(1, 2))
        self.assertEqual(delta["recovery"], m.rate(1, 2))
        with self.assertRaises(ValueError):
            t.compare(a, {})

    def test_rate_undefined_for_empty_baseline_or_no_misses(self):
        self.assertIsNone(t.compare({}, {})["score"]["percent"])
        self.assertIsNone(t.compare({"a": []}, {"a": [1]})["preservation"]["percent"])
        self.assertIsNone(t.compare({"a": [1]}, {"a": []})["recovery"]["percent"])

    def test_two_round_intersection_does_not_pool_denominators(self):
        a = {"a": [], "b": ["x"], "c": []}
        b = {"a": ["1"], "b": [], "c": []}
        panels = {"first": a, "review-1": a, "review-2": b, "feedback-1": b, "feedback-2": b}
        v = t.measurement(panels, dict.fromkeys(a, "fees"), dict.fromkeys(panels, set(t.PRODUCTS)), 2)
        self.assertEqual(v["consistent"]["review"]["gained"], [])
        self.assertEqual(v["consistent"]["feedback"]["lost"], ["b"])
        self.assertEqual(v["paired"][0]["comparison"]["review_only"], ["b"])
        self.assertEqual(v["paired"][0]["comparison"]["feedback_only"], ["a"])
        self.assertEqual(v["paired"][1]["comparison"]["both"], ["a"])

    def test_no_feasible_single_swap_keeps_original_claims_visible(self):
        cases = first("fees")["cases"]
        inputs = [c["input"] for c in cases]
        extra = dict(inputs[0], minutes=1)
        inputs.append(extra)
        replace(cases[0], "fees", extra)
        table = inputs, [{str(i)} for i in range(5)], {m.digest(x): i for i, x in enumerate(inputs)}
        result = repair.repair("fees", cases, table)
        self.assertEqual(result["status"], "NO_SINGLE_SWAP")
        self.assertEqual(result["lost"], ["0"])
        self.assertNotIn("proposal", result)
        self.assertIsNone(repair.repair("fees", first("fees")["cases"], table))


class TrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.bank = Path(tmp.name).resolve() / "source"
        cls.challenge = t.control()
        cls.frozen = t.sample(cls.bank, cls.challenge)
        cls.manifest = t.staged(cls.bank)
        cls.key = next(k for k, a in cls.manifest["tasks"].items()
                       if a["arm"] == "feedback" and a["product"] == "fees")
        cls.report = t.assess(cls.bank, cls.frozen, cls.challenge, [])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root / "試驗 #1 & 50%"
        shutil.copytree(self.bank, self.folder)
        self.path = self.folder / "responses" / (self.key + ".json")
        self.meta = self.folder / "metadata.json"
        self.record = self.frozen["records"][self.key]
        self.job = self.manifest["tasks"][self.key]

    def test_public_and_holdout_directions_are_independent(self):
        result = self.report
        self.assertEqual(result["exposure"], ["synthetic"])
        self.assertEqual((result["cases"], result["steps"]), (16, 30))
        known = result["known"]["results"]
        self.assertEqual(known["first"]["overall"]["score"], m.rate(15, 24))
        self.assertEqual(known["first"]["overall"], known["review-1"]["overall"])
        self.assertGreater(known["feedback-1"]["overall"]["net"], 0)
        self.assertEqual(result["holdout"]["results"]["feedback-1"]["overall"]["lost"], ["control-fees"])
        self.assertEqual(result["holdout"]["paired"][0]["comparison"]["net"], -1)

    def test_regression_trace_is_a_failed_original_assertion(self):
        answer = next(a for a in self.report["answers"] if a["key"] == self.key)
        loss, = [d for d in answer["evidence"] if d["kind"] == "lost"]
        self.assertEqual(loss["input"], first("fees")["cases"][0]["input"])
        self.assertEqual(loss["failed"], ["status"])
        self.assertEqual((loss["expected"]["status"], loss["actual"]["status"]), (200, 201))
        self.assertTrue(any(r["kind"] == "gained" and r["pool"] == "known" for r in answer["evidence"]))
        self.assertIn("guest", answer["lost_conditions"])

    def test_single_swap_replayed_from_inputs_does_not_mutate_first_attempt(self):
        before = deepcopy(self.report)
        study = repair.suggest(self.report, self.challenge)
        self.assertTrue(study["used_holdout"])
        self.assertEqual(study["status"], "EXPLORATORY")
        self.assertEqual(self.report, before)
        item = study["items"][self.key]
        proposal = item["proposal"]
        data = m.load(self.path)
        index = next(i for i, c in enumerate(data["cases"]) if c["id"] == proposal["id"])
        data["cases"][index] = proposal
        save(self.path, data)
        actual = t.assess(self.folder, t.freeze(self.folder), self.challenge, [])
        after = {k for name in ("known", "holdout")
                 for k, cases in actual[name]["results"]["feedback-1"]["detected"].items()
                 if actual[name]["owners"][k] == "fees" and cases}
        self.assertTrue(set(item["protect"]) <= after)
        self.assertEqual(sorted(after), item["after"])
        self.assertEqual(actual["steps"], before["steps"])

    def test_original_data_and_task_hashes_sealed(self):
        before = {p: m.sha(p) for p in self.folder.rglob("*") if p.is_file()}
        result = t.assess(self.folder, self.frozen)
        self.assertEqual(result["known"], self.report["known"])
        self.assertIsNone(result["holdout"])
        self.assertEqual(result["holdout_status"], "NOT_RUN")
        self.assertEqual(before, {p: m.sha(p) for p in before})
        self.assertNotIn("control-fees", render(result))

    def test_changed_or_extra_prompt_is_rejected(self):
        path = self.folder / "tasks" / (self.key + ".txt")
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "Changed task"):
            t.freeze(self.folder)
        (self.folder / "responses/other.json").touch()
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            t.freeze(self.folder)

    def test_stage_uses_new_external_folder_and_balanced_assignments(self):
        settings = self.manifest["settings"]
        for path in (self.folder, m.ROOT / "should-not-create"):
            with self.assertRaises(ValueError):
                t.stage(path, settings["lock"], 1)
        path = self.root / "new"
        info = t.stage(path, settings["lock"], 2)
        self.assertEqual(info["tasks"], 16)
        self.assertEqual(len(t.freeze(path)["records"]), 16)
        self.assertFalse(any((path / "responses").iterdir()))
        self.assertEqual(len(set(settings["inputs"].values())), 8)

    def test_duplicate_assignment_even_if_manifest_resigned(self):
        manifest = deepcopy(self.manifest)
        manifest["tasks"]["Q002"] = manifest["tasks"]["Q001"]
        del manifest["sha256"]
        save(self.folder / "manifest.json", t.signed(**manifest))
        with self.assertRaisesRegex(ValueError, "assignment"):
            t.freeze(self.folder)

    def test_distinct_sessions_and_complete_origin_required(self):
        data = m.load(self.meta)
        for missing in ("session", "model", "settings", "exposure"):
            bad = deepcopy(data)
            bad[self.key][missing] = ""
            save(self.meta, bad)
            with self.assertRaises(ValueError):
                t.freeze(self.folder)
        data["Q002"]["session"] = data["Q001"]["session"]
        save(self.meta, data)
        with self.assertRaisesRegex(ValueError, "distinct"):
            t.freeze(self.folder)

    def test_synthetic_not_substituted_for_real_session(self):
        data = m.load(self.meta)
        data[self.key]["exposure"] = "isolated"
        save(self.meta, data)
        with self.assertRaisesRegex(ValueError, "mix"):
            t.assess(self.folder, t.freeze(self.folder))

    def test_raw_whitespace_change_or_changed_metadata_after_freeze(self):
        original = self.path.read_bytes()
        self.path.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "after freeze"):
            t.assess(self.folder, self.frozen)
        with self.assertRaisesRegex(ValueError, "while reading"):
            t.evaluate_answer(self.folder, self.key, self.job, self.record)
        self.path.write_bytes(original)
        info = m.load(self.meta)
        info[self.key]["model"] = "different"
        save(self.meta, info)
        with self.assertRaisesRegex(ValueError, "after freeze"):
            t.assess(self.folder, self.frozen)

    def test_frozen_digest_and_lock_must_match(self):
        with self.assertRaisesRegex(ValueError, "changed"):
            t.assess(self.folder, dict(self.frozen, lock="0" * 64))
        with self.assertRaisesRegex(ValueError, "both"):
            t.assess(self.folder, self.frozen, self.challenge)
        other = deepcopy(self.challenge)
        other["rows"][0]["id"] = "otherwise-valid"
        with self.assertRaisesRegex(ValueError, "precommitment"):
            t.assess(self.folder, self.frozen, other, [])
        with self.assertRaisesRegex(ValueError, "precommitment"):
            t.assess(self.folder, self.frozen, self.challenge, [dict(product="links", domain_sha256="a"*64)])

    def test_empty_or_missing_responses_do_not_shrink_scope(self):
        self.path.unlink()
        (self.folder / "responses/Q001.json").write_bytes(b" \n")
        data = t.assess(self.folder, t.freeze(self.folder), self.challenge, [])
        self.assertEqual(data["status"], "INCOMPLETE")
        self.assertIsNone(data["known"]["results"]["feedback-1"]["overall"])
        self.assertIsNone(data["holdout"]["paired"][0]["comparison"])
        self.assertNotIn("fees", data["known"]["results"]["feedback-1"]["by_product"])
        self.assertTrue(any(a["status"] == "NOT_RUN" for a in data["answers"]))

    def test_unknown_exposure_and_contamination_never_score(self):
        for exposure, state in (("unknown", "UNVERIFIED"), ("contaminated", "CONTAMINATED")):
            answer = t.evaluate_answer(self.folder, self.key, self.job, dict(self.record, exposure=exposure))
            self.assertEqual(answer["status"], state)
            self.assertNotIn("cases", answer)

    def test_malformed_data_not_run_as_instructions(self):
        for raw in (b"not json", b"\xff", b"null", b'{"product":"fees","product":"fees"}',
                    b'{"product":"fees","cases":[]}', b'{"product":"fees","cases":[null]}'):
            self.path.write_bytes(raw)
            rec = t.freeze(self.folder)["records"][self.key]
            out = t.evaluate_answer(self.folder, self.key, self.job, rec)
            self.assertEqual(out["status"], "INVALID_RESPONSE")

    def test_wrong_prediction_fails_normal_control(self):
        data = m.load(self.path)
        data["cases"][0]["expect"]["total"] = -1
        save(self.path, data)
        report = t.assess(self.folder, t.freeze(self.folder))
        answer = next(a for a in report["answers"] if a["key"] == self.key)
        self.assertEqual(answer["status"], "INVALID_BASELINE")
        self.assertIn("total", answer["failed"][0]["failed"])
        self.assertIsNone(report["known"]["results"]["feedback-1"]["overall"])

    def test_report_escapes_answer_and_ids(self):
        data = deepcopy(self.report)
        payload = '<img src=x></script><script>danger()</script>'
        data["answers"][0]["diff"][0]["purpose"] = payload
        data["answers"][0]["model"] = payload
        data["answers"][0]["evidence"].append(dict(pool="known", case="TC-01", kind="lost", target=payload,
                                                  input={}, expected={}, actual={}, failed=[]))
        page = render(data)
        self.assertEqual(page.count("<script>"), 1)
        self.assertNotIn("<img", page)
        self.assertEqual(page.count("&lt;img"), 3)
        self.assertNotIn("https://", page)

    def test_cli_lock_stage_freeze_and_missing_status(self):
        lock, path, frozen = (self.root / name for name in ("lock.json", "blank", "seal.json"))
        row, old = self.root / "rows.json", self.root / "old.json"
        m.save(row, self.challenge)
        save(old, [])
        command("lock", "--challenge", row, "--exclude", old, "--out", lock)
        command("stage", "--lock", lock, "--out", path, "--rounds", 1)
        command("freeze", path, "--out", frozen)
        data = json.loads(command("assess", path, frozen, "--json", code=3))
        self.assertEqual(data["status"], "INCOMPLETE")
        self.assertEqual({a["status"] for a in data["answers"]}, {"NOT_RUN"})
        self.assertIn("UNKNOWN", render(data))
        command("assess", path, frozen, "--challenge", row, code=2)

    def test_cli_complete_new_output_and_no_overwrite(self):
        out = self.root / "raw.json"
        html = self.root / "結果 #1 & 50%.html"
        seal = self.root / "seal.json"
        m.save(seal, self.frozen)
        text = command("assess", self.folder, seal, "--out", out, "--html", html)
        self.assertIn("NOT_RUN", text)
        self.assertEqual(m.load(out)["known"], self.report["known"])
        self.assertIn("AI 測試案例改善", html.read_text(encoding="utf-8"))
        before = m.sha(html)
        command("assess", self.folder, seal, "--html", html, code=2)
        command("assess", self.folder, seal, "--html", self.root / "x.txt", code=2)
        self.assertEqual(before, m.sha(html))

    def test_demo_controls_and_cli_check(self):
        data = json.loads(command("check-suite"))
        self.assertTrue(data["valid"])
        self.assertEqual(data["source"], "synthetic")
        self.assertEqual(data["tasks"], 8)
        example = json.loads(command("demo", "--json", "--suggest"))
        self.assertEqual(example["exposure"], ["synthetic"])
        self.assertEqual(len(example["repair"]["items"]), 1)


if __name__ == "__main__":
    unittest.main()
