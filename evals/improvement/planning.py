"""Exact, bounded multicover. Keep the trade-off between case count and serial time."""
from collections import Counter

if "." in __package__:
    from ..optimization import solver as s
else:
    from optimization import solver as s


def eligible(order, cases, deps):
    available = set()
    for cid in order:
        if cases[cid].get("available", True) and deps[cid] <= available:
            available.add(cid)
    return available


def frontier(order, cases, deps, costs, needs, preferred, limit=s.MAX_WORK):
    """Order is topological. Only prerequisite IDs still needed later affect future choices.

    At equal capped coverage, live prerequisites and size, any cheaper prefix dominates.
    For a tie, prefer fewer additions to the draft and then a stable sequence of IDs.
    All feasible counts are considered even if the user's budget is smaller.
    """
    targets = sorted(needs)
    threshold = tuple(needs[key] for key in targets)
    slot = {t: i for i, t in enumerate(targets)}
    last = {cid: i for i, cid in enumerate(order)}
    final_use = {}
    for i in reversed(range(len(order))):
        cid = order[i]
        last[cid] = final_use.setdefault(cases[cid]["scenario"], i)
    for i, cid in enumerate(order):
        for parent in deps[cid]:
            # A later revision may still be incompatible after the last dependent.
            last[parent] = max(last[parent], i)
    states = {((0,) * len(targets), frozenset(), 0): (0, 0, ())}
    work = 0
    remaining = Counter(t for cid in order for t in cases[cid]["covers"])
    for i, cid in enumerate(order):
        case = cases[cid]
        active = [slot[t] for t in case["covers"]]
        remaining.subtract(case["covers"])
        lower = [(j, threshold[j] - remaining[targets[j]]) for j in active
                 if remaining[targets[j]] < threshold[j]]
        updated = {}
        for (levels, live, size), (cost, changes, ids) in states.items():
            work += 1
            if work > limit:
                return None, work
            future = frozenset(k for k in live if last[k] > i)
            duplicate = any(cases[k]["scenario"] == case["scenario"] for k in live)
            for choose in (False, True):
                if choose:
                    if duplicate or not deps[cid] <= live:
                        continue
                    raised = list(levels)
                    for j in active:
                        raised[j] = min(raised[j] + 1, threshold[j])
                    counts = tuple(raised)
                    saved = future | {cid} if last[cid] > i else future
                    value = cost + costs[cid], changes + (cid not in preferred), ids + (cid,)
                else:
                    if case.get("required"):
                        continue
                    counts, saved, value = levels, future, (cost, changes, ids)
                if any(counts[j] < minimum for j, minimum in lower):
                    continue
                key = counts, saved, size + int(choose)
                if key not in updated or value < updated[key]:
                    updated[key] = value
        states = updated

    options = sorted((size, cost, ids) for (counts, _, size), (cost, _, ids) in states.items()
                     if counts == threshold)
    result = []
    for n, time, ids in options:
        if not result or time < result[-1][1]:
            result.append((n, time, ids))
    return result, work


def minimum_plans(order, cases, deps, costs, needs, preferred, cap, minutes):
    """Only certified alternatives appear in the frontier. No optimistic unknown costs."""
    available = eligible(order, cases, deps)
    mandatory = {i for i, row in cases.items() if row.get("required")}
    support = {(t, cases[i]["scenario"]) for i in available for t in cases[i]["covers"]}
    counts = Counter(t for t, _ in support)
    shortage = {t: needs[t] - counts[t] for t in sorted(needs) if needs[t] > counts[t]}
    unknown = sorted(i for i in available if costs[i] is None)
    report = dict(unavailable=sorted(cases.keys() - available), unsupported=shortage,
                  blocked_required=sorted(mandatory - available), unknown_minutes=unknown,
                  frontier=[], minimum_cases=None, minimum_minutes=None, extra_cases=None, extra_minutes=None,
                  cases_under_time=None, minutes_under_cap=None, selected=None, work=0)
    if shortage or mandatory - available:
        return dict(report, status="UNSUPPORTED")
    timed = not unknown
    weights = costs if timed else dict.fromkeys(available, 0)
    options, work = frontier([i for i in order if i in available], cases, deps, weights, needs, preferred)
    report["work"] = work
    if options is None:
        return dict(report, status="LIMIT_EXCEEDED")
    if not options:
        return dict(report, status="INCOMPATIBLE")
    budget = s.duration(minutes)
    report["minimum_cases"] = options[0][0]
    report["minimum_minutes"] = options[-1][1] / 1000 if timed else None
    report["frontier"] = [dict(count=n, minutes=time / 1000 if timed else None, ids=list(ids))
                          for n, time, ids in options]
    if budget is not None and not timed:
        return dict(report, status="UNKNOWN_DURATION")
    by_time = [(n, cost, ids) for n, cost, ids in options if budget is None or cost <= budget]
    by_count = [(n, cost, ids) for n, cost, ids in options if cap is None or n <= cap]
    if by_time:
        report["cases_under_time"] = by_time[0][0]
        if cap is not None:
            report["extra_cases"] = max(0, by_time[0][0] - cap)
    if by_count and timed:
        report["minutes_under_cap"] = by_count[-1][1] / 1000
        if budget is not None:
            report["extra_minutes"] = max(0, by_count[-1][1] - budget) / 1000
    if not by_time or (cap is not None and by_time[0][0] > cap):
        return dict(report, status="BUDGET_SHORTFALL")
    report["selected"] = list(by_time[0][2])
    return dict(report, status="FEASIBLE")
