"""Replay test designs on the specification graph, never on a product."""
from collections import defaultdict

from .analysis import STAGES, compare, rate
from .machine import GROUPS, Machine, fields, number, planned
from .model import MAX_CASES, digest, index, meaningful, require

MAX_STEPS = 10000
MAX_CHECKS = 50000


def timing(limit, plan):
    at, margin = plan.get("at_ms"), plan.get("uncertainty_ms")
    if at is None or margin is None:
        return ["NO_TIMING"]
    if at - margin > limit:
        return ["LATE"]
    if at - margin < 0 or at + margin > limit:
        return ["UNCERTAIN_TIME"]
    return []


def problems(machine, rule, check):
    out = []
    if "value" not in rule:
        out.append("NO_ORACLE")
    if machine.dependent(rule):
        out.append("SHARED_SOURCE")
    if check is None:
        return out + ["MISSING"]
    if rule["source"] != check["source"]:
        out.append("WRONG_SOURCE")
    if "value" in rule and digest(check["value"]) != digest(rule["value"]):
        out.append("MISMATCH")
    if "by_ms" in rule:
        out.extend(timing(rule["by_ms"], check))
    return out


def inspect(machine, probe, checks):
    errors = {}
    for name, rule in probe.items():
        why = problems(machine, rule, checks.get(name))
        if why:
            errors[name] = why
    for name in checks.keys() - probe.keys():
        errors[name] = ["UNSPECIFIED_CHECK"]
    return dict(sorted(errors.items()))


class Replay:
    """Retain a case and step index for every hit, even if another case covers its gap."""

    def __init__(self, machine, rows):
        self.machine = machine
        self.seen = defaultdict(list)
        self.cases = {}
        require(isinstance(rows, list) and len(rows) <= MAX_CASES, "Too many cases")
        pool = index(rows, {"id", "context", "setup", "steps"}, "sequence cases")
        steps = checks = 0
        for cid, case in pool.items():
            ctx, path = case["context"], case["steps"]
            require(meaningful(cid) and ctx in machine.contexts and isinstance(path, list)
                    and 1 <= len(path) <= 256, "Invalid context or step count in " + cid)
            steps += len(path)
            require(steps <= MAX_STEPS, "Too many steps")
            if "setup" in case:
                planned(case["setup"], machine.sources, rule=False)
            # Validate the suffix even when we cannot infer a state after an undefined event.
            for step in path:
                fields(step, ["event"], ["checks", "recovery_time"])
                if "recovery_time" in step:
                    plan = step["recovery_time"]
                    fields(plan, ["clock"], ["at_ms", "uncertainty_ms"])
                    require(meaningful(plan["clock"]) and plan["clock"] in machine.sources
                            and all(number(v) for k, v in plan.items() if k != "clock"), "Invalid recovery timing")
                slots = step.get("checks", {})
                require(step["event"] in machine.events and isinstance(slots, dict)
                        and len(slots) <= 33, "Invalid event or checks in " + cid)
                checks += len(slots)
                require(checks <= MAX_CHECKS, "Too many observation checks")
                for name, slot in slots.items():
                    require(meaningful(name), "Invalid observation in " + cid)
                    planned(slot, machine.sources, rule=False)
            self.cases[cid] = self.walk(cid, ctx, case)

    def walk(self, cid, ctx, case):
        graph = self.machine
        initial = problems(graph, graph.reset, case.get("setup"))
        trusted = not initial
        state = graph.initial
        chain, trace, recoveries = [], [], []
        pending = None

        def hit(group, keys, start, end, ok):
            self.seen[group, (ctx, *keys)].append(dict(case=cid, start=start, end=end, complete=ok))

        hit("states", [state], 0, 0, trusted)
        for pos, step in enumerate(case["steps"], 1):
            event = step["event"]
            loc = (ctx, state, event)
            edge = graph.edges.get(loc)
            if not edge:
                reason = "EXCLUDED" if loc in graph.omit else "NO_RULE" if state is not None else "UNRESOLVED"
                trace.append(dict(step=pos, event=event, state=state, reason=reason, rule=graph.omit.get(loc),
                                  complete=False, checks=step.get("checks", {})))
                if pending:
                    pending["status"] = "UNRESOLVED"
                    pending = None
                trusted, state = False, None
                continue

            key = edge["id"]
            chain.append(key)
            checks = step.get("checks", {})
            required = graph.probes[key]
            issues = inspect(graph, required, checks)
            for name in required:
                if name in checks:
                    hit("observations", [key, name], pos, pos, trusted and name not in issues)
            if edge["kind"] == "failure" and not any(
                    graph.sources[item["source"]]["kind"] == "fault" for item in required.values()):
                issues.setdefault("state", []).append("NO_FAULT_PROBE")
            # Recovery timing is measured from the fault, separate from per-signal event windows.
            interval = step.get("recovery_time")
            goal = pending["restore"] if pending and key == pending["restore"]["via"] else {}
            deadline = []
            if "by_ms" in goal:
                deadline = timing(goal["by_ms"], interval or {})
                if interval and interval["clock"] != goal["clock"]:
                    deadline.append("WRONG_CLOCK")
            elif interval:
                deadline.append("UNSPECIFIED_CHECK")
            local = not issues
            entry = trusted
            trusted = trusted and local
            trace.append(dict(step=pos, event=event, state=state, to=edge["to"], rule=key, kind=edge["kind"],
                              entry=entry, local=local, complete=trusted, checks=checks, issues=issues,
                              recovery_time=interval, time_issues=deadline))
            state = edge["to"]
            hit("transitions", [key], pos, pos, trusted)
            hit("states", [state], pos, pos, trusted)
            for length in range(2, min(graph.depth, len(chain)) + 1):
                hit("sequences", chain[-length:], pos-length+1, pos, trusted)

            if pending:
                goal = pending["restore"]
                if key == goal["via"]:
                    ok = trusted and not deadline
                    hit("recoveries", [pending["rule"]], pending["start"], pos, ok)
                    pending.update(end=pos, status="CHECKED" if ok else "WEAK")
                elif edge["kind"] in ("failure", "recovery"):
                    pending.update(end=pos, status="INTERRUPTED")
                elif pos - pending["start"] >= goal["within"]:
                    pending.update(end=pos, status="STEP_LIMIT")
                if pending["status"] != "INCOMPLETE":
                    pending = None
            if edge["kind"] == "failure":
                hit("failures", [key], pos, pos, trusted)
                pending = dict(rule=key, start=pos, restore=edge.get("restore"), status="INCOMPLETE")
                recoveries.append(pending)
                if "restore" not in edge:
                    pending["status"] = "NO_RESTORE"
                    pending = None
        return dict(context=ctx, setup=case.get("setup"), initial_issues=initial, steps=trace,
                    recoveries=recoveries, complete=trusted and not any(s.get("time_issues") for s in trace)
                    and all(r["status"] == "CHECKED" for r in recoveries))

    def coverage(self, group, loc):
        refs = self.seen.get((group, loc), [])
        return dict(hit=bool(refs), complete=any(r["complete"] for r in refs), refs=refs)


