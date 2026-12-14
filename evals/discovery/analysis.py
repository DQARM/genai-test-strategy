"""Compare input reach, same-case assertions and matched boundary pairs separately."""
from collections import defaultdict
from itertools import combinations
from math import comb

from .model import MAX_ROWS, Space, digest, require

if "." in __package__:
    from ..calibrate import rate
else:
    from calibrate import rate

STAGES = ("original", "proposed")


def change(old, new):
    if old:
        return "RETAINED" if new else "LOST"
    return "GAINED" if new else "OPEN"


def compare(row, sides):
    old, new = sides
    return dict(row, original=old, proposed=new, input_change=change(old["hit"], new["hit"]),
                check_change=change(old["complete"], new["complete"]))


def evidence(cases, ids):
    ids = sorted(ids)
    verified = [key for key in ids if cases[key]["complete"]]
    return dict(ids=ids, verified=verified, hit=bool(ids), complete=bool(verified))


def combinations_for(space, matrix, suites, strength):
    """Every t-tuple has at least one feasible full extension. Deduplicate by level indices."""
    if strength == len(space.keys):
        return matrix
    result = []
    for dims in combinations(range(len(space.keys)), strength):
        groups = defaultdict(list)
        for loc, cell in space.cells.items():
            groups[tuple(loc[i] for i in dims)].append(cell["id"])
        for levels, members in groups.items():
            labels = {space.keys[i]: space.axes[i].levels[j] for i, j in zip(dims, levels)}
            item = dict(id=f"T{len(result)+1:04d}", levels=labels, cells=members)
            sides = [evidence(suites[stage], (cid for key in members for cid in matrix[key][stage]["ids"]))
                     for stage in STAGES]
            result.append(compare(item, sides))
    return {r["id"]: r for r in result}


def boundary_side(cases, left, right, field):
    """A pair requires the very same raw context, not just two hits in adjacent bins."""
    def contexts(ids):
        return {digest({k: v for k, v in cases[cid]["input"].items() if k != field}) for cid in ids}

    hit = contexts(left["ids"]) & contexts(right["ids"])
    good = contexts(left["verified"]) & contexts(right["verified"])
    return dict(left=left["ids"], right=right["ids"], hit=bool(hit), complete=bool(good),
                split=bool(left["ids"] and right["ids"] and not hit))


def boundaries(space, suites, matrix, depth):
    points, pairs = {}, {}
    for i, axis in enumerate(space.axes):
        if not axis.numeric:
            continue
        name = axis.name
        by_point, contexts = {}, defaultdict(list)
        for loc, cell in space.cells.items():
            j = loc[i]
            ctx = loc[:i] + loc[i+1:]
            contexts[ctx].append(loc)
            for value in axis.probes(j, depth):
                require(len(points) < MAX_ROWS, "Too many boundary probes")
                probe = dict(id=f"B{len(points)+1:04d}", factor=name, value=value, cell=cell["id"],
                             example={**cell["levels"], name: value})
                sides = [evidence(suites[s], (key for key in matrix[cell["id"]][s]["ids"]
                                             if suites[s][key]["input"][name] == value)) for s in STAGES]
                points[probe["id"]] = by_point[loc, value] = compare(probe, sides)

        for group in contexts.values():
            # Without an explicit watch list, omit invariants such as a constant status code.
            watched = space.watch or {k for k in space.outputs if len({digest(space.cells[loc]["expect"][k]) for loc in group
                                                       if k in space.cells[loc]["expect"]}) > 1}
            for lo, hi in zip(group, group[1:]):
                if hi[i] != lo[i] + 1:
                    continue  # never span an excluded class
                left = by_point[lo, axis.last(lo[i])]
                right = by_point[hi, axis.levels[hi[i]]]
                a, b = space.cells[lo]["expect"], space.cells[hi]["expect"]
                known = a.keys() & b.keys()
                changed = {k for k in known if digest(a[k]) != digest(b[k])}
                stable = (watched & known) - changed
                pair = dict(id=f"P{len(pairs)+1:04d}", factor=name, left=left["id"], right=right["id"],
                            changed=sorted(changed), masked_by=sorted(stable) if changed else [],
                            unknown=sorted(set(space.outputs) - known))
                sides = [boundary_side(suites[s], left[s], right[s], name) for s in STAGES]
                pairs[pair["id"]] = compare(pair, sides)
    return points, pairs


def summary(groups, cases, space, stage):
    result = {}
    for key, entries in groups.items():
        result[key] = {k: rate(sum(r[stage][k] for r in entries), len(entries)) for k in ("hit", "complete")}
    result["assertions"] = rate(sum(len(c["checked"]) for c in cases.values()), len(cases) * len(space.outputs))
    result["cases"] = len(cases)
    result["weak"] = [cid for cid, case in cases.items() if not case["complete"]]
    return result


def analyze(doc, *, strength=None, depth=3, original=None, proposed=None):
    """Review the supplied designs. Never execute cases or call a product implementation."""
    space = Space(doc)
    n = len(space.keys)
    strength = min(2, n) if strength is None else strength
    require(type(strength) is int and 1 <= strength <= n, "Strength must be between 1 and the factor count")
    require(type(depth) is int and depth in (2, 3), "Boundary depth must be 2 or 3")
    raw = dict(original=doc["original"] if original is None else original,
               proposed=doc["proposed"] if proposed is None else proposed)
    suites = {key: space.audit(rows) for key, rows in raw.items()}
    require(comb(n, strength) * (len(space.cells) + sum(map(len, suites.values()))) <= MAX_ROWS,
            "Projection work exceeds 50000, narrow the scope or choose another strength")
    members = {s: defaultdict(list) for s in STAGES}
    for s, cases in suites.items():
        for cid, case in cases.items():
            members[s][case["cell"]].append(cid)
    matrix = {cell["id"]: compare(cell, [evidence(suites[s], members[s][cell["id"]]) for s in STAGES])
              for cell in space.cells.values()}
    tuples = combinations_for(space, matrix, suites, strength)
    points, pairs = boundaries(space, suites, matrix, depth)
    groups = dict(matrix=list(matrix.values()), combinations=list(tuples.values()),
                  boundary=list(points.values()), pairs=list(pairs.values()))
    totals = {s: summary(groups, suites[s], space, s) for s in STAGES}
    spec_gaps = [k for k, cell in matrix.items() if cell["conflicts"] or cell["unknown"]]
    masked = [k for k, row in pairs.items() if row["masked_by"]]
    # A design can fill every cell yet lose one specific endpoint or a matching pair.
    delta = {key: {flag: [r["id"] for r in rows if r[flag] == "LOST"]
                   for flag in ("input_change", "check_change")} for key, rows in groups.items()}
    open_items = any(not r["proposed"]["complete"] for rows in groups.values() for r in rows)
    status = "NO_SCOPE" if not matrix else "REVIEW" if open_items or totals["proposed"]["weak"] else "COVERED"
    model = {k: v for k, v in doc.items() if k not in STAGES}
    source = dict(model_sha256=digest([space.keys, model]), original_sha256=digest(raw["original"]),
                  proposed_sha256=digest(raw["proposed"]))
    return dict(format="discovery-result-v1", status=status, model=model, factor_order=space.keys, source=source,
                strength=strength,
                depth=depth, raw_size=space.size, feasible_size=space.feasible,
                excluded=list(space.excluded.values()), spec_gaps=spec_gaps, masked=masked, lost=delta,
                totals=totals, cases=suites, **groups)
