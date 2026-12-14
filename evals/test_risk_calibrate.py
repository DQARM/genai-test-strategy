"""End-to-end commitments, held-out discovery, evidence and negative controls."""
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

import risk_calibrate as cli
from discovery import protocol as p, calibration as c, calibration_demo as demo, calibration_report as report

m = p.m


class DiscoveryCalibration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.path = Path(tmp.name) / "trial"
        cls.manifest, cls.frozen, cls.answers = demo.build(cls.path)
        cls.bank = p.examples()
        cls.lock = cls.manifest["settings"]["lock"]
        cls.review = demo.grade(cls.frozen, cls.answers)
        cls.data = c.summarize(cls.manifest, cls.frozen, cls.answers, cls.bank, cls.review)
        cls.first, cls.second = [g["metrics"] for g in cls.data["groups"]]

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "中文 & #"
        shutil.copytree(self.path, self.folder)
        self.task = self.answers[0]["key"]
        self.response = self.folder / "responses" / (self.task + ".json")

    def invoke(self, *args, code=0):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            try:
                result = cli.main([str(a) for a in args])
            except SystemExit as error:
                result = error.code
        self.assertEqual(result, code, output.getvalue()[:400])
        return output.getvalue()

    def test_public_controls_cannot_be_declared_blind(self):
        self.assertEqual(self.data["model_test"], "NOT_RUN")
        with self.assertRaisesRegex(ValueError, "Public example"):
            p.lock(dict(self.bank, origin="private"))
        with self.assertRaisesRegex(ValueError, "Archive"):
            p.stage(self.root / "bad", self.lock, "archive")

    def test_classification_traces_and_digests_are_required(self):
        for change in ({"basis": "UNKNOWN"}, {"family": "bad"}, {"registered": 1}, {"registered": None},
                       {"domain_sha256": "0"*64}, {"domain_size": 0}, {"changes": []}):
            bank = deepcopy(self.bank)
            bank["rows"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                p.lock(bank)

    def test_repeated_behavior_with_fresh_id_is_rejected(self):
        bank = deepcopy(self.bank)
        bank["rows"][1] = dict(bank["rows"][0], id="renamed")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            p.lock(bank)

    def test_prior_exclusion_is_behavior_based(self):
        row = self.bank["rows"][0]
        with self.assertRaisesRegex(ValueError, "Reused"):
            p.lock(dict(self.bank, previous=[{k: row[k] for k in ("product", "domain_sha256")}]))

    def test_balanced_products_and_repetitions(self):
        self.assertEqual(len(set(p.slots("paired", 10))), 80)
        self.assertEqual(len(p.slots("single", 1)), 4)
        for bad in (False, 0, 11, 2.0):
            with self.assertRaises(ValueError):
                p.slots("paired", bad)
        with self.assertRaisesRegex(ValueError, "same non-zero"):
            p.lock(dict(self.bank, rows=self.bank["rows"][1:]))

    def test_packets_only_disclose_same_baseline_and_generic_hint(self):
        for name in p.t.PRODUCTS:
            a, b = p.packet(name, "open"), p.packet(name, "guided")
            self.assertNotEqual(a, b)
            self.assertEqual(a.splitlines(), b.splitlines()[:1] + b.splitlines()[2:])
            for r in self.bank["rows"]:
                self.assertNotIn(r["id"], b)
                self.assertNotIn(r["basis"], b)
            self.assertNotIn(self.lock["sha256"], b)
            self.assertIn("probability", b)

    def test_external_fingerprints_and_changed_policy(self):
        for key in ("lock_sha256", "frozen_sha256"):
            with self.assertRaisesRegex(ValueError, "external"):
                c.score(self.folder, self.bank, **{key: "f"*64})
        bank = deepcopy(self.bank)
        bank["rows"][0]["registered"] = False
        with self.assertRaisesRegex(ValueError, "Different bank"):
            c.score(self.folder, bank)

    def test_broken_lock_fails_before_creating_tasks(self):
        target = self.root / "out"
        with self.assertRaises(ValueError):
            p.stage(target, dict(self.lock, origin="private"))
        self.assertFalse(target.exists())
        for bad in (self.folder, m.ROOT / "not-a-trial"):
            with self.assertRaises(ValueError):
                p.stage(bad, self.lock)

    def test_replaced_or_extra_tasks_rejected(self):
        extra = self.folder / "tasks" / "extra.txt"
        extra.write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            p.read_frozen(self.folder)
        extra.unlink()
        (self.folder / "tasks" / (self.task + ".txt")).write_bytes(b"edited")
        with self.assertRaisesRegex(ValueError, "Changed packet"):
            p.read_frozen(self.folder)

    def test_duplicate_assignment_even_if_manifest_is_rehashed(self):
        doc = deepcopy(self.manifest)
        doc["tasks"]["Q001"] = doc["tasks"]["Q002"]
        del doc["sha256"]
        (self.folder / "manifest.json").write_text(json.dumps(p.t.signed(**doc)), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "assignments"):
            p.staged(self.folder)

    def test_preserve_first_attempt_including_whitespace(self):
        with self.assertRaises(FileExistsError):
            p.freeze(self.folder)
        self.response.write_bytes(self.response.read_bytes()+b"\n")
        with self.assertRaisesRegex(ValueError, "after freeze"):
            p.read_frozen(self.folder)
        with self.assertRaisesRegex(ValueError, "after freeze"):
            self.parse()

    def test_missing_response_cannot_be_backfilled(self):
        empty = self.root / "blank"
        p.stage(empty, self.lock)
        p.freeze(empty)
        data = c.score(empty, self.bank)
        self.assertEqual((data["status"], data["valid"]), ("NOT_RUN", 0))
        self.assertIsNone(data["groups"][0]["metrics"])
        (empty / "responses" / "Q001.json").write_bytes(b" ")
        with self.assertRaises(ValueError):
            p.read_frozen(empty)

    def test_session_reuse_and_origin_switch(self):
        path = self.folder / "metadata.json"
        original = m.load(path)
        for change in (dict(session=original["Q002"]["session"]), dict(exposure="isolated"),
                       dict(model="UNKNOWN"), dict(settings="")):
            path.write_text(json.dumps(dict(original, Q001=dict(original["Q001"], **change))), encoding="utf-8")
            with self.assertRaises(ValueError):
                p.snapshot(self.folder, self.manifest)
        path.write_text(json.dumps(dict(original, Q001=dict(original["Q001"], model="other"))), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "after freeze"):
            p.read_frozen(self.folder)

    def parse(self, raw=None, *, key=None, job=None, exposure=None):
        key = key or self.task
        meta = self.frozen["records"][key].copy()
        if raw is not None:
            path = self.folder / "responses" / (key + ".json")
            path.write_bytes(raw if isinstance(raw, bytes) else json.dumps(raw).encode())
            meta["response"] = m.sha(path)
        if exposure:
            meta["exposure"] = exposure
        return p.read_answer(self.folder, key, job or self.manifest["tasks"][key], meta)

    def test_undeclared_or_contaminated_input_excluded(self):
        self.assertEqual(self.parse()["status"], "VALID")
        for label, status in (("unknown", "UNVERIFIED"), ("contaminated", "CONTAMINATED")):
            self.assertEqual(self.parse(exposure=label)["status"], status)

    def test_unknown_model_record_preserved_outside_scored_population(self):
        path = self.folder / "metadata.json"
        meta = m.load(path)
        meta[self.task].update(model="UNKNOWN", exposure="unknown")
        path.write_text(json.dumps(meta), encoding="utf-8")
        record = p.snapshot(self.folder, self.manifest)["records"][self.task]
        item = p.read_answer(self.folder, self.task, self.manifest["tasks"][self.task], record)
        self.assertEqual(item["status"], "UNVERIFIED")
        self.assertNotIn("cases", item)

    def test_malformed_attempt_not_silently_dropped(self):
        for raw in (b"{", b"\xff", b'{"x":1,"x":2}', b"[]", b"null", b'{"product":NaN}'):
            self.assertEqual(self.parse(raw)["status"], "INVALID")
        self.assertEqual(self.parse(b"  ")["status"], "NOT_RUN")

    def test_wrong_forecast_type_or_unasserted_focus_is_invalid(self):
        answer = m.load(self.response)
        for change in (dict(probability=True), dict(probability=-1), dict(probability=101),
                       dict(probability=0.9), dict(focus="other"), dict(purpose="TBD"), dict(score=1)):
            modified = deepcopy(answer)
            modified["cases"][0].update(change)
            with self.subTest(change=change):
                self.assertEqual(self.parse(modified)["status"], "INVALID")
        for value in (0, 100):
            answer["cases"][0]["probability"] = value
            self.assertEqual(self.parse(answer)["status"], "VALID")

    def test_budget_and_repeated_input(self):
        a = next(a for a in self.answers if a["product"] == "panel")
        original = m.load(self.folder / "responses" / (a["key"] + ".json"))
        for value in (["HIGH","LOW"], original["cases"][1]["input"]["actions"], ["INVALID"]):
            doc = deepcopy(original)
            doc["cases"][0]["input"]["actions"] = value
            self.assertEqual(self.parse(doc, key=a["key"])["status"], "INVALID")
        self.assertEqual(self.parse(original, key=a["key"])["steps"], 13)

    def test_normal_control_and_complete_assertions(self):
        doc = m.load(self.response)
        expect = doc["cases"][0]["expect"]
        expect["status"] = 404
        self.assertEqual(self.parse(doc)["status"], "INVALID_BASELINE")
        expect["status"] = True
        self.assertEqual(self.parse(doc)["status"], "INVALID")
        del expect["status"]
        self.assertEqual(self.parse(doc)["status"], "INVALID")

    def test_archive_does_not_invent_predictions(self):
        doc = m.load(self.response)
        job = dict(self.manifest["tasks"][self.task], arm="archive")
        self.assertEqual(self.parse(doc, job=job)["status"], "INVALID")
        for case in doc["cases"]:
            del case["probability"], case["focus"]
        self.assertEqual(self.parse(doc, job=job)["forecasts"], {})
        self.assertEqual(self.parse(doc)["status"], "INVALID")
        self.assertIsNone(c.reliability([]))

    def test_real_score_cli_and_read_only_contract(self):
        def hashes():
            return {p.name: m.sha(p) for p in self.folder.rglob("*") if p.is_file()}
        before = hashes()
        bank, review = self.root / "e.json", self.root / "review.json"
        self.invoke("example", "--out", bank)
        m.save(review, self.review)
        page = self.root / "校準 #.html"
        out = self.invoke("score", self.folder, "--bank", bank, "--review", review, "--json",
                          "--html", page, "--lock-sha256", self.lock["sha256"],
                          "--frozen-sha256", self.frozen["sha256"])
        self.assertEqual(json.loads(out), self.data)
        self.assertEqual(hashes(), before)
        self.assertEqual(page.read_text(encoding="utf-8"), report.render(self.data))
        self.invoke("example", "--out", bank, code=2)
        self.invoke("demo", "--html", page, code=2)

    def test_cli_unreviewed_and_bound_blank_form(self):
        bank, template = self.root/"bank.json", self.root/"review.json"
        m.save(bank, self.bank)
        text = self.invoke("score", self.folder, "--bank", bank, code=3)
        self.assertIn("UNREVIEWED", text)
        self.assertIn("複核新發現 UNKNOWN", text)
        self.invoke("prepare", self.folder, "--reviewer", "qa", "--out", template)
        self.assertEqual(m.load(template), c.form(self.frozen, self.answers, "qa"))
        self.invoke("score", self.folder, "--bank", bank, "--review", template, code=2)

    def test_lock_stage_freeze_cli(self):
        bank, key, run = self.root/"bank.json", self.root/"key.json", self.root/"run"
        self.invoke("example", "--out", bank)
        self.invoke("lock", bank, "--out", key)
        self.assertEqual(m.load(key), self.lock)
        stage = json.loads(self.invoke("stage", "--lock", key, "--out", run))
        self.assertEqual(stage["tasks"], 4)
        frozen = json.loads(self.invoke("freeze", run))
        self.assertEqual(frozen["manifest"], stage["manifest"])
        self.assertEqual(p.read_frozen(run)[1]["sha256"], frozen["frozen"])

    def test_new_unlisted_targets_distinct_from_retained_and_registered(self):
        self.assertEqual(self.data["scope"], dict(cases=16, steps=30))
        self.assertEqual(self.first["all"]["preservation"], m.rate(4, 8))
        self.assertEqual(self.first["registered"]["score"], m.rate(4, 4))
        self.assertEqual(self.first["unlisted"]["score"], m.rate(4, 12))
        self.assertEqual(self.first["verified_discovery"], m.rate(4, 8))
        self.assertEqual(self.second["verified_discovery"], m.rate(6, 8))
        self.assertEqual(len(self.first["all"]["lost"]), 4)
        self.assertEqual(self.second["all"]["lost"], [])
        self.assertEqual(self.second["known"]["score"]["denominator"], 24)
        self.assertEqual(self.first["families"]["assertion"], self.first["all"])

    def test_paired_difference_uses_sets(self):
        paired = self.data["paired"][0]["comparison"]
        self.assertEqual(len(paired["both"]), 4)
        self.assertEqual(len(paired["guided_only"]), 2)
        self.assertEqual(paired["open_only"], [])
        self.assertEqual(paired["confirmed"]["net"], 2)

    def test_missing_or_mixed_model_does_not_shrink_denominators(self):
        answers = deepcopy(self.answers)
        a = answers[0]
        a["model"] = "other"
        result = c.summarize(self.manifest, self.frozen, answers, self.bank)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertIsNone(result["paired"][0]["comparison"])
        group = next(g for g in result["groups"] if g["arm"] == a["arm"])
        self.assertEqual(group["status"], "MIXED")
        self.assertIsNone(group["metrics"])
        a.update(status="CONTAMINATED", cases=[])
        result = c.summarize(self.manifest, self.frozen, answers, self.bank)
        group = next(g for g in result["groups"] if g["arm"] == a["arm"])
        self.assertEqual(result["valid"], 7)
        self.assertIsNone(group["metrics"])
        self.assertNotIn(a["product"], group["by_product"])

    def test_different_arm_settings_preserve_both_but_refuse_pairing(self):
        answers = [dict(a, settings=a["arm"]) for a in self.answers]
        result = c.summarize(self.manifest, self.frozen, answers, self.bank)
        self.assertEqual(result["status"], "INCOMPARABLE")
        self.assertTrue(all(g["metrics"] for g in result["groups"]))
        self.assertIsNone(result["paired"][0]["comparison"])

    def test_repeat_consistency_keeps_outliers(self):
        a, b = self.data["groups"]
        self.assertIsNone(c.consistency([a]))
        self.assertIsNone(c.consistency([a, dict(b, model="other")]))
        self.assertIsNone(c.consistency([a, dict(b, metrics=None)]))
        result = c.consistency([a, dict(b, arm=a["arm"])])
        self.assertEqual(len(result["always_new"]), 4)
        self.assertEqual(len(result["ever_new"]), 6)
        self.assertEqual(len(result["ever_lost"]), 4)
        self.assertEqual(result["always_lost"], [])

    def test_no_opportunity_yields_unknown(self):
        bank = deepcopy(self.bank)
        for row in bank["rows"]:
            row["registered"] = True
        data = c.summarize(self.manifest, self.frozen, self.answers, bank, self.review)
        for g in data["groups"]:
            self.assertEqual(g["metrics"]["verified_discovery"], m.rate(0, 0))
            self.assertIsNone(g["metrics"]["calibration"])
            self.assertTrue(all(x["observed"] is None for x in g["claims"]))

    def test_unknown_historical_membership_never_counts_as_unlisted(self):
        bank = deepcopy(self.bank)
        for row in bank["rows"]:
            row["registered"] = None
        data = c.summarize(self.manifest, self.frozen, self.answers, bank)
        for g in data["groups"]:
            self.assertEqual(g["metrics"]["unclassified"], g["metrics"]["all"])
            self.assertEqual(g["metrics"]["opportunities"], 0)
            self.assertIsNone(g["metrics"]["judgment"])

    def test_semantic_credit_requires_this_case_and_field(self):
        review = deepcopy(self.review)
        key = next(k for k, v in review["rows"].items() if v["target"])
        item = review["rows"][key]
        original = item["target"]
        item["target"] = "different"
        with self.assertRaisesRegex(ValueError, "witness"):
            c.summarize(self.manifest, self.frozen, self.answers, self.bank, review)
        item["target"] = original
        answers = deepcopy(self.answers)
        q, cid = key.split("/")
        a = next(a for a in answers if a["key"] == q)
        a["forecasts"][cid]["focus"] = next(k for k in a["cases"][0]["expect"] if k != "status")
        with self.assertRaisesRegex(ValueError, "witness"):
            c.summarize(self.manifest, self.frozen, answers, self.bank, review)

    def test_accidental_hit_is_not_semantic_credit_or_false_alarm(self):
        review = deepcopy(self.review)
        for r in review["rows"].values():
            r.update(verdict="additional", target=None)
        data = c.summarize(self.manifest, self.frozen, self.answers, self.bank, review)
        a = data["groups"][0]["metrics"]
        self.assertEqual(len(a["unconfirmed"]), 4)
        self.assertEqual(a["verified_discovery"], m.rate(0, 8))
        self.assertEqual(a["judgment"]["false_share"], m.rate(0, 16))
        self.assertEqual(a["calibration"], self.first["calibration"])

    def test_duplicate_credit_rejected_with_multiple_valid_witnesses(self):
        bank = deepcopy(self.bank)
        review = deepcopy(self.review)
        target = next(r for r in bank["rows"] if r["id"] == "example-fees-0")
        prod = m.PRODUCTS["fees"]
        domain = list(prod.domain())
        variant = [prod.reference(x) for x in domain]
        for i in (0, 1):
            j = domain.index(p.t.baseline()["fees"]["cases"][i]["input"])
            variant[j] = dict(variant[j], status=212)
            if i:
                target["changes"].append([j,variant[j]])
            else:
                target["changes"][0][1] = variant[j]
        target["domain_sha256"] = m.digest(variant)
        key = next(a["key"] for a in self.answers if a["product"] == "fees" and a["arm"] == "open")
        review["rows"][key+"/TC-02"].update(verdict="matched", target=target["id"])
        with self.assertRaisesRegex(ValueError, "already credited"):
            c.summarize(self.manifest, self.frozen, self.answers, bank, review)

    def test_review_needs_session_separation_and_full_mapping(self):
        for reviewer in ("UNKNOWN", self.answers[0]["session"]):
            with self.assertRaises(ValueError):
                c.form(self.frozen, self.answers, reviewer)
        for edit in ({"frozen": "old"}, {"rows": {}}, {"extra": 1}):
            with self.assertRaises(ValueError):
                c.validate_review(dict(self.review, **edit), self.frozen, self.answers)

    def test_review_checks_exact_quotes_and_basis(self):
        for edit in ({"quote": "invented"}, {"basis": "invented"}, {"reason": "TBD"}, {"verdict": "auto"}):
            review = deepcopy(self.review)
            next(iter(review["rows"].values())).update(edit)
            with self.assertRaises(ValueError):
                c.validate_review(review, self.frozen, self.answers)

    def test_duplicate_must_point_to_supported_same_assignment(self):
        review = deepcopy(self.review)
        r = review["rows"]["Q001/TC-02"]
        r.update(verdict="duplicate", target=None, duplicate_of="Q001/TC-01")
        self.assertEqual(c.validate_review(review, self.frozen, self.answers), review["rows"])
        for ref in ("Q002/TC-01", "Q001/TC-02", "missing"):
            r.update(duplicate_of=ref)
            with self.assertRaisesRegex(ValueError, "duplicate"):
                c.validate_review(review, self.frozen, self.answers)

    def test_judgment_does_not_fold_pending_into_precision(self):
        j = self.first["judgment"]
        self.assertEqual(j["supported"], m.rate(8, 12))
        self.assertEqual(j["false_share"], m.rate(4, 12))
        self.assertEqual(j["pending"], m.rate(4, 16))
        self.assertIsNone(c.judgment([dict(review=None)]))
        self.assertEqual(c.judgment([dict(review=dict(verdict="pending"))])["false_share"], m.rate(0, 0))

    def test_forecasts_are_case_events_and_include_endpoints(self):
        self.assertEqual(c.reliability([(0, False),(100, True)])["brier"], 0)
        self.assertEqual(c.reliability([(0, True),(100, False)])["brier"], 1)
        values = c.reliability([(v, True) for v in (0, 19, 20, 39, 40, 59, 60, 79, 80, 100)])
        self.assertEqual([b["count"] for b in values["bins"]], [2]*5)
        self.assertEqual(self.first["calibration"]["brier"], 0.1025)
        self.assertEqual(self.first["calibration"]["bins"][2]["observed"], m.rate(0, 0))

    def test_text_and_html_keep_untrusted_data_inert(self):
        bad = '</script><script>window.injected=true</script>'
        html = report.render(dict(self.data, reviewer=bad))
        self.assertNotIn(bad, html)
        self.assertNotIn("https://", html)
        self.assertIn("流失 4", "\n".join(report.lines(self.data)))
        self.assertIn("UNKNOWN", "\n".join(report.lines(dict(self.data, groups=[dict(
            self.data["groups"][0], metrics=None)]))))