def analyze(doc, *, depth=2, original=None, proposed=None):
    graph = Machine(doc, depth)
    raw = dict(original=doc["original"] if original is None else original,
               proposed=doc["proposed"] if proposed is None else proposed)
    trials = {stage: Replay(graph, suite) for stage, suite in raw.items()}
    groups = {group: [compare(row, [trial.coverage(group, loc) for trial in trials.values()])
                      for loc, row in graph.targets[group].items()] for group in GROUPS}
    totals = {}
    for stage, trial in trials.items():
        metrics = {g: {key: rate(sum(r[stage][key] for r in rows), len(rows))
                       for key in ("hit", "complete")} for g, rows in groups.items()}
        weak = [cid for cid, case in trial.cases.items() if not case["complete"]]
        totals[stage] = dict(metrics, weak=weak, cases=len(trial.cases))
    missing = any(not row["proposed"]["complete"] for rows in groups.values() for row in rows)
    review = graph.gaps or missing or totals["proposed"]["weak"]
    status = "NO_SCOPE" if not groups["transitions"] else "REVIEW" if review else "COVERED"
    model = {k: v for k, v in doc.items() if k not in STAGES}
    source = dict(model_sha256=digest(model), original_sha256=digest(raw["original"]),
                  proposed_sha256=digest(raw["proposed"]))
    return dict(format="sequence-result-v1", model=model, source=source, depth=depth, status=status,
                totals=totals, cases={s: t.cases for s, t in trials.items()}, groups=groups,
                spec_gaps=graph.gaps, excluded=graph.excluded, aliases=graph.aliases)
