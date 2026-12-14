"""Bounded exact set multicover with independent components and a joint budget."""
from collections import Counter, defaultdict
from decimal import Decimal
from graphlib import TopologicalSorter, CycleError
from itertools import combinations
from math import comb

if "." in __package__:
    from ..calibrate import digest, nonempty, rate, require
else:
    from calibrate import digest, nonempty, rate, require

FORMAT = "suite-pool-v1"
KINDS = ("mutation", "risk", "requirement", "acceptance", "condition")
MAX_WORK = 300_000


def duration(value):
    """Exact thousandths of an estimated minute. Do not round a case into budget."""
    if value is None:
        return None
    require(type(value) in (int, float), "Expected numeric minutes")
    n = Decimal(str(value))
    require(n.is_finite() and 0 < n <= 10**9 and n * 1000 == int(n * 1000),
            "Minutes must be positive, finite, at most 1e9 and have at most 3 decimals")
    return int(n * 1000)


def identifiers(values, label):
    require(isinstance(values, list) and all(nonempty(i) and i == i.strip() for i in values)
            and len(values) == len(set(values)), "Invalid or duplicate " + label)
    return set(values)


def index(rows, keys, label):
    require(isinstance(rows, list) and all(isinstance(row, dict) and row.keys() <= keys for row in rows),
            "Unknown field or invalid " + label)
    identifiers([r["id"] for r in rows], label)
    return {r["id"]: r for r in rows}


def validate(pool):
    require(set(pool) == {"format", "targets", "cases"} and pool["format"] == FORMAT, "Expected " + FORMAT)
    targets = index(pool["targets"], {"id", "kind", "minimum", "priority"}, "targets")
    cases = index(pool["cases"], {"id", "covers", "minutes", "required", "requires", "available", "note"}, "cases")
    ranked = any("priority" in t for t in targets.values())
    for t in targets.values():
        require(t["kind"] in KINDS and type(t.get("minimum", 0)) is int and t.get("minimum", 0) >= 0,
                "Invalid kind or minimum")
        if ranked:
            require(type(t.get("priority")) is int and t["priority"] > 0, "Rank every target or none")
    deps, costs = {}, {}
    for cid, row in cases.items():
        require(identifiers(row["covers"], "coverage") <= targets.keys(), cid + " unknown target")
        deps[cid] = identifiers(row.get("requires", []), "prerequisites")
        require(deps[cid] <= cases.keys(), cid + " unknown prerequisite")
        require(type(row.get("required", False)) is bool and type(row.get("available", True)) is bool
                and isinstance(row.get("note", ""), str), cid + " invalid metadata")
        costs[cid] = duration(row.get("minutes"))
    try:
        order = tuple(TopologicalSorter({i: sorted(deps[i]) for i in sorted(deps)}).static_order())
    except CycleError as exc:
        raise ValueError("Cyclic case prerequisites") from exc
    return targets, cases, deps, order, costs


def groups(cases, available, deps):
    """Cases sharing a target or prerequisite must stay in one subproblem."""
    edges = defaultdict(set)
    first = {}
    for cid in sorted(available):
        near = set(deps[cid])
        for key in cases[cid]["covers"]:
            near.add(first.setdefault(key, cid))
        edges[cid].update(near)
        for other in near:
            edges[other].add(cid)
    seen = set()
    for root in sorted(available):
        if root in seen:
            continue
        block, pending = set(), [root]
        while pending:
            cid = pending.pop()
            if cid not in block:
                block.add(cid)
                pending.extend(edges[cid] - block)
        seen.update(block)
        yield block


def analyze(cases, targets, selected):
    """Analyze joint losses against the original pool, including unavailable cases."""
    owners = defaultdict(set)
    for i, row in cases.items():
        for key in row["covers"]:
            owners[key].add(i)
    details = []
    for t in sorted(targets):
        kept = owners[t] & selected
        state = ("UNMAPPED" if not owners[t] else "LOST" if not kept
                 else "SINGLE" if len(kept) == 1 else "MULTIPLE")
        details.append({**targets[t], "original": sorted(owners[t]), "retained": sorted(kept), "state": state})
    counts = Counter(row["state"] for row in details)
    covered = counts["SINGLE"] + counts["MULTIPLE"]
    overall = rate(covered, len(details))
    by_kind = {}
    for kind in KINDS:
        subset = [r for r in details if r["kind"] == kind]
        if subset:
            by_kind[kind] = rate(sum(bool(r["retained"]) for r in subset), len(subset))
    return {"targets": details, "coverage": overall, "by_kind": by_kind,
            "retention": rate(covered, len(details) - counts["UNMAPPED"]),
            "singletons": counts["SINGLE"], "lost": [t["id"] for t in details if t["state"] == "LOST"],
            "unmapped": [t["id"] for t in details if t["state"] == "UNMAPPED"]}


