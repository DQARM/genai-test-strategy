"""Regression and deterministic controls for the offline calibration tool."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import calibrate as cal


REVIEW = Path(__file__).resolve().parents[1] / "skills/genai-test-review"


def put(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")


def fixture(root, *, model="synthetic", prefix=None, settings="fixed", seed="test", overrides=None):
    """Fake judgments for program/browser checks. Never count them as model reviews."""
    prefix = prefix or root.name
    cal.stage(root, REVIEW, model, settings, seed)
    _, packets, key = cal.validate(root)
    for pid, packet in packets.items():
        path = root / "responses" / f"{pid}.md"
        text = "\n".join(f"evidence {cid} in {prefix}" for cid in packet)
        path.write_text(text + "\n</script><img src=x onerror=alert(1)>", encoding="utf8")
    cal.prepare(root, "program fixture")
    for pid, packet in packets.items():
        path = root / "grading" / f"{pid}.json"
        form = cal.load(path)
        form.update(session=prefix + pid, contamination=False)
        for cid, variant in packet.items():
            kind = "defect" if key[cid]["defect"] == variant else "control"
            decision = (overrides or {}).get((cid, kind), "issue" if kind == "defect" else "clear")
            form["checks"][cid].update(decision=decision, reason="synthetic < & > </script><img src=x>",
                                        evidence=f"evidence {cid} in {prefix}")
        put(path, form)
    return root


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name).resolve()
        self.run = self.base / "審查 1 & 50%"
        self.next = self.base / "second"
        self.suite, self.key = cal.catalog()
        self.total = len(self.key)
        self.cid, self.other = list(self.key)[:2]

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-X", "utf8", str(Path(cal.__file__)), *args],
                           capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(p.returncode, code, p.stdout[:200] + p.stderr[:200])
        return p

    def rewrite(self, change):
        path = next((self.run / "grading").glob("*.json"))
        form = cal.load(path)
        change(form, next(iter(form["checks"].values())))
        put(path, form)
        return path

    def test_bank_enforces_distinct_controls_unique_ids_and_matching_keys(self):
        self.cli("check-suite")
        with patch.object(cal, "BANK", self.base):
            for knob in ("duplicate", "empty", "same", "unknown", "mismatch", "typo"):
                with self.subTest(knob=knob):
                    s, key = copy.deepcopy(self.suite), copy.deepcopy(self.key)
                    case = s["cases"][0]
                    if knob == "duplicate":
                        s["cases"].append(case)
                    elif knob == "empty":
                        s["cases"] = []
                    elif knob == "same":
                        case["variants"]["a"] = case["variants"]["b"]
                    elif knob == "unknown":
                        key[self.cid]["defect"] = "c"
                    elif knob == "mismatch":
                        key["extra"] = {}
                    else:
                        key[self.cid]["criterion"] = " "
                    put(self.base / "cases.json", s)
                    put(self.base / "key.json", key)
                    with self.assertRaises(ValueError):
                        cal.catalog()

    def test_stage_blind_and_counterparts_separate(self):
        self.cli("stage", "--out", self.run, "--review", REVIEW, "--model", "demo")
        run, packets, key = cal.validate(self.run)
        seen = set()
        for pid, packet in packets.items():
            task = (self.run / "tasks" / pid / "task.txt").read_text(encoding="utf-8")
            self.assertNotIn(str(REVIEW), task)
            self.assertNotIn("key.json", task)
            for cid, variant in packet.items():
                sample = next(c["variants"] for c in self.suite["cases"] if c["id"] == cid)
                self.assertIn(sample[variant], task)
                self.assertNotIn(sample["b" if variant == "a" else "a"], task)
                self.assertNotIn(key[cid]["criterion"], task)
                self.assertNotIn(key[cid]["control"], task)
                self.assertNotIn((cid, variant), seen)
                seen.add((cid, variant))
        self.assertEqual(len(seen), 2 * self.total)
        self.assertFalse(list((self.run / "grading").iterdir()))
        self.assertEqual(run["inputs"], {p: cal.sha(self.run / "tasks" / p / "task.txt") for p in packets})

    def test_fresh_output_and_protected_review_directory(self):
        review = self.base / "review"
        review.mkdir()
        (review / "SKILL.md").write_text("test", encoding="utf8")
        for target in (self.base, review / "outputs", cal.BANK / "temp"):
            with self.assertRaises(ValueError):
                cal.stage(target, review, "model", "UNKNOWN", "test")

    def test_no_answer_blank_ungraded_and_zero_denominators(self):
        cal.stage(self.run, REVIEW, "model", "UNKNOWN", "stage")
        pid = next(iter(cal.validate(self.run)[1]))
        path = self.run / "responses" / (pid + ".md")
        for raw in ("", " \n"):
            path.write_text(raw, encoding="utf8")
            data = json.loads(self.cli("score", self.run, "--json", code=3).stdout)
            self.assertEqual(data["status"], "NOT_RUN")
            self.assertEqual(data["summary"]["counts"]["NOT_RUN"], self.total * 2)
            self.assertIsNone(data["summary"]["detection"]["percent"])
            self.assertIsNone(data["summary"]["false_alarm"]["percent"])
            self.assertFalse(cal.prepare(self.run, "grader")["prepared"])
        path.write_text("reply", encoding="utf8")
        self.assertEqual(cal.score(self.run)["status"], "PARTIAL")
        self.cli("prepare", self.run, "--grader", "grader")
        self.assertIn("UNKNOWN", self.cli("score", self.run, code=3).stdout)
        self.assertGreater(cal.score(self.run)["summary"]["counts"]["INCOMPLETE"], 0)

    def test_all_correct_includes_same_source_and_positive_controls(self):
        data = cal.score(fixture(self.run))
        m = data["summary"]
        self.assertEqual(data["status"], "COMPLETE")
        self.assertEqual((m["counts"]["TP"], m["counts"]["TN"]), (self.total, self.total))
        self.assertEqual(m["detection"]["percent"], 100)
        self.assertEqual(m["discrimination"]["percent"], 100)
        self.assertEqual(m["false_alarm"]["percent"], 0)
        self.assertGreaterEqual(data["categories"]["same-source"]["planned"], 4)
        self.assertEqual(sum(c["planned"] for c in data["categories"].values()), 2 * self.total)

    def test_always_flag_and_never_flag_are_distinguishable(self):
        for choice, detection, fp in (("issue", 100, 100), ("clear", 0, 0)):
            config = {(cid, kind): choice for cid in self.key for kind in ("defect", "control")}
            data = cal.score(fixture(self.base / choice, overrides=config))
            m = data["summary"]
            self.assertEqual(data["status"], "COMPLETE")
            self.assertEqual(m["detection"]["percent"], detection)
            self.assertEqual(m["false_alarm"]["percent"], fp)
            self.assertEqual(m["discrimination"]["percent"], 0)
            self.assertEqual(m["precision"]["percent"], 50 if choice == "issue" else None)

    def test_misses_and_false_alarms_have_separate_denominators(self):
        cfg = {(self.cid, "defect"): "clear", (self.other, "control"): "issue",
               (self.cid, "control"): "uncertain"}
        data = cal.score(fixture(self.run, overrides=cfg))
        m = data["summary"]
        self.assertEqual(data["status"], "PARTIAL")
        self.assertEqual(m["miss"], cal.rate(1, self.total))
        self.assertEqual(m["false_alarm"], cal.rate(1, self.total - 1))
        self.assertEqual(m["counts"]["UNASSESSABLE"], 1)
        self.assertEqual(m["discrimination"], cal.rate(self.total - 2, self.total - 1))
        self.assertEqual(m["pair_coverage"], cal.rate(self.total - 1, self.total))

    def test_extra_findings_never_inflate_target_metrics(self):
        fixture(self.run)
        def inject(form, item):
            item["extras"] = [dict(status=k, evidence=v, reason="extra") for k, v in
                              zip(cal.EXTRAS, ("evidence", "in", "</script>"))]
        self.rewrite(inject)
        data = cal.score(self.run)
        self.assertEqual(data["status"], "PARTIAL")
        self.assertEqual(data["summary"]["extra_findings"], dict.fromkeys(cal.EXTRAS, 1))
        self.assertEqual(data["summary"]["counts"]["FP"], 0)
        self.rewrite(lambda f, item: item["extras"].append(item["extras"][0]))
        with self.assertRaises(ValueError):
            cal.score(self.run)

    def test_valid_additional_control_gap_is_reported_separately(self):
        fixture(self.run)
        data = cal.score(self.run)
        control = next(x for x in data["rows"] if x["kind"] == "control")
        path = self.run / "grading" / (control["packet"] + ".json")
        form = cal.load(path)
        form["checks"][control["id"]]["extras"].append(
            dict(status="valid", evidence="evidence", reason="different issue"))
        put(path, form)
        after = cal.score(self.run)
        self.assertEqual(after["summary"]["counts"], data["summary"]["counts"])
        self.assertEqual(after["summary"]["controls_with_other_issues"], cal.rate(1, self.total))
        self.assertIn("另有發現", cal.html_report(after))

    def test_same_text_is_disclosed_even_with_separate_session_ids(self):
        fixture(self.run)
        fixture(self.next)
        for source in (self.run / "responses").iterdir():
            target = self.next / "responses" / source.name
            target.write_bytes(source.read_bytes())
            grade = self.next / "grading" / (source.stem + ".json")
            form = cal.load(grade)
            form["response_sha256"] = cal.sha(target)
            for item in form["checks"].values():
                item["evidence"] = item["evidence"].replace(self.next.name, self.run.name)
            put(grade, form)
        data = cal.compare(self.run, self.next)
        self.assertEqual(len(data["identical_responses"]), len(data["before"]["packets"]))
        self.assertIn("請核對獨立性", cal.html_report(data))

    def test_invalid_missing_or_redirected_extra_findings(self):
        fixture(self.run)
        for text in ("missing extra quote", "", "  "):
            self.rewrite(lambda f, item: item.update(
                extras=[dict(status="valid", evidence=text, reason="extra")]))
            with self.assertRaises(ValueError):
                cal.score(self.run)

    def test_contaminated_packet_excluded_and_visible(self):
        fixture(self.run)
        path = self.rewrite(lambda f, item: f.update(contamination=True))
        data = cal.score(self.run)
        n = len(cal.load(path)["checks"])
        self.assertEqual(data["summary"]["counts"]["CONTAMINATED"], n)
        self.assertEqual(data["summary"]["evaluated"], cal.rate(2 * self.total - n, 2 * self.total))
        self.assertEqual(data["status"], "PARTIAL")

    def test_cannot_rebind_edited_or_missing_transcript(self):
        fixture(self.run)
        path = next((self.run / "responses").glob("*.md"))
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        self.assertEqual(cal.prepare(self.run, "grader")["prepared"], [])
        self.cli("score", self.run, code=2)
        path.unlink()
        self.cli("score", self.run, code=2)
        path.write_bytes(original)
        self.cli("score", self.run)

    def test_wrong_grade_transcript_excerpts_and_missing_metadata(self):
        fixture(self.run)
        path = next((self.run / "grading").glob("*.json"))
        base = path.read_bytes()
        for key, value in (("evidence", "not in transcript"), ("reason", "  "), ("decision", "pass"),
                           ("session", ""), ("contamination", "false"), ("packet", "P99"), ("checks", {}),
                           ("grader", None), ("extras", [{"status": "bad"}])):
            with self.subTest(field=key):
                form = cal.load(path)
                obj = form if key in form else next(iter(form["checks"].values()))
                obj[key] = value
                put(path, form)
                with self.assertRaises((ValueError, KeyError)):
                    cal.score(self.run)
                path.write_bytes(base)

    def test_duplicate_json_properties_rejected(self):
        fixture(self.run)
        path = self.run / "run.json"
        path.write_text('{"format":"x","format":"y"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            cal.score(self.run)

    def test_extra_inputs_wrong_packet_changed_key_or_metadata(self):
        fixture(self.run)
        path = next((self.run / "tasks").glob("*/task.txt"))
        original = path.read_bytes()
        added = path.parent / "notes.md"
        added.write_text("unexpected", encoding="utf8")
        with self.assertRaises(ValueError):
            cal.score(self.run)
        added.unlink()
        path.write_bytes(original + b"!")
        with self.assertRaises(ValueError):
            cal.score(self.run)
        path.write_bytes(original)
        manifest = self.run / "run.json"
        raw = manifest.read_bytes()
        for k, v in (("bank_sha256", "0"*64), ("inputs", {}), ("model", "other"), ("seed", "different")):
            data = cal.load(manifest)
            data[k] = v
            put(manifest, data)
            with self.assertRaises(ValueError):
                cal.score(self.run)
            manifest.write_bytes(raw)

    def test_comparison_separates_stable_mistakes_and_regressions(self):
        cfg = {(self.cid, "defect"): "clear", (self.other, "defect"): "clear"}
        fixture(self.run, overrides=cfg)
        cfg = {(self.cid, "defect"): "clear", (self.other, "control"): "issue"}
        fixture(self.next, overrides=cfg)
        data = cal.compare(self.run, self.next)
        self.assertEqual(data["mode"], "REPEAT")
        self.assertEqual(data["changes"], {"BOTH_CORRECT": 2*self.total - 3, "BOTH_WRONG": 1,
                                          "GAIN": 1, "LOSS": 1, "EXCLUDED": 0})
        self.assertEqual(data["agreement"], cal.rate(2*self.total - 2, 2*self.total))

    def test_comparison_modes_and_missing_pairs(self):
        fixture(self.run)
        for mode, model, settings in (("UNKNOWN", "UNKNOWN", "fixed"), ("CROSS_MODEL", "B", "fixed"),
                                      ("SETTINGS_CHANGE", "synthetic", "changed")):
            candidate = fixture(self.base / mode, model=model, settings=settings,
                                overrides={(self.cid, "control"): "uncertain"})
            result = cal.compare(self.run, candidate)
            self.assertEqual(result["mode"], mode)
            self.assertEqual(result["changes"]["EXCLUDED"], 1)
            self.assertEqual(result["agreement"]["denominator"], 2*self.total - 1)
            self.assertEqual(result["status"], "PARTIAL")

    def test_different_inputs_and_reused_sessions_are_not_replicates(self):
        fixture(self.run)
        with self.assertRaises(ValueError):
            cal.compare(self.run, self.run)
        with self.assertRaises(ValueError):
            cal.compare(self.run, fixture(self.next, seed="other"))
        with self.assertRaisesRegex(ValueError, "Session reused"):
            cal.compare(self.run, fixture(self.base / "copy", prefix=self.run.name))
        files = list((self.run / "grading").glob("*.json"))
        item = cal.load(files[1])
        item["session"] = cal.load(files[0])["session"]
        put(files[1], item)
        with self.assertRaises(ValueError):
            cal.score(self.run)

    def test_swapped_review_manual_rejected(self):
        fixture(self.run)
        other = self.base / "manual"
        other.mkdir()
        (other / "SKILL.md").write_text("different", encoding="utf8")
        cal.stage(self.next, other, "B", "settings", "test")
        with self.assertRaisesRegex(ValueError, "identical packets"):
            cal.compare(self.run, self.next)

    def test_offline_cli_html_read_only_escape_no_overwrite(self):
        fixture(self.run)
        fixture(self.next)
        def hashes():
            return {p: (cal.sha(p), p.stat().st_mtime_ns) for p in self.run.rglob("*") if p.is_file()}
        original = hashes()
        page = self.base / "判準 # & 1.html"
        result = json.loads(self.cli("compare", self.run, self.next, "--json", "--html", page).stdout)
        self.assertEqual(result["agreement"]["percent"], 100)
        doc = page.read_text(encoding="utf8")
        self.assertNotIn("<img", doc)
        self.assertIn("&lt;img", doc)
        self.assertIn("default-src 'none'", doc)
        self.assertNotIn("https://", doc)
        self.cli("score", self.run, "--html", page, code=2)
        self.cli("score", self.run, "--html", self.run / "tasks" / "other.html", code=2)
        self.cli("score", self.run, "--html", self.base / "other.json", code=2)
        self.assertEqual(hashes(), original)


if __name__ == "__main__":
    unittest.main()
