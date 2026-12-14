"""Specification-led gap analysis, positive controls and independent enumeration."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from itertools import combinations, product
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest

import discover
from calibrate import load, rate, save
from discovery.analysis import analyze
from discovery.model import Space
from discovery.report import render
from mutation.products import fee_domain, fee_table


def fixture(key="fees"):
    return load(discover.EXAMPLES / (key + ".json"))


def rule(when, **values):
    return dict(id="R", basis="reviewed", when=when, expect=values)


def case(label, inputs, **values):
    return dict(id=label, input=inputs, expect=values)


def scale(low=-10, high=8, step=2, cuts=(0,)):
    return dict(min=low, max=high, step=step, cuts=list(cuts), unit="ticks")


def model(**axes):
    return dict(format="discovery-model-v1", product="demo", scope="demo", basis="controlled",
                factors=axes or dict(x=scale()), outputs=["ok"], rules=[rule({}, ok=True)],
                original=[], proposed=[])


def number_cases(values):
    return [case(str(n), {"x": n}, ok=True) for n in values]


def command(*args, code=0):
    with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
        try:
            result = discover.main(list(map(str, args)))
        except SystemExit as exc:
            result = exc.code
    if result != code:
        raise AssertionError((result, code, err.getvalue(), out.getvalue()[:180]))
    return out.getvalue()


class BoundaryTests(unittest.TestCase):
    def test_every_legal_fee_value_matches_independent_reference(self):
        space = Space(fixture())
        self.assertEqual(space.feasible, 484)
        self.assertEqual(len(space.cells), 20)
        for x in fee_domain():
            location = tuple(a.locate(x[a.name]) for a in space.axes)
            self.assertEqual(space.cells[location]["expect"], fee_table(x))

    def test_105_and_106_same_price_different_count_for_four_contexts(self):
        d = analyze(fixture())
        points = {p["id"]: p for p in d["boundary"]}
        matched = [pair for pair in d["pairs"] if pair["masked_by"]]
        self.assertEqual(len(matched), 4)
        for pair in matched:
            self.assertEqual(pair["changed"], ["blocks"])
            self.assertEqual(pair["masked_by"], ["total"])
            a, b = (points[pair[k]] for k in ("left", "right"))
            self.assertEqual((a["value"], b["value"]), (105, 106))
            self.assertFalse(pair["proposed"]["hit"])
            self.assertEqual([fee_table(r["example"])["total"] for r in (a, b)], [25, 25])

    def test_mask_is_data_driven_and_can_remain_after_full_coverage(self):
        m = model(x=scale(0, 1, 1, [1]))
        m.update(outputs=["ok", "mode"], watch=["ok"])
        m["rules"] += [dict(rule({"x": i}, mode=i), id=str(i)) for i in (0, 1)]
        m["proposed"] = [case(str(i), {"x": i}, ok=True, mode=i) for i in (0, 1)]
        r = analyze(m)
        self.assertEqual(r["masked"], ["P0001"])
        self.assertEqual(r["status"], "COVERED")
        m["watch"] = ["mode"]
        self.assertFalse(analyze(m)["masked"])
        del m["proposed"][1]["expect"]["mode"]
        self.assertEqual(analyze(m)["status"], "REVIEW")

    def test_depth_two_and_three_profile_endpoints_and_neighbors(self):
        m = model()
        for depth, wanted in [(2, [-10, -2, 0, 8]), (3, [-10, -8, -4, -2, 0, 2, 6, 8])]:
            rows = analyze(m, depth=depth)["boundary"]
            self.assertEqual([p["value"] for p in rows], wanted)
            self.assertEqual(analyze(m, proposed=number_cases(wanted), depth=depth)["status"], "COVERED")
        self.assertEqual(analyze(m, proposed=number_cases([-10, -2, 0, 8]))["status"], "REVIEW")

    def test_singleton_and_two_point_intervals_have_no_duplicates(self):
        m = model(x=scale(1, 4, 1, [2, 4]))
        result = analyze(m)
        self.assertEqual([r["value"] for r in result["boundary"]], [1, 2, 3, 4])
        self.assertEqual(len(result["pairs"]), 2)

    def test_never_use_different_categories_for_a_pair(self):
        m = model(x=scale(0, 1, 1, [1]), role={"values": ["user", "owner"]})
        samples = [case("L", dict(x=0, role="owner"), ok=True), case("R", dict(x=1, role="user"), ok=True)]
        self.assertEqual(analyze(m, proposed=samples)["totals"]["proposed"]["pairs"]["hit"], rate(0, 2))
        samples[1]["input"]["role"] = "owner"
        self.assertEqual(analyze(m, proposed=samples)["totals"]["proposed"]["pairs"]["hit"], rate(1, 2))

    def test_other_numeric_input_must_match_exactly_even_in_same_partition(self):
        m = model(x=scale(), y=scale(1, 5, 1, []))
        rows = [case("a", dict(x=-2, y=1), ok=True), case("b", dict(x=0, y=2), ok=True)]
        pair = analyze(m, proposed=rows)["pairs"][0]["proposed"]
        self.assertTrue(pair["split"])
        self.assertFalse(pair["hit"])
        rows.append(case("c", dict(x=0, y=1)))
        pair = analyze(m, proposed=rows)["pairs"][0]["proposed"]
        self.assertTrue(pair["hit"])
        self.assertFalse(pair["complete"])
        rows[-1]["expect"]["ok"] = True
        self.assertTrue(analyze(m, proposed=rows)["pairs"][0]["proposed"]["complete"])

    def test_point_loss_despite_same_partition(self):
        r = analyze(model(), original=number_cases([-2]), proposed=number_cases([-6]))
        self.assertFalse(r["lost"]["matrix"]["input_change"])
        self.assertEqual(len(r["lost"]["boundary"]["input_change"]), 1)

    def test_excluded_intermediate_partition_never_bridged(self):
        m = model(x=scale(0, 8, 1, [2, 6]))
        m["exclude"] = [dict(id="X", basis="not deployed", when=dict(x=2))]
        r = analyze(m)
        self.assertEqual(r["feasible_size"], 5)
        self.assertFalse(r["pairs"])
        self.assertEqual(r["excluded"][0]["size"], 4)

    def test_reject_undeclared_step_misaligned_cuts_and_floating_grids(self):
        for bad in [dict(step=None), dict(step=0), dict(step=2.0), dict(max=9), dict(min=9),
                    dict(cuts=[-2, -4]), dict(cuts=[-10]), dict(cuts=[1]), dict(cuts=[0, 0])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(model(x=dict(scale(), **bad)))

    def test_grid_extremes_and_bool_are_validated(self):
        for n in [-12, -3, 10, True, 0.0]:
            with self.subTest(n=n), self.assertRaises(ValueError):
                analyze(model(), proposed=number_cases([n]))
        self.assertEqual(analyze(model(), proposed=number_cases([-10, 8]))["totals"]["proposed"]["matrix"]["hit"],
                         rate(2, 2))

    def test_large_span_does_not_expand_raw_domain(self):
        m = model(x=scale(0, 10**12, 1, [100]))
        result = analyze(m)
        self.assertEqual(result["raw_size"], 10**12 + 1)
        self.assertEqual(len(result["boundary"]), 8)


class CombinationTests(unittest.TestCase):
    def test_empty_cases_do_not_shrink_denominator(self):
        r = analyze(fixture(), original=[], proposed=[])
        self.assertEqual(r["totals"]["proposed"]["matrix"]["hit"], rate(0, 20))
        self.assertEqual(r["totals"]["proposed"]["assertions"], rate(0, 0))
        self.assertEqual(r["status"], "REVIEW")

    def test_projection_is_not_full_coverage(self):
        m = model(**{k: {"values": [0, 1]} for k in "abc"})
        m["proposed"] = [case(str(i), dict(zip("abc", x)), ok=True)
                         for i, x in enumerate(product((0, 1), repeat=3)) if sum(x) % 2 == 0]
        d = analyze(m)
        self.assertEqual(d["totals"]["proposed"]["combinations"]["complete"], rate(12, 12))
        self.assertEqual(d["totals"]["proposed"]["matrix"]["complete"], rate(4, 8))
        self.assertEqual(d["status"], "REVIEW")
        self.assertEqual(len(analyze(m, strength=1)["combinations"]), 6)
        self.assertEqual(len(analyze(m, strength=3)["combinations"]), 8)

    def test_single_axis_types_never_collapse_or_coerce(self):
        m = model(i={"values": [True, 1, "1", False, 0]})
        result = analyze(m, proposed=[case("t", dict(i=True), ok=True)])
        self.assertEqual(result["totals"]["proposed"]["matrix"]["complete"], rate(1, 5))
        self.assertEqual(result["totals"]["proposed"]["boundary"]["hit"], rate(0, 0))
        with self.assertRaises(ValueError):
            analyze(m, proposed=[case("t", dict(i=1.0), ok=True)])

    def test_duplicate_and_shared_witnesses_count_once_per_tuple(self):
        d = fixture()
        extra = dict(d["proposed"][0], id="extra")
        a, b = analyze(d), analyze(d, proposed=d["proposed"]+[extra])
        for field in ("matrix", "combinations", "boundary", "pairs"):
            self.assertEqual(a["totals"]["proposed"][field], b["totals"]["proposed"][field])
        self.assertEqual(b["totals"]["proposed"]["cases"], 5)

    def test_exclusion_requires_full_feasible_extension(self):
        r = analyze(fixture("network"))
        self.assertEqual((r["raw_size"], r["feasible_size"]), (404, 303))
        self.assertEqual(len(r["excluded"]), 2)
        self.assertEqual(len(r["combinations"]), 11)
        self.assertNotIn({"mode": "Bridge", "network": "IPv6"}, [row["levels"] for row in r["combinations"]])
        with self.assertRaisesRegex(ValueError, "excluded"):
            analyze(fixture("network"), proposed=[case("X", dict(mode="Bridge", network="IPv6", entry=1))])

    def test_all_excluded_is_unknown_not_success(self):
        m = model()
        m["exclude"] = [dict(id="D", basis="deferred", when=dict(x=[-10, 0]))]
        result = analyze(m)
        self.assertEqual(result["status"], "NO_SCOPE")
        self.assertEqual(result["totals"]["proposed"]["matrix"]["hit"], rate(0, 0))
        self.assertEqual(len(result["excluded"]), 2)

    def test_gains_and_losses_remain_visible_at_same_total(self):
        d = analyze(fixture())
        self.assertEqual(d["totals"]["original"]["matrix"], d["totals"]["proposed"]["matrix"])
        self.assertEqual([(r["levels"]["minutes"], r["input_change"]) for r in d["matrix"]
                          if r["input_change"] in ("LOST", "GAINED")], [(16, "LOST"), (46, "GAINED")])

    def test_limits_prevent_partial_reports(self):
        with self.assertRaisesRegex(ValueError, "4096"):
            analyze(model(x={"values": list(range(100))}, y={"values": list(range(100))}))
        with self.assertRaisesRegex(ValueError, "Projection"):
            analyze(model(**{str(i): {"values": [0, 1]} for i in range(10)}), strength=5)
        for k in [0, 2, True]:
            with self.assertRaises(ValueError):
                analyze(model(), strength=k)

    def test_independent_constrained_enumeration(self):
        rng = random.Random(2513)
        domain = list(product(range(3), repeat=3))
        for _ in range(100):
            excluded = set(rng.sample(domain, rng.randrange(27)))
            picked = set(rng.sample([v for v in domain if v not in excluded], rng.randrange(28-len(excluded))))
            m = model(**{k: {"values": [0, 1, 2]} for k in "abc"})
            m["exclude"] = [dict(id=str(i), basis="D", when=dict(zip("abc", x)))
                            for i, x in enumerate(sorted(excluded))]
            m["proposed"] = [case(str(i), dict(zip("abc", x)), ok=True) for i, x in enumerate(sorted(picked))]
            t = rng.choice([1, 2, 3])
            r = analyze(m, strength=t)
            def project(xs):
                return {tuple((k, x["abc".index(k)]) for k in dims) for dims in combinations("abc", t) for x in xs}
            self.assertEqual(r["totals"]["proposed"]["combinations"]["complete"],
                             rate(len(project(picked)), len(project(set(domain)-excluded))))


class AssertionTests(unittest.TestCase):
    def test_missing_wrong_and_unknown_are_separate(self):
        d = analyze(fixture("network"))
        a = d["cases"]["proposed"]
        self.assertEqual(a["LAN-100"]["missing"], ["internet_blocked"])
        self.assertEqual(a["V6-101"]["mismatch"], ["internet_blocked"])
        self.assertEqual(a["BR-100"]["unresolved"], ["internet_blocked"])
        self.assertEqual(d["totals"]["proposed"]["assertions"], rate(5, 8))
        self.assertEqual(d["totals"]["proposed"]["matrix"]["complete"], rate(1, 6))
        self.assertEqual(d["lost"]["matrix"]["check_change"], ["C0001"])
        self.assertFalse(d["lost"]["matrix"]["input_change"])

    def test_cannot_splice_assertions_across_cases(self):
        m = model(x={"values": [0]})
        m["outputs"].append("count")
        m["rules"][0]["expect"]["count"] = 2
        rows = [case("A", {"x": 0}, ok=True), case("B", {"x": 0}, count=2)]
        r = analyze(m, proposed=rows)
        self.assertFalse(r["matrix"][0]["proposed"]["complete"])
        rows[0]["expect"]["count"] = 2
        r = analyze(m, proposed=rows)
        self.assertTrue(r["matrix"][0]["proposed"]["complete"])
        self.assertEqual(r["totals"]["proposed"]["weak"], ["B"])
        self.assertEqual(r["status"], "REVIEW")
        self.assertEqual(analyze(m, proposed=rows[:1])["status"], "COVERED")

    def test_http_only_and_absent_expect(self):
        m = fixture()
        m["proposed"][0]["expect"] = {"status": 200}
        del m["proposed"][1]["expect"]
        d = analyze(m)
        self.assertEqual(d["cases"]["proposed"]["MIN"]["checked"], ["status"])
        self.assertEqual(len(d["cases"]["proposed"]["FREE"]["missing"]), 4)
        self.assertEqual(d["totals"]["proposed"]["matrix"]["complete"], rate(2, 20))

    def test_conflict_cannot_be_resolved_by_a_case_or_last_rule(self):
        m = model(x={"values": [0]})
        m["rules"].append(dict(rule(dict(x=0), ok=False), id="S"))
        for _ in range(2):
            r = analyze(m, proposed=number_cases([0]))
            self.assertEqual(r["matrix"][0]["conflicts"], ["ok"])
            self.assertFalse(r["matrix"][0]["expect"])
            self.assertEqual(set(r["matrix"][0]["sources"]["ok"]), {"R", "S"})
            self.assertEqual(r["status"], "REVIEW")
            m["rules"].reverse()
        m["rules"][-1]["expect"]["ok"] = True
        self.assertEqual(analyze(m, proposed=number_cases([0]))["status"], "COVERED")

    def test_missing_oracle_cannot_come_from_proposal(self):
        m = dict(model(), rules=[])
        r = analyze(m, proposed=number_cases([-10, -2, 0, 8]), depth=2)
        self.assertEqual(len(r["spec_gaps"]), 2)
        self.assertEqual(r["totals"]["proposed"]["assertions"], rate(0, 4))
        self.assertFalse(r["pairs"][0]["changed"])
        self.assertEqual(r["pairs"][0]["unknown"], ["ok"])

    def test_typed_nested_mismatch(self):
        m = model(x={"values": [0]})
        m["rules"][0]["expect"]["ok"] = {"levels": [True, 0]}
        for v in ([1, 0], [True, 0.0], [0, True], [True]):
            r = analyze(m, proposed=[case("a", dict(x=0), ok={"levels": v})])
            self.assertEqual(r["cases"]["proposed"]["a"]["mismatch"], ["ok"])
        self.assertEqual(analyze(m, proposed=[case("a", dict(x=0), ok={"levels": [True, 0]})])["status"], "COVERED")

    def test_masks_require_comparable_confirmed_outputs(self):
        m = fixture()
        m["rules"] = [r for r in m["rules"] if r["id"] != "R5"]
        r = analyze(m)
        self.assertFalse(r["masked"])
        self.assertEqual(len(r["spec_gaps"]), 4)

    def test_unsafe_or_undeclared_credit_is_rejected(self):
        m = model()
        for row in [dict(id="a", input=dict(x=0), covers=["R"]), case("bad", {"x": 0}, other=True),
                    case("?", {"x": 0}), case("a", {}), case("b", {"x": 0, "y": 1}),
                    case("a", {"x": 0}, ok=float("nan")), case("a", {"x": 0}, ok="TBD")]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                analyze(m, proposed=[row])
        with self.assertRaises(ValueError):
            analyze(m, proposed=number_cases([0, 0]))

    def test_malformed_or_overlapping_definitions(self):
        for bad in [dict(factors={}), dict(extra=True), dict(factors={"x": {"values": [1, 1]}}),
                    dict(outputs=[]), dict(outputs=["a", "a"]), dict(scope="UNKNOWN"), dict(watch=["absent"]),
                    dict(rules=[rule({"x": -1}, ok=True)]), dict(rules=[rule({"x": []}, ok=True)]),
                    dict(exclude=[dict(id="D", when={"x": 0}, basis="")]),
                    dict(exclude=[dict(id="R", when={"x": 0}, basis="redundant")])]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(dict(model(), **bad))

    def test_analysis_is_repeatable_and_read_only(self):
        m = fixture()
        original = deepcopy(m)
        a = analyze(m)
        b = analyze(m)
        self.assertEqual(m, original)
        self.assertEqual(a, b)
        c = analyze(m, proposed=[])
        self.assertEqual(c["source"]["model_sha256"], a["source"]["model_sha256"])
        self.assertNotEqual(c["source"]["proposed_sha256"], a["source"]["proposed_sha256"])


class CommandTests(unittest.TestCase):
    def test_smoke_controls_and_text(self):
        self.assertTrue(json.loads(command("check-suite"))["valid"])
        text = command("analyze", code=3)
        for word in ("REVIEW", "4/20", "105", "106", "blocks", "minutes=45", "16/16"):
            self.assertIn(word, text)

    def test_json_and_both_success_and_review(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"規格 #1 %.json"
            m = model()
            m["proposed"] = number_cases([-10, -2, 0, 8])
            save(p, m)
            before = p.read_bytes()
            d = json.loads(command("analyze", p, "--depth", 2, "--json"))
            self.assertEqual(d["status"], "COVERED")
            self.assertEqual(json.loads(command("analyze", p, "--json", code=3))["status"], "REVIEW")
            self.assertEqual(p.read_bytes(), before)

    def test_separate_first_attempt_and_proposal_cannot_change_policy(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"cases.json"
            m = fixture()
            save(p, dict(product="fees", cases=m["original"]))
            raw = p.read_bytes()
            result = json.loads(command("analyze", "--original", p, "--proposed", p, "--strength", 3, "--json", code=3))
            self.assertEqual(result["matrix"], result["combinations"])
            self.assertFalse(result["lost"]["matrix"]["input_change"])
            self.assertEqual(p.read_bytes(), raw)
            for bad in [dict(product="other", cases=[]), dict(product="fees", cases=None),
                        dict(product="fees", cases=[], rules=[])]:
                p.write_text(json.dumps(bad), encoding="utf-8")
                command("analyze", "--proposed", p, code=2)

    def test_reject_corrupt_duplicate_and_bad_argument(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"model.json"
            for data in [b'{', b'{"factors":1,"factors":2}', b'[]', b'{}', b'\xff']:
                p.write_bytes(data)
                command("analyze", p, code=2)
            command("analyze", "--depth", 4, code=2)
            command("analyze", "--strength", 9, code=2)

    def test_only_requested_outputs_created_and_never_overwrite(self):
        with TemporaryDirectory() as tmp:
            html, out = Path(tmp)/"報告 #.html", Path(tmp)/"表格 %.json"
            command("analyze", "--html", html, "--out", out, "--json", code=3)
            self.assertEqual({html, out}, set(Path(tmp).iterdir()))
            before = html.read_bytes()
            self.assertEqual(load(out), analyze(fixture()))
            other = Path(tmp)/"new.json"
            command("analyze", "--html", html, "--out", other, code=2)
            self.assertFalse(other.exists())
            command("analyze", "--out", out, code=2)
            command("analyze", "--out", html, code=2)
            self.assertEqual(html.read_bytes(), before)

    def test_page_contains_literal_json_and_no_injected_markup(self):
        m = fixture()
        m["scope"] = '</script><img src=x><script>window.bad=true</script>'
        d = analyze(m)
        page = render(d)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        data = json.loads(page.split('id="data">')[1].split("</script>")[0])
        self.assertEqual(data, d)


if __name__ == "__main__":
    unittest.main()
