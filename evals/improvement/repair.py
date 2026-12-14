"""Post-hoc diagnostics. Never feed these candidates back into a first attempt."""
from .trial import PRODUCTS, baseline, conditions, m, steps


def coverage_table(name, challenge):
    """All assertions are mandatory, so each row can be indexed by its input alone."""
    product = m.PRODUCTS[name]
    inputs = list(product.domain())
    hits = [set() for _ in inputs]
    for i, x in enumerate(inputs):
        expected = product.reference(x)
        for key in product.changes:
            if m.differences(expected, product.execute(x, key)):
                hits[i].add(key)
    if challenge:
        for row in challenge["rows"]:
            if row["product"] == name:
                for i, actual in row["changes"]:
                    if m.differences(product.reference(inputs[i]), actual):
                        hits[i].add(row["id"])
    return inputs, hits, {m.digest(x): i for i, x in enumerate(inputs)}


def repair(name, cases, table):
    """Find a single equal-cost replacement preserving every old and revised detection."""
    inputs, hits, index = table
    old = [index[m.digest(c["input"])] for c in baseline()[name]["cases"]]
    selected = [index[m.digest(c["input"])] for c in cases]
    before = set().union(*(hits[i] for i in old))
    current = set().union(*(hits[i] for i in selected))
    target = current | before
    if before <= current:
        return None
    info = dict(lost=sorted(before - current), protect=sorted(target), options=0)
    best = None
    covered = conditions(name, cases)
    for pos, case in enumerate(cases):
        fixed = set().union(*(hits[j] for j in selected if j != selected[pos]))
        need = target - fixed
        for i, detected in enumerate(hits):
            if i in selected or not need <= detected:
                continue
            if steps(name, [{"input": inputs[i]}]) != steps(name, [case]):
                continue
            info["options"] += 1
            combined = fixed | detected
            revised = cases[:pos] + [{"input": inputs[i]}] + cases[pos+1:]
            lost_conditions = sorted(covered - conditions(name, revised))
            rank = (len(lost_conditions), -len(combined), i not in old, pos, i)
            if best is None or rank < best:
                best = rank
                proposal = dict(id=case["id"], input=inputs[i], expect=m.PRODUCTS[name].reference(inputs[i]),
                                purpose="取回原案檢出能力，並保留改寫後已檢出的行為。")
                info.update(lost_conditions=lost_conditions, replace=case, proposal=proposal, recovered=info["lost"],
                            additional=sorted(combined - target), after=sorted(combined))
    return dict(info, status="CANDIDATE" if best else "NO_SINGLE_SWAP")


def suggest(report, challenge):
    """Only called with a freshly assessed report and its verified observations."""
    results = {}
    for name in PRODUCTS:
        rows = [r for r in report["answers"] if r["product"] == name and r["status"] == "VALID"]
        table = coverage_table(name, challenge)
        for r in rows:
            candidate = repair(name, r["cases"], table)
            if candidate:
                results[r["key"]] = candidate
    return dict(status="EXPLORATORY", used_holdout=challenge is not None, items=results)
