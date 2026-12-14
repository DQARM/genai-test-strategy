"""Freeze strategies against published evidence before opening a separate challenge."""
from .solver import FORMAT, analyze, solve, validate

if "." in __package__:
    from .. import mutate as mut
else:
    import mutate as mut


def features(product, x):
    """Observable input strata, not claims of behavior or defect detection."""
    if product == "fees":
        n = x["minutes"]
        return {"weekend" if x["weekend"] else "weekday", "member" if x["member"] else "guest",
                "free" if n <= 15 else "paid",
                "edge" if n in (0, 120) else "end" if (n - 15) % 30 == 0 else "partial"}
    if product == "sorter":
        seq = x["scans"]
        return {"last-" + seq[-1], "unknown" if "UNKNOWN" in seq else "recognized",
                "single" if len(seq) == 1 else "multiple",
                "repeated" if len(set(seq)) < len(seq) else "distinct"}
    if product == "links":
        rates = x["mbps"]
        return {"all-ok" if min(rates) >= 8 else "slow", "zero" if 0 in rates else "positive",
                "tie" if rates.count(min(rates)) > 1 else "unique", "min-" + str(rates.index(min(rates)) + 1)}
    mut.require(product == "panel", "Missing input model")
    ops = x["actions"]
    return set(ops) | {"last-" + ops[-1], "reboot" if ops.count("BOOT") > 1 else "at-most-one-boot"}


def build(report, conditions=False):
    """Derive incidence from successful, eligible observations, never from a witness."""
    mut.require(report["status"] == "COMPLETE", "Need complete mutation measurements")
    cases, targets = [], {}
    for block in report["products"]:
        name = block["product"]
        live = [r for r in block["rows"] if r["status"] in ("KILLED", "SURVIVED")]
        for r in live:
            targets[r["id"]] = dict(id=r["id"], kind="mutation", priority=1)
        for case in block["cases"]:
            cid, x = case["id"], case["input"]
            covers = [r["id"] for r in live if cid in r["killed_by"]]
            if conditions:
                for group in sorted(features(name, x)):
                    key = f"{name}/{group}"
                    targets[key] = dict(id=key, kind="condition", priority=2)
                    covers.append(key)
            # Synthetic estimates. Never inferred for imported project cases.
            minutes = 2 + len(x.get("actions", x.get("scans", [])))
            cases.append(dict(id=f"{name}/{cid}", covers=covers, minutes=minutes, note=case["purpose"]))
    return {"format": FORMAT, "cases": cases, "targets": list(targets.values())}


def published(batch="first"):
    mut.require(batch in ("first", "short"), "Unknown design")
    return mut.evaluate(mut.load(mut.BANK / (batch + ".json")))


def benchmark():
    """No arguments, private identifiers, held-out outcomes or feedback channel."""
    first, short = published(), published("short")
    known, mixed = build(first), build(first, True)
    small = build(short)
    budget = sum(c["minutes"] for c in known["cases"]) / 2
    n = len(known["cases"]) // 2
    original = [c["id"] for c in known["cases"]]
    prefix = [b["product"] + "/" + c["id"] for b in first["products"] for c in b["cases"][:4]]
    plans = []

    def add(name, batch, ids, goal):
        pool = small if batch == "short" else known
        targets, cases, *_ = validate(pool)
        mut.require(ids is not None and set(ids) <= cases.keys(), "Plan generation failed")
        result = analyze(cases, targets, set(ids))
        plans.append({"name": name, "batch": batch, "selected": ids, "goal": goal,
                      "minutes": sum(cases[i]["minutes"] for i in ids),
                      "known": result["coverage"], "lost": result["lost"],
                      "singletons": result["singletons"]})

    add("full", "first", original, "完整第一批")
    add("prefix", "first", prefix, "各產品取前四案")
    add("short", "short", [c["id"] for c in small["cases"]], "另一批獨立設計")
    add("compact", "first", solve(known)["selected"], "保留已檢出突變，最少案數")
    add("budget", "first", solve(known, max_cases=n)["selected"], f"最多 {n} 案，優先增加第二案")
    add("diverse", "first", solve(mixed, max_cases=n)["selected"], f"最多 {n} 案，兼顧輸入類型")
    add("time", "first", solve(known, minutes=budget)["selected"], f"估時上限 {budget:g} 分鐘")
    material = {"format": "frozen-strategies-v1", "plans": plans, "designs": {
        "first": first["suite_sha256"], "short": short["suite_sha256"]},
        "matrix": mut.digest(known), "with_conditions": mut.digest(mixed)}
    return dict(material, sha256=mut.digest(material))