def solve(pool, *, max_cases=None, minutes=None, keep=(), protect=(), compact=False):
    targets, cases, deps, order, costs = validate(pool)
    require(max_cases is None or type(max_cases) is int and max_cases >= 0, "Invalid case cap")
    budget = duration(minutes)
    must = identifiers(list(keep), "kept cases")
    hard = identifiers(list(protect), "protected targets")
    require(must <= cases.keys() and hard <= targets.keys(), "Unknown case or protected target")
    must.update(i for i, row in cases.items() if row.get("required"))
    available = set()
    for i in order:
        if cases[i].get("available", True) and deps[i] <= available:
            available.add(i)
    forced = set(must)
    for i in reversed(order):
        if i in forced:
            forced.update(deps[i])
    owners = Counter(t for i in available for t in cases[i]["covers"])
    minimum = {t: max(row.get("minimum", 0), int(t in hard)) for t, row in targets.items()}
    compact = compact or (budget is None and max_cases is None)
    cap = len(cases) if max_cases is None else max_cases
    unknown = sorted(i for i in available if costs[i] is None)
    priorities = sorted({t.get("priority", 1) for t in targets.values()})
    ranks = {key: priorities.index(row.get("priority", 1)) for key, row in targets.items()}
    meta = {"format": "suite-plan-v1", "pool_sha256": digest(pool),
            "goal": "compact" if compact else "budget", "max_cases": max_cases, "minutes": minutes,
            "required": sorted(must), "forced": sorted(forced), "minimum": minimum,
            "unknown_minutes": unknown, "unavailable": sorted(cases.keys() - available),
            "original_cases": len(cases), "original": analyze(cases, targets, set(cases)),
            "original_minutes": None if None in costs.values() else sum(costs.values()) / 1000}

    def stop(status, reason):
        return dict(meta, status=status, reason=reason, selected=None, estimated_minutes=None,
                    cases=[cases[i] for i in sorted(cases)], coverage=None)

    problems = sorted(t for t in targets if owners[t] < minimum[t])
    if forced - available or len(forced) > cap or problems:
        return stop("INFEASIBLE", f"Required cases unavailable {sorted(forced - available)}, "
                    f"forced count {len(forced)} vs cap {cap}, unsupported targets {problems}")
    if not cases or not available or not targets:
        return stop("NO_DATA", "No eligible cases or declared targets")
    if budget is not None and unknown:
        return stop("UNKNOWN_DURATION", "Missing minutes for " + ", ".join(unknown))

    # At equal case count and cost only the best additive score matters. A
    # component never shares a target or dependency with a later component.
    def retain(table, size, cost, score, ids):
        key = (size, cost if budget is not None else 0)
        current = table.get(key)
        if current is None or score > current[0] or (score == current[0] and ids < current[1]):
            table[key] = (score, ids)

    def feasible(size, cost):
        return size <= cap and (budget is None or cost <= budget)

    tiers = len(priorities)
    states = {(0, 0): ((0,) * (2 * tiers), ())}
    work = 0
    for block in groups(cases, available, deps):
        options = {}
        fixed = block & forced
        optional = sorted(block - fixed)
        scoped = {t for i in block for t in cases[i]["covers"]}
        for n in range(min(len(optional), cap - len(forced)) + 1):
            work += comb(len(optional), n)
            if work > MAX_WORK:
                return stop("LIMIT_EXCEEDED", "Exact search limit reached, no approximate recommendation")
            for subset in combinations(optional, n):
                chosen = fixed.union(subset)
                if not all(deps[i] <= chosen for i in chosen):
                    continue
                cost = sum(costs[i] for i in chosen) if budget is not None else 0
                if not feasible(len(chosen), cost):
                    continue
                hits = Counter(t for i in chosen for t in cases[i]["covers"])
                if any(hits[t] < minimum[t] for t in scoped):
                    continue
                score = [0] * (2 * tiers)
                for t, count in hits.items():
                    score[ranks[t]] += 1
                    score[tiers + ranks[t]] += int(count >= 2)
                retain(options, len(chosen), cost, tuple(score), tuple(sorted(chosen)))
        work += len(states) * len(options)
        if work > MAX_WORK:
            return stop("LIMIT_EXCEEDED", "Budget combinations exceed exact search limit")
        merged = {}
        for (n, cost), (score, ids) in states.items():
            for (m, delta), (extra, other) in options.items():
                if feasible(n + m, cost + delta):
                    retain(merged, n + m, cost + delta, tuple(a + b for a, b in zip(score, extra)),
                           tuple(sorted(ids + other)))
        states = merged
        if not states:
            return stop("INFEASIBLE", "No plan meets the joint budget and required coverage")

    def rank(state):
        (size, cost), (score, ids) = state
        coverage = tuple(-v for v in score[:tiers])
        backup = tuple(-v for v in score[tiers:])
        return (coverage, (size, cost), backup, ids) if compact else (coverage, backup, (size, cost), ids)

    ids = min(states.items(), key=rank)[1][1]
    chosen = set(ids)
    detail = analyze(cases, targets, chosen)
    spent = None if any(costs[i] is None for i in chosen) else sum(costs[i] for i in chosen) / 1000
    records = []
    overlaps = defaultdict(list)
    for i in sorted(cases):
        if cases[i]["covers"]:
            overlaps[frozenset(cases[i]["covers"])].append(i)
    for i in sorted(cases):
        row = cases[i]
        peers = overlaps[frozenset(row["covers"])]
        single = [t["id"] for t in detail["targets"] if t["retained"] == [i]]
        critical = [t["id"] for t in detail["targets"]
                    if i in t["retained"] and len(t["retained"]) == minimum[t["id"]]]
        needed = sorted(parent for parent in chosen if i in deps[parent])
        reason = ("UNAVAILABLE" if i not in available else "REQUIRED" if i in must else "PREREQUISITE"
                  if needed else "MINIMUM" if critical else "SINGLE" if single
                  else "BACKUP" if i in chosen else "OMITTED")
        records.append(dict(row, selected=i in chosen, reason=reason, sole_targets=single, at_minimum=critical, needed_by=needed,
                            same_coverage=[peer for peer in peers if peer != i]))
    return dict(meta, **detail, status="OPTIMAL", selected=[i for i in order if i in chosen],
                cases=records, estimated_minutes=spent, work=work)
