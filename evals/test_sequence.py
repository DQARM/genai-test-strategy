"""Specification-level path, recovery, observability and non-regression controls."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from itertools import product
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

import discover
from calibrate import load, rate, save
from discovery.machine import Machine
from discovery.sequence import analyze
from discovery.sequence_report import lines, render


def fixture(name="dispatch"):
    return load(discover.EXAMPLES / (name + "-sequence.json"))


def single():
    return dict(format="sequence-model-v1", product="instrument", basis="panel contract",
                scope="lamp", contexts=["auto"], initial="idle", states=["idle"], events=["tick"],
                sources={"lamp": dict(kind="state", group="display")}, state_source="lamp",
                transitions=[{"id": "T", "from": "idle", "event": "tick", "to": "idle",
                              "kind": "normal", "basis": "stays idle"}],
                original=[], proposed=[dict(id="sample", context="auto", setup=state("idle"),
                                             steps=[tick(), tick()])])


def state(value):
    return dict(source="lamp", value=value)


def tick():
    return dict(event="tick", checks={"state": state("idle")})


def case(result, key):
    return result["cases"]["proposed"][key]


def metric(data, group, check="complete", stage="proposed"):
    return data["totals"][stage][group][check]


def cli(*args):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            rc = discover.main([str(a) for a in args])
        except SystemExit as e:
            rc = e.code
    return rc, out.getvalue(), err.getvalue()


class Paths(unittest.TestCase):
    def test_all_edges_cannot_replace_ordered_pairs(self):
        data = analyze(fixture())
        self.assertEqual(data["status"], "COVERED")
        self.assertEqual(metric(data, "transitions", stage="original"), rate(4, 4))
        self.assertEqual(metric(data, "sequences", stage="original"), rate(4, 5))
        self.assertEqual(metric(data, "sequences"), rate(5, 5))
        gained = [r for r in data["groups"]["sequences"] if r["check_change"] == "GAINED"]
        self.assertEqual([r["rules"] for r in gained], [["AGAIN", "DELAY"]])
        self.assertEqual(gained[0]["path"], ["SEND", "DELAY", "AGAIN", "DELAY"])

    def test_reverse_rewrite_keeps_the_loss(self):
        doc = fixture()
        result = analyze(doc, proposed=doc["original"], original=doc["proposed"])
        self.assertEqual(result["status"], "REVIEW")
        self.assertEqual([r["rules"] for r in result["groups"]["sequences"]
                          if r["check_change"] == "LOST"], [["AGAIN", "DELAY"]])

    def test_same_events_in_different_cases_do_not_form_pair(self):
        doc = single()
        doc["proposed"][0]["steps"].pop()
        doc["proposed"].append(dict(doc["proposed"][0], id="B"))
        data = analyze(doc)
        self.assertEqual(metric(data, "transitions"), rate(1, 1))
        self.assertEqual(metric(data, "sequences", "hit"), rate(0, 1))

    def test_repeated_loop_counts_once_with_locations(self):
        doc = single()
        doc["proposed"][0]["steps"] += [tick(), tick()]
        d = analyze(doc)
        self.assertEqual(metric(d, "sequences"), rate(1, 1))
        refs = d["groups"]["sequences"][0]["proposed"]["refs"]
        self.assertEqual([(x["start"], x["end"]) for x in refs], [(1, 2), (2, 3), (3, 4)])

    def test_length_includes_lower_orders_and_does_not_stop_at_cycles(self):
        doc = single()
        self.assertEqual(metric(analyze(doc, depth=4), "sequences"), rate(1, 3))
        doc["proposed"][0]["steps"].extend([tick(), tick()])
        self.assertEqual(metric(analyze(doc, depth=4), "sequences"), rate(3, 3))
        self.assertEqual(analyze(doc, depth=4)["status"], "COVERED")

    def test_state_dependent_rejection_keeps_assertions(self):
        doc = fixture("gateway")
        before = analyze(doc)
        step = case(before, "DUP-1")["steps"][-1]
        self.assertEqual((step["state"], step["event"], step["kind"]), ("active", "add", "reject"))
        self.assertTrue(step["complete"])
        doc["proposed"][-1]["steps"][-1]["checks"].pop("count")
        self.assertFalse(case(analyze(doc), "DUP-1")["complete"])

    def test_unknown_event_rule_is_not_a_rejection_and_stops_suffix(self):
        doc = fixture("gateway")
        sample = doc["proposed"][0]
        sample["steps"].insert(1, deepcopy(sample["steps"][0]))
        data = analyze(doc, proposed=[sample])
        steps = case(data, "PERSIST")["steps"]
        self.assertEqual([s["reason"] for s in steps[1:]], ["NO_RULE", "UNRESOLVED", "UNRESOLVED"])
        self.assertEqual(metric(data, "transitions", "hit"), rate(1, 9))
        self.assertEqual({g["event"] for g in data["spec_gaps"]}, {"add", "power_loss"})

    def test_exclusions_require_basis_and_cannot_silently_count(self):
        doc = fixture()
        doc["proposed"][0]["steps"][0]["event"] = "retry"
        d = analyze(doc)
        self.assertEqual(case(d, "DIRECT")["steps"][0]["reason"], "EXCLUDED")
        self.assertEqual(d["status"], "REVIEW")
        doc["exclude"][0]["basis"] = "UNKNOWN"
        with self.assertRaises(ValueError):
            analyze(doc)

    def test_no_scope_and_no_measurement_are_not_full_coverage(self):
        doc = single()
        self.assertEqual(metric(analyze(doc), "recoveries"), rate(0, 0))
        doc.update(transitions=[], proposed=[])
        data = analyze(doc)
        self.assertEqual(data["status"], "NO_SCOPE")
        self.assertIsNone(metric(data, "transitions")["percent"])
        self.assertIn("UNKNOWN", "\n".join(lines(data)))

    def test_missing_design_keeps_known_denominator(self):
        d = analyze(fixture(), proposed=[])
        self.assertEqual(metric(d, "sequences"), rate(0, 5))
        self.assertEqual(metric(d, "states", "hit"), rate(0, 4))
        self.assertEqual(d["status"], "REVIEW")

    def test_disjoint_guards_cannot_cross_or_cover_each_other(self):
        doc = single()
        doc["contexts"].append("manual")
        doc["transitions"][0]["contexts"] = ["auto"]
        doc["transitions"].append(dict(doc["transitions"][0], id="M", contexts=["manual"], kind="reject"))
        d = analyze(doc)
        self.assertEqual([w["rules"] for w in d["groups"]["sequences"]], [["T", "T"], ["M", "M"]])
        self.assertEqual(metric(d, "sequences"), rate(1, 2))
        doc["proposed"].append(dict(doc["proposed"][0], id="second", context="manual"))
        self.assertEqual(analyze(doc)["status"], "COVERED")

    def test_unreachable_state_and_edges_are_reported_separately(self):
        doc = single()
        doc["states"].append("service")
        doc["transitions"].append({**doc["transitions"][0], "id": "U", "from": "service"})
        d = analyze(doc)
        self.assertEqual(d["spec_gaps"][0]["rules"], ["U"])
        self.assertEqual(metric(d, "transitions"), rate(1, 1))
        self.assertEqual(d["status"], "REVIEW")

    def test_shortest_setup_produces_a_replayable_witness(self):
        for name in ("gateway", "dispatch"):
            doc = fixture(name)
            d = analyze(doc, depth=4)
            edges = {e["id"]: e for e in doc["transitions"]}
            for rows in d["groups"].values():
                for row in rows:
                    current = doc["initial"]
                    for key in row["path"]:
                        self.assertEqual(current, edges[key]["from"])
                        current = edges[key]["to"]
                    if "rules" in row:
                        self.assertEqual(row["path"][-len(row["rules"]):], row["rules"])

    def test_small_graphs_against_independent_event_words(self):
        rng = random.Random(1502)
        for _ in range(75):
            doc = single()
            doc.update(states=["idle", "high", "end"], events=["tick", "toggle"], transitions=[], proposed=[])
            edges = {}
            for s, e in product(doc["states"], doc["events"]):
                if rng.randrange(4):
                    key = s + "-" + e
                    dest = rng.choice(doc["states"])
                    edges[s, e] = key, dest
                    doc["transitions"].append({"id": key, "basis": "table", "from": s, "event": e,
                                               "to": dest, "kind": "normal"})
            want = set()
            for events in product(doc["events"], repeat=6):
                current, flow = "idle", []
                for e in events:
                    if (current, e) not in edges:
                        break
                    key, current = edges[current, e]
                    flow.append(key)
                    for n in range(2, min(len(flow), 4)+1):
                        want.add(tuple(flow[-n:]))
            result = analyze(doc, depth=4)
            self.assertEqual({tuple(t["rules"]) for t in result["groups"]["sequences"]}, want)



class Recovery(unittest.TestCase):
    def test_gateway_detects_drop_in_protection(self):
        d = analyze(fixture("gateway"))
        self.assertEqual(metric(d, "states"), rate(6, 6))
        self.assertEqual(metric(d, "transitions", "hit"), rate(8, 9))
        self.assertEqual(metric(d, "transitions"), rate(6, 9))
        self.assertEqual(metric(d, "failures"), rate(2, 2))
        self.assertEqual(metric(d, "recoveries", "hit"), rate(1, 2))
        self.assertEqual(metric(d, "recoveries"), rate(0, 2))
        self.assertEqual(metric(d, "recoveries", stage="original"), rate(1, 2))
        self.assertEqual(case(d, "DROP-1")["recoveries"][0]["status"], "WEAK")
        self.assertEqual(case(d, "CUT-1")["recoveries"][0]["status"], "INCOMPLETE")

    def test_restoring_both_sequences_still_leaves_other_gaps(self):
        doc = fixture("gateway")
        doc["proposed"][1] = doc["original"][1]
        doc["proposed"][2]["steps"][-1]["checks"]["v6"]["uncertainty_ms"] = 100
        d = analyze(doc)
        self.assertEqual(metric(d, "recoveries"), rate(2, 2))
        self.assertEqual(d["status"], "REVIEW")

    def test_trigger_not_assumed_from_event(self):
        doc = fixture()
        doc["proposed"][1]["steps"][1]["checks"].pop("expired")
        d = analyze(doc)
        self.assertEqual(metric(d, "failures", "hit"), rate(1, 1))
        self.assertEqual(metric(d, "failures"), rate(0, 1))
        self.assertEqual(metric(d, "recoveries"), rate(0, 1))
        self.assertFalse(case(d, "TWICE")["steps"][-1]["entry"])

    def test_failure_without_specified_trigger_probe(self):
        doc = fixture()
        del doc["transitions"][1]["checks"]
        for step in doc["proposed"][1]["steps"]:
            step["checks"].pop("expired", None)
        d = analyze(doc)
        self.assertEqual(d["spec_gaps"][0]["kind"], "NO_FAULT_PROBE")
        self.assertEqual(metric(d, "failures"), rate(0, 1))

    def test_absent_restore_is_visible_in_denominator(self):
        doc = fixture()
        del doc["transitions"][1]["restore"]
        d = analyze(doc)
        self.assertEqual(d["spec_gaps"][0]["kind"], "NO_RESTORE")
        self.assertEqual(metric(d, "recoveries"), rate(0, 1))
        self.assertIsNone(d["groups"]["recoveries"][0]["path"])
        self.assertIn("UNKNOWN", "\n".join(lines(d)))

    def test_no_recovery_route_within_approved_step_limit(self):
        doc = fixture("gateway")
        source = doc["original"][1]
        self.assertEqual(case(analyze(doc, proposed=[source]), "CUT-1")["recoveries"][0]["status"], "CHECKED")
        doc["transitions"][2]["restore"]["within"] = 1
        d = analyze(doc, proposed=[source])
        self.assertIn("NO_ROUTE", [g["kind"] for g in d["spec_gaps"]])
        self.assertEqual(case(d, "CUT-1")["recoveries"][0]["status"], "STEP_LIMIT")
        self.assertEqual(metric(d, "recoveries", "hit"), rate(0, 2))

    def test_another_fault_interrupts_recovery(self):
        doc = fixture("gateway")
        doc["transitions"][3].update(kind="failure", restore=dict(via="BACK", within=1),
                                     checks={"power": dict(source="meter", value=True)})
        sample = doc["original"][1]
        sample["steps"][2]["checks"]["power"] = dict(source="meter", value=True)
        d = analyze(doc, proposed=[sample])
        self.assertEqual([r["status"] for r in case(d, "CUT-1")["recoveries"]], ["INTERRUPTED", "CHECKED"])
        self.assertEqual(metric(d, "recoveries"), rate(1, 3))

    def test_undefined_step_during_recovery(self):
        doc = fixture()
        sample = doc["proposed"][1]
        sample["steps"][2]["event"] = "confirm"
        d = analyze(doc)
        self.assertEqual(case(d, "TWICE")["recoveries"][0]["status"], "UNRESOLVED")
        self.assertEqual(metric(d, "recoveries", "hit"), rate(0, 1))

    def test_incomplete_second_attempt_not_hidden_by_complete_first(self):
        doc = fixture()
        doc["proposed"][1]["steps"] = doc["proposed"][1]["steps"][:4]
        d = analyze(doc)
        self.assertEqual(metric(d, "recoveries"), rate(1, 1))
        trace = case(d, "TWICE")
        self.assertEqual([a["status"] for a in trace["recoveries"]], ["CHECKED", "INCOMPLETE"])
        self.assertFalse(trace["complete"])
        self.assertIn("TWICE", d["totals"]["proposed"]["weak"])

    def test_wrong_recovery_does_not_end_an_outage(self):
        doc = fixture("gateway")
        doc["transitions"][2]["restore"]["via"] = "UP"
        d = analyze(doc, proposed=[doc["original"][1]])
        self.assertEqual(case(d, "CUT-1")["recoveries"][0]["status"], "INTERRUPTED")
        self.assertEqual(metric(d, "recoveries", "hit"), rate(0, 2))


class Observation(unittest.TestCase):
    def test_setup_missing_keeps_inputs_but_invalidates_chain(self):
        doc = single()
        doc["proposed"][0].pop("setup")
        d = analyze(doc)
        self.assertEqual(case(d, "sample")["initial_issues"], ["MISSING"])
        self.assertEqual(metric(d, "transitions", "hit"), rate(1, 1))
        self.assertEqual(metric(d, "states"), rate(0, 1))

    def test_missing_intermediate_state_cannot_be_repaired_by_final_state(self):
        doc = single()
        doc["proposed"][0]["steps"][0].pop("checks")
        trace = case(analyze(doc), "sample")["steps"]
        self.assertEqual(trace[0]["issues"]["state"], ["MISSING"])
        self.assertTrue(trace[1]["local"])
        self.assertFalse(trace[1]["complete"])

    def test_command_reply_cannot_stand_in_for_peer(self):
        d = analyze(fixture("gateway"))
        issues = case(d, "PERSIST")["steps"][2]["issues"]
        self.assertEqual(issues, {"v4": ["WRONG_SOURCE"], "v6": ["MISSING"]})
        self.assertEqual(d["aliases"][0]["states"], ["active", "writing"])
        self.assertEqual(d["aliases"][0]["value"], 200)

    def test_same_source_even_with_a_different_label(self):
        doc = fixture()
        doc["sources"]["receiver"]["group"] = "worker"
        d = analyze(doc)
        self.assertEqual({g["kind"] for g in d["spec_gaps"]}, {"SHARED_SOURCE"})
        self.assertEqual(metric(d, "recoveries"), rate(0, 1))

    def test_unknown_expected_value_must_not_be_inferred_from_cases(self):
        doc = fixture()
        doc["transitions"][2]["checks"]["copies"].pop("value")
        d = analyze(doc)
        self.assertIn("NO_ORACLE", [g["kind"] for g in d["spec_gaps"]])
        self.assertEqual(metric(d, "observations")["denominator"], 8)
        self.assertEqual(d["status"], "REVIEW")

    def test_partial_assertions_cannot_be_pooled_across_steps(self):
        doc = fixture()
        a, b = deepcopy(doc["proposed"][0]), deepcopy(doc["proposed"][0])
        b["id"] = "partial"
        del a["steps"][0]["checks"]["reply"]
        del b["steps"][0]["checks"]["state"]
        d = analyze(doc, proposed=[a,b])
        row = next(t for t in d["groups"]["transitions"] if t["rule"] == "SEND")
        self.assertTrue(row["proposed"]["hit"])
        self.assertFalse(row["proposed"]["complete"])
        self.assertEqual(metric(d, "observations"), rate(2, 8))

    def test_wrong_type_is_a_mismatch_even_when_python_would_coerce(self):
        doc = fixture()
        doc["proposed"][0]["steps"][1]["checks"]["copies"]["value"] = True
        d = analyze(doc)
        self.assertEqual(case(d, "DIRECT")["steps"][1]["issues"]["copies"], ["MISMATCH"])
        self.assertEqual(metric(d, "transitions"), rate(4, 4))
        self.assertEqual(d["status"], "REVIEW")

    def test_unknown_extra_signal_is_reviewable(self):
        doc = single()
        doc["proposed"][0]["steps"][1]["checks"]["new"] = state("idle")
        self.assertEqual(case(analyze(doc), "sample")["steps"][-1]["issues"]["new"], ["UNSPECIFIED_CHECK"])

    def test_timing_is_an_interval_around_an_event_relative_time(self):
        for at, uncertainty, reason in [(0, 0, None), (10000, 0, None), (9900, 100, None),
                                        (9900, 101, "UNCERTAIN_TIME"), (12000, 3000, "UNCERTAIN_TIME"),
                                        (10, 11, "UNCERTAIN_TIME"), (10011, 10, "LATE"),
                                        (9900, None, "NO_TIMING"), (None, 10, "NO_TIMING")]:
            with self.subTest(at=at, uncertainty=uncertainty):
                doc = fixture("gateway")
                check = doc["proposed"][2]["steps"][-1]["checks"]["v6"]
                for k, v in (("at_ms", at), ("uncertainty_ms", uncertainty)):
                    if v is None:
                        check.pop(k)
                    else:
                        check[k] = v
                d = analyze(doc)
                issues = case(d, "DROP-1")["steps"][-1]["issues"]
                self.assertEqual(issues, {"v6": [reason]} if reason else {})
                self.assertEqual(metric(d, "recoveries"), rate(int(reason is None), 2))

    def test_nonconcrete_or_unsafe_values_rejected(self):
        for v in ("TBD", None, {}, [], float("nan"), 2**53):
            doc = single()
            doc["proposed"][0]["steps"][0]["checks"]["state"]["value"] = v
            with self.subTest(value=v), self.assertRaises(ValueError):
                analyze(doc)



class RecoveryTiming(unittest.TestCase):
    def setUp(self):
        self.doc = fixture("gateway")
        self.step = self.doc["proposed"][2]["steps"][-1]
        self.step["checks"]["v6"]["uncertainty_ms"] = 100
        self.clock = self.step["recovery_time"]

    def test_boundary_and_clock_uncertainty_are_separate_from_step_coverage(self):
        self.clock.update(at_ms=14900, uncertainty_ms=100)
        self.assertEqual(metric(analyze(self.doc), "recoveries"), rate(1, 2))
        self.clock["at_ms"] += 1
        result = analyze(self.doc)
        self.assertEqual(metric(result, "recoveries"), rate(0, 2))
        step = case(result, "DROP-1")["steps"][-1]
        self.assertEqual(step["time_issues"], ["UNCERTAIN_TIME"])
        self.assertTrue(step["complete"])
        self.assertFalse(case(result, "DROP-1")["complete"])

    def test_late_clock_and_wrong_source_retained_together(self):
        self.clock.update(clock="store", at_ms=17000)
        result = analyze(self.doc)
        self.assertEqual(case(result, "DROP-1")["steps"][-1]["time_issues"], ["LATE", "WRONG_CLOCK"])
        self.assertIn("復原量測時鐘不符", "\n".join(lines(result)))

    def test_missing_timing_only_when_required(self):
        self.step.pop("recovery_time")
        result = analyze(self.doc)
        self.assertEqual(case(result, "DROP-1")["steps"][-1]["time_issues"], ["NO_TIMING"])
        goal = next(r["restore"] for r in self.doc["transitions"] if r["id"] == "DROP")
        del goal["by_ms"], goal["clock"]
        self.assertEqual(metric(analyze(self.doc), "recoveries"), rate(1, 2))

    def test_invalid_clock_or_negative_uncertainty(self):
        self.clock["uncertainty_ms"] = -1
        with self.assertRaises(ValueError):
            analyze(self.doc)
        self.clock["uncertainty_ms"] = 0
        self.doc["transitions"][6]["restore"]["clock"] = "api"
        with self.assertRaises(ValueError):
            analyze(self.doc)

    def test_orphan_timing_not_used_for_next_outage(self):
        doc = fixture()
        doc["proposed"][1]["steps"][0]["recovery_time"] = dict(clock="timer", at_ms=15, uncertainty_ms=1)
        data = analyze(doc)
        self.assertEqual(data["status"], "REVIEW")
        self.assertEqual(case(data, "TWICE")["steps"][0]["time_issues"], ["UNSPECIFIED_CHECK"])


class ValidationAndCLI(unittest.TestCase):
    def test_ambiguous_guard_or_exclusion_fails_closed(self):
        for kind in ("exclude", "reject"):
            doc = single()
            if kind == "exclude":
                doc["exclude"] = [{"id": "X", "basis": "out", "from": "idle", "event": "tick"}]
            else:
                doc["transitions"].append(dict(doc["transitions"][0], id="R", kind=kind))
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                analyze(doc)

    def test_recovery_reference_must_match_guard_and_kind(self):
        for via in ("missing", "SEND", "AGAIN"):
            doc = fixture()
            if via == "AGAIN":
                doc["contexts"].append("other")
                doc["transitions"][2]["contexts"] = ["other"]
            doc["transitions"][1]["restore"]["via"] = via
            with self.assertRaisesRegex(ValueError, "recovery"):
                analyze(doc)

    def test_unknown_fields_malformed_references_and_types(self):
        for change in (
            lambda d: d.update(format="future"), lambda d: d.update(initial="ghost"),
            lambda d: d["states"].append("new"), lambda d: d["transitions"][0].update(when=True),
            lambda d: d["transitions"][0].update(to="ghost"),
            lambda d: d["proposed"].append(d["proposed"][0]),
            lambda d: d["proposed"][0].update(covers=["SEND"]), lambda d: d["proposed"][0].update(context="else"),
            lambda d: d["proposed"][0].update(steps=[]), lambda d: d["proposed"][0]["setup"].update(source="x"),
            lambda d: d["transitions"][1]["restore"].update(within=True),
            lambda d: d["proposed"][0]["steps"][0]["checks"]["reply"].update(at_ms=-1),
            lambda d: d["transitions"][0]["checks"]["reply"].update(by_ms=1.5),
            lambda d: d["transitions"][2]["checks"]["copies"].update(independent_of=["absent"]),
            lambda d: d["proposed"][0]["steps"][0].update(event="imaginary"),
        ):
            doc = fixture()
            change(doc)
            with self.subTest(line=change.__code__.co_firstlineno), self.assertRaises(ValueError):
                analyze(doc)

    def test_malformed_suffix_is_still_validated(self):
        doc = fixture()
        sample = doc["proposed"][0]
        sample["steps"][0]["event"] = "retry"
        sample["steps"][1]["checks"]["state"]["value"] = None
        with self.assertRaises(ValueError):
            analyze(doc)

    def test_max_depth_case_and_expansion_limits(self):
        for depth in (1, 5, False):
            with self.assertRaises(ValueError):
                Machine(single(), depth)
        doc = single()
        doc["proposed"][0]["steps"] = [tick()] * 256
        self.assertEqual(analyze(doc)["status"], "COVERED")
        doc["proposed"][0]["steps"].append(tick())
        with self.assertRaises(ValueError):
            analyze(doc)
        doc = single()
        doc["events"] = [str(i) for i in range(12)]
        doc["transitions"] = [dict(doc["transitions"][0], id=name, event=name) for name in doc["events"]]
        with self.assertRaisesRegex(ValueError, "Too many sequence"):
            Machine(doc, 4)

    def test_original_documents_are_not_mutated_or_included_in_model_hash(self):
        doc = fixture()
        original = deepcopy(doc)
        d = analyze(doc)
        self.assertEqual(doc, original)
        replacement = analyze(doc, proposed=[])
        self.assertEqual(d["source"]["model_sha256"], replacement["source"]["model_sha256"])
        self.assertNotEqual(d["source"]["proposed_sha256"], replacement["source"]["proposed_sha256"])
        self.assertNotIn("original", d["model"])

    def test_gateway_text_and_json_exit_codes(self):
        rc, text, err = cli("sequence")
        self.assertEqual((rc,err), (3, ""))
        for name in ("REVIEW", "誤差範圍", "相同回覆", "失效後復原", "LOST"):
            self.assertIn(name, text)
        rc, out, err = cli("sequence", "--json")
        self.assertEqual((rc,err), (3, ""))
        self.assertEqual(json.loads(out), analyze(fixture("gateway")))

    def test_both_commands_and_positive_exit(self):
        self.assertEqual(cli("check-sequence")[0], 0)
        self.assertEqual(cli("check-suite")[0], 0)
        path = discover.EXAMPLES / "dispatch-sequence.json"
        self.assertEqual(cli("sequence", path)[0], 0)
        self.assertEqual(cli("sequence", path, "--length", "4")[0], 3)
        self.assertEqual(cli("sequence", "--length", "5")[0], 2)
        self.assertEqual(cli("sequence", "--depth", "2")[0], 2)

    def test_external_suites_export_and_no_overwrite(self):
        with TemporaryDirectory(prefix="回歸 30% #") as folder:
            root = Path(folder)
            doc = fixture()
            source, old, new = (root / name for name in ("決策.json", "原案.json", "提案.json"))
            save(source, doc)
            save(old, dict(product=doc["product"], cases=[]))
            save(new, dict(product=doc["product"], cases=doc["original"]))
            before = {p:p.read_bytes() for p in root.iterdir()}
            args = ("sequence", source, "--original", old, "--proposed", new)
            self.assertEqual(cli(*args)[0], 3)
            self.assertEqual(before, {p:p.read_bytes() for p in root.iterdir()})
            html, data = root / "檢查 & 1.html", root / "結果.json"
            self.assertEqual(cli(*args, "--out", data, "--html", html)[0], 3)
            self.assertEqual(load(data)["totals"]["original"]["cases"], 0)
            self.assertEqual(html.read_text(encoding="utf-8"), render(load(data)))
            self.assertEqual(cli(*args, "--out", source)[0], 2)
            self.assertEqual(cli(*args, "--out", root/"absent.json", "--html", html)[0], 2)
            self.assertFalse((root/"absent.json").exists())
            self.assertTrue(all(p.read_bytes()==b for p,b in before.items()))

    def test_duplicate_keys_wrong_product_corruption_and_output_errors(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)/"data.json"
            for data in (b'{"format":1,"format":2}', b'\xff', b'{}', b'[]', b'{'):
                source.write_bytes(data)
                self.assertEqual(cli("sequence", source)[0], 2)
            source.write_text('{"product":"other","cases":[]}', encoding="utf-8")
            self.assertEqual(cli("sequence", "--proposed", source)[0], 2)
            self.assertEqual(cli("sequence", "--html", source)[0], 2)

    def test_html_data_is_inert_and_sources_are_traceable(self):
        doc = single()
        text = '</script><script>window.injected=true</script><img src="bad">'
        doc["scope"] = text
        doc["proposed"][0]["id"] = "__proto__"
        doc["transitions"][0]["basis"] = text
        data = analyze(doc)
        html = render(data)
        self.assertNotIn(text, html)
        self.assertNotIn("innerHTML", html)
        self.assertIn("default-src 'none'", html)
        self.assertIn(data["source"]["model_sha256"], html)
        self.assertEqual(len(html.split("<script")), 3)


if __name__ == "__main__":
    unittest.main()