def score_rows(frozen, rows, designs):
    """Reconstruct the entire documented domain. Compare behavior, not just IDs."""
    mut.require(isinstance(rows, list) and rows, "Missing observations")
    outcomes, domains, seen = {}, {}, set()
    known = {i for p in mut.PRODUCTS.values() for i in p.changes}
    for row in rows:
        mut.require(isinstance(row, dict) and set(row) == {
            "id", "product", "domain_size", "domain_sha256", "changes"}, "Invalid challenge record")
        key, name = row["id"], row["product"]
        mut.require(mut.nonempty(key) and key == key.strip() and key not in known and key not in outcomes
                    and name in mut.PRODUCTS, "Repeated or invalid challenge ID")
        if name not in domains:
            product = mut.PRODUCTS[name]
            inputs = list(product.domain())
            reference = [product.reference(x) for x in inputs]
            domains[name] = reference, {mut.digest(x): j for j, x in enumerate(inputs)}
            seen.add((name, mut.digest(reference)))
            for change in product.changes:
                seen.add((name, mut.digest([product.execute(x, change) for x in inputs])))
        normal, positions = domains[name]
        changes = row["changes"]
        mut.require(type(row["domain_size"]) is int and row["domain_size"] == len(normal)
                    and isinstance(changes, list) and changes, "Missing or empty observation domain")
        actual, indexes = normal.copy(), set()
        for delta in changes:
            mut.require(isinstance(delta, list) and len(delta) == 2, "Expected [index, response]")
            j, observed = delta
            mut.require(type(j) is int and 0 <= j < len(normal) and j not in indexes, "Bad response position")
            indexes.add(j)
            expected = normal[j]
            mut.require(isinstance(observed, dict) and observed.keys() == expected.keys()
                        and all(type(v) is type(expected[k]) for k, v in observed.items())
                        and observed != expected, "Incomplete, unchanged or invalid typed response")
            actual[j] = observed
        fingerprint = mut.digest(actual)
        mut.require(fingerprint == row["domain_sha256"] and (name, fingerprint) not in seen,
                    "Changed, duplicate or previously known behavior")
        seen.add((name, fingerprint))
        hits = {}
        for batch, suites in designs.items():
            hits[batch] = [f"{name}/{c['id']}" for c in suites[name]
                           if mut.differences(c["expect"], actual[positions[mut.digest(c["input"])]])]
        outcomes[key] = hits
    results = []
    for plan in frozen["plans"]:
        selected, batch = set(plan["selected"]), plan["batch"]
        detected = {k: sorted(selected.intersection(v[batch])) for k, v in outcomes.items()}
        found = {k for k, cases in detected.items() if cases}
        reference = {k for k, v in outcomes.items() if v["first"]}
        results.append(dict(plan, holdout=mut.rate(len(found), len(rows)), detected=detected,
                            missed=sorted(outcomes.keys() - found), lost_vs_full=sorted(reference - found),
                            new_vs_full=sorted(found - reference),
                            retained=mut.rate(len(found & reference), len(reference))))
    return results


def assess(frozen, measurements):
    """Bound, separate evaluation. Never accept code or a private matrix as selection input."""
    mut.require(mut.digest(frozen) == mut.digest(benchmark()), "Different selection or design")
    mut.require(set(measurements) == {"format", "frozen_sha256", "rows", "sha256"}
                and measurements["format"] == "held-out-observations-v1"
                and measurements["frozen_sha256"] == frozen["sha256"]
                and measurements["sha256"] == mut.digest({k: v for k, v in measurements.items() if k != "sha256"}),
                "Unbound or changed challenge")
    designs = {key: mut.unpack(mut.load(mut.BANK / (key + ".json"))) for key in frozen["designs"]}
    results = score_rows(frozen, measurements["rows"], designs)
    return {"format": "suite-assessment-v1", "plans": results, "frozen_sha256": frozen["sha256"],
            "observations_sha256": measurements["sha256"]}
