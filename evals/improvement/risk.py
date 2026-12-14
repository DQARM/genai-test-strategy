"""Assess a proposed rewrite against an independently specified protection policy."""
from collections import Counter
import math
from .planning import eligible, minimum_plans, s
from .trial import m

FORMAT = "risk-review-v1"
RESULT = "risk-comparison-v1"
KINDS = ("requirement", "acceptance", "risk", "boundary", "condition", "device", "defect")
FIELDS = {"id", "input", "expect", "device", "minutes", "required", "requires", "available", "note"}


def meaningful(value):
    return m.nonempty(value) and value.strip() == value and value.upper() not in {
        "UNKNOWN", "TBD", "N/A", "?", "待確認", "未知"}


def concrete(value, allow_unknown=False):
    if isinstance(value, dict):
        return bool(value) and all(meaningful(k) and concrete(v, allow_unknown) for k, v in value.items())
    if isinstance(value, list):
        return bool(value) and all(concrete(v, allow_unknown) for v in value)
    if isinstance(value, str):
        return meaningful(value) or (allow_unknown and value == "UNKNOWN")
    return type(value) in (int, bool) or (type(value) is float and math.isfinite(value))


def validate_fact(row, rule=False, sorter=False):
    for field in ("input", "expect"):
        m.require(isinstance(row[field], dict) and concrete(row[field], sorter and field == "input"),
                  "Need concrete " + field)
    if "device" in row:
        d = row["device"]
        m.require(isinstance(d, dict) and set(d) == {"mode", "model", "firmware", "peer"}
                  and d["mode"] in ("real", "simulated", "mock", "stub")
                  and all(meaningful(v) for v in d.values()), "Incomplete device identity")
    if rule:
        m.require(row.keys() <= {"input", "expect", "device", "failure"}, "Unknown condition field")


def policy(rows, *, sorter=False):
    targets = s.index(rows, {"id", "kind", "minimum", "basis", "rules"}, "protection targets")
    m.require(targets, "No protection policy")
    for target in targets.values():
        kind = target["kind"]
        minimum = target.get("minimum", 1)
        m.require(kind in KINDS and meaningful(target["id"]) and meaningful(target["basis"])
                  and type(minimum) is int and minimum >= 1, "Invalid protected target or missing basis")
        rules = target["rules"]
        m.require(isinstance(rules, list) and rules, "Missing coverage rules")
        for rule in rules:
            validate_fact(rule, True, sorter)
            m.require(kind != "device" or "device" in rule, "Device policy requires identity")
            if kind == "defect":
                bad = rule.get("failure")
                m.require(isinstance(bad, dict) and concrete(bad) and bad.keys() <= rule["expect"].keys()
                          and any(m.digest(v) != m.digest(rule["expect"][k]) for k, v in bad.items()),
                          "A defect needs an observable failing value")
            else:
                m.require("failure" not in rule, "Only a recorded defect has a failing observation")
    return targets


def matches(expected, actual):
    # Typed, exact JSON values. False, 0, [0] and "0" are distinct.
    return all(k in actual and m.digest(v) == m.digest(actual[k]) for k, v in expected.items())


def classify(row, targets):
    hits, conflicts = [], []
    for key, target in targets.items():
        credited = False
        for rule in target["rules"]:
            if not matches(rule["input"], row["input"]):
                continue
            if "device" in rule and rule["device"] != row.get("device"):
                continue
            if target["kind"] == "defect" and (rule["input"].keys() != row["input"].keys()
                                              or rule.get("device") != row.get("device")):
                continue
            expect = rule["expect"]
            wrong = [k for k in expect if k in row["expect"] and not matches({k: expect[k]}, row["expect"])]
            if wrong:
                conflicts.append(dict(target=key, fields=sorted(wrong)))
            if matches(expect, row["expect"]):
                credited = True
        if credited:
            hits.append(key)
    return hits, conflicts


def limits(data, cap, minutes):
    count = data.get("max_cases")
    for bound in (count, cap):
        m.require(bound is None or (type(bound) is int and bound >= 0), "Case budget must be nonnegative")
    s.duration(data.get("minutes"))
    s.duration(minutes)
    return (count if cap is None else cap, data.get("minutes") if minutes is None else minutes)


def evaluate(data, cap=None, minutes=None):
    """Evaluate a reviewed, data-only pool. A draft cannot supply its own coverage flags."""
    m.require(data.get("format") == FORMAT and data.keys() <= {
        "format", "scope", "targets", "cases", "original", "proposed", "max_cases", "minutes"
    } and meaningful(data["scope"]), "Expected a scoped " + FORMAT)
    targets = policy(data["targets"])
    cases = s.index(data["cases"], FIELDS, "cases")
    cap, minutes = limits(data, cap, minutes)
    seen, coverage, conflicts = set(), {}, {}
    for cid, c in cases.items():
        validate_fact(c)
        identity = m.digest([c["input"], c.get("device"), c["expect"]])
        m.require(meaningful(cid) and identity not in seen, "Duplicate test or unknown ID")
        seen.add(identity)
        coverage[cid], bad = classify(c, targets)
        if bad:
            conflicts[cid] = bad
    origin = dict(mode="DECLARED", source_sha256=m.digest(data),
                  policy_sha256=m.digest(data["targets"]), scope=data["scope"])
    return compare(cases, targets, coverage, conflicts, data["original"], data["proposed"], cap, minutes, origin)


def snapshot(ids, cases, order, deps, costs, usable, needs, cap, minutes):
    selected = s.identifiers(ids, "suite IDs")
    m.require(selected <= cases.keys(), "Unknown suite member")
    m.require(len({cases[i]["scenario"] for i in selected}) == len(selected),
              "Do not combine revisions of the same input and device in one suite")
    present = set()
    for cid in order:
        if cid in selected and cid in usable and deps[cid] <= present:
            present.add(cid)
    held = {t: [] for t in needs}
    for cid in sorted(present):
        for t in cases[cid]["covers"]:
            held[t].append(cid)
    missing = {t: needs[t] - len(v) for t, v in held.items() if len(v) < needs[t]}
    absent = sorted(i for i, row in cases.items() if row.get("required") and i not in selected)
    total = None if any(costs[i] is None for i in selected) else sum(costs[i] for i in selected)
    flags = []
    if missing:
        flags.append("MISSING_TARGET")
    if absent:
        flags.append("MISSING_CASE")
    if selected - present:
        flags.append("UNAVAILABLE_OR_PREREQUISITE")
    if cap is not None and len(selected) > cap:
        flags.append("CASE_CAP")
    if minutes is not None:
        if total is None:
            flags.append("UNKNOWN_DURATION")
        elif total > s.duration(minutes):
            flags.append("TIME_CAP")
    return dict(ids=[i for i in order if i in selected], count=len(selected),
                minutes=total / 1000 if total is not None else None, flags=flags,
                missing_required=absent, blocked=sorted(selected - present), witnesses=held,
                missing=missing, coverage=m.rate(len(needs) - len(missing), len(needs)))


def compare(cases, targets, coverage, conflicts, before, after, cap, minutes, source):
    # Reuse the suite optimizer's validation, prerequisite order and exact minute units.
    needs = {key: targets[key].get("minimum", 1) for key in sorted(targets)}
    pool = dict(format=s.FORMAT, targets=[dict(id=k, kind="condition", minimum=v) for k, v in needs.items()],
                cases=[dict(id=i, covers=coverage[i], minutes=c.get("minutes"),
                            available=c.get("available", True), required=c.get("required", False),
                            requires=c.get("requires", []), note=c.get("note", "")) for i, c in cases.items()])
    _, entries, deps, order, costs = s.validate(pool)
    for cid, row in cases.items():
        entries[cid]["scenario"] = m.digest([row["input"], row.get("device")])
    for cid in conflicts:
        entries[cid]["available"] = False
    usable = eligible(order, entries, deps)

    def measure(ids):
        return snapshot(ids, entries, order, deps, costs, usable, needs, cap, minutes)

    previous, proposed = measure(before), measure(after)
    plan = minimum_plans(order, entries, deps, costs, needs, set(after), cap, minutes)
    # A valid proposal stays intact. A minimum-size witness never implies permission to trim.
    if not proposed["flags"]:
        status, selected = "PROTECTED", proposed["ids"]
    elif plan["status"] == "FEASIBLE":
        status, selected = "REPAIR_AVAILABLE", plan["selected"]
    else:
        status, selected = plan["status"], None
    recommendation = measure(selected) if selected is not None else None
    m.require(not recommendation or not recommendation["flags"], "Solver produced an unsafe plan")
    details = []
    for key, required in needs.items():
        old, new = previous["witnesses"][key], proposed["witnesses"][key]
        state = ("REGRESSION" if len(new) < required <= len(old) else
                 "EXISTING_GAP" if len(new) < required else
                 "RECOVERED" if len(old) < required else "RETAINED")
        details.append(dict(**targets[key], threshold=required, original=old, proposed=new, state=state,
                            remaining=None if recommendation is None else recommendation["witnesses"][key],
                            lost_support=sorted(set(old) - set(new)), sole_original=old[0] if len(old) == 1 else None,
                            candidates=sorted(i for i in usable if key in coverage[i])))
    rows = [dict(cases[cid], covers=sorted(coverage[cid]), eligible=cid in usable,
                 conflicts=conflicts.get(cid, [])) for cid in order]
    return dict(format=RESULT, status=status, source=source, max_cases=cap, minutes=minutes,
                original=previous, proposed=proposed, recommendation=recommendation, budget=plan,
                removed_original=sorted(set(before) - set(after)),
                targets=details, cases=rows, transitions=dict(Counter(r["state"] for r in details)),
                add=sorted(set(selected) - set(after)) if selected is not None else None,
                omit=sorted(set(after) - set(selected)) if selected is not None else None)
