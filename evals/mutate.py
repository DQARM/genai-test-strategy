#!/usr/bin/env python3
"""Measure executable black-box tests on bounded synthetic products, offline."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__:
    from .calibrate import digest, load, new_file, nonempty, rate, require, save
    from .evaluate import inside, sha, skill_fingerprint
    from .mutation.products import PRODUCTS
else:
    from calibrate import digest, load, new_file, nonempty, rate, require, save
    from evaluate import inside, sha, skill_fingerprint
    from mutation.products import PRODUCTS


ROOT = Path(__file__).resolve().parents[1]
BANK = ROOT / "evals/mutation"
FORMAT = "mutation-cases-v1"
ORIGINS = ("blind", "informed", "synthetic", "unknown")


def text_sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def task(name, budget=8):
    require(type(budget) is int and 1 <= budget <= 8, "Design budget must be 1..8")
    instruction = (BANK / "design.txt").read_text(encoding="utf-8").strip()
    require(instruction.count("最多 8 案") == 1, "Missing budget in task")
    return (instruction.replace("最多 8 案", f"最多 {budget} 案") + "\n\n"
            + (BANK / "briefs" / (name + ".txt")).read_text(encoding="utf-8").strip() + "\n")


def inputs(budget=8):
    # A checkout's newline policy must not change the fixture identity.
    return {"tasks": {k: text_sha(task(k, budget)) for k in PRODUCTS},
            "products_sha256": text_sha((BANK / "products.py").read_text(encoding="utf-8"))}


def stage(out, budget=8):
    require(not out.is_symlink() and not out.exists() and not out.resolve().is_relative_to(ROOT),
            "Choose a new directory outside the checkout")
    frozen = inputs(budget)
    (out / "tasks").mkdir(parents=True)
    (out / "responses").mkdir()
    for name in PRODUCTS:
        new_file(out / "tasks" / (name + ".txt"), task(name, budget))
    save(out / "manifest.json", dict(inputs=frozen, budget=budget, staged_at=datetime.now(timezone.utc).isoformat(),
                                     strategy=skill_fingerprint(ROOT)["files"]))
    return {"packets": list(PRODUCTS), "inputs": frozen}


def freeze(root, model, settings, origin, out):
    """Seal a first attempt without altering any answer or looking at mutation output."""
    require(nonempty(model) and nonempty(settings) and origin in ORIGINS, "Record model, settings and origin")
    manifest = load(inside(root, "manifest.json"))
    budget = manifest.get("budget", 8)
    require(manifest["inputs"] == inputs(budget) and manifest["strategy"] == skill_fingerprint(ROOT)["files"],
            "Task, product or strategy changed since staging")
    for folder, suffix in (("tasks", ".txt"), ("responses", ".json")):
        require({p.name for p in inside(root, folder).iterdir()} == {k + suffix for k in PRODUCTS},
                "Missing or extra file in " + folder)
    suites, raw = [], {}
    for k in PRODUCTS:
        require(sha(inside(root, f"tasks/{k}.txt")) == manifest["inputs"]["tasks"][k], k + " altered task")
        response = inside(root, f"responses/{k}.json")
        data = load(response)
        require(data["product"] == k and 1 <= len(data["cases"]) <= budget, k + " wrong product or case budget")
        suites.append(data)
        raw[k] = sha(response)
    record = dict(format=FORMAT, suites=suites, provenance=dict(
        model=model, settings=settings, origin=origin, inputs=manifest["inputs"],
        staged_at=manifest["staged_at"], strategy_sha256=digest(manifest["strategy"]), responses_sha256=raw))
    if budget != 8:
        record["provenance"]["budget"] = budget
    record["sha256"] = digest(record)
    unpack(record)
    save(out, record)
    return {"path": str(out), "sha256": record["sha256"], "origin": origin}


def unpack(data):
    """Standalone JSON is unverified. Only a complete, bound record can carry attribution."""
    if set(data) != {"suites"}:
        require(set(data) == {"format", "suites", "provenance", "sha256"} and data["format"] == FORMAT,
                "Expected suites or a frozen v1 record")
        require(data["sha256"] == digest({k: v for k, v in data.items() if k != "sha256"}),
                "Changed frozen record")
        meta = data["provenance"]
        budget = meta.get("budget", 8)
        require(meta["inputs"] == inputs(budget), "Reproduce with the original tasks and products")
        require(meta["origin"] in ORIGINS and nonempty(meta["model"]) and nonempty(meta["settings"])
                and nonempty(meta["staged_at"]) and set(meta["responses_sha256"]) == set(PRODUCTS)
                and all(re.fullmatch("[a-f0-9]{64}", h)
                        for h in [meta["strategy_sha256"], *meta["responses_sha256"].values()]),
                "Invalid provenance")
    require(isinstance(data["suites"], list), "Expected suites array")
    suites = {}
    for suite in data["suites"]:
        name, cases = suite["product"], suite["cases"]
        require(set(suite) == {"product", "cases"} and name in PRODUCTS and name not in suites,
                "Unknown or duplicate product, or unexpected fields")
        require(isinstance(cases, list), "Expected cases array")
        ids = set()
        for row in cases:
            require(set(row) == {"id", "purpose", "input", "expect"} and nonempty(row["purpose"])
                    and re.fullmatch("TC-[0-9]+", row["id"]) and row["id"] not in ids,
                    f"{name} invalid case or duplicate ID")
            ids.add(row["id"])
            require(isinstance(row["input"], dict) and isinstance(row["expect"], dict) and row["expect"],
                    f"{name} {row['id']} needs input and at least one assertion")
        suites[name] = cases
    if "provenance" in data:
        require(set(suites) == set(PRODUCTS) and all(1 <= len(s) <= budget for s in suites.values()),
                "Incomplete frozen suite")
    return suites


def typed_equal(a, b):
    # In Python True == 1. It is not an interchangeable response on this interface.
    return type(a) is type(b) and a == b


def differences(expected, observed):
    return [key for key, value in expected.items()
            if key not in observed or not typed_equal(value, observed[key])]


def verify_original(name, product, cases):
    """Verify the complete stated input domain, including cases not chosen by the designer."""
    reference = {}
    for x in product.domain():
        expected = product.reference(x)
        observed = product.execute(x, None)
        require(isinstance(observed, dict) and set(observed) == set(expected)
                and not differences(expected, observed), f"{name} original disagrees with reference at {x}")
        reference[digest(x)] = (x, expected)
    require(reference, name + " empty input domain")
    for case in cases:
        key = digest(case["input"])
        label = f"{name} {case['id']}"
        require(key in reference, label + " outside specified inputs")
        fields = reference[key][1]
        for field, value in case["expect"].items():
            require(field in fields and type(value) is type(fields[field]), label + " invalid assertion " + field)
    return list(reference.values())


def execute_cases(product, change, cases):
    observations = []
    for case in cases:
        actual = product.execute(case["input"], change)
        require(isinstance(actual, dict), "No observable response")
        failed = differences(case["expect"], actual)
        observations.append({"id": case["id"], "observed": actual, "failed": failed})
    return observations


def characterize(product, change, domain):
    count, witness = 0, None
    for x, expected in domain:
        actual = product.execute(x, change)
        require(isinstance(actual, dict), "Missing mutant response")
        fields = sorted(set(differences(expected, actual)) | (actual.keys() - expected.keys()))
        if fields:
            count += 1
            if not witness:
                witness = {"input": x, "original": expected, "mutant": actual, "fields": fields}
    return count, witness


def trial(product, change, cases, baseline, domain):
    # Witnesses are constructed separately and never added to the submitted tests.
    count, witness = characterize(product, change, domain)
    observations = execute_cases(product, change, cases)
    killed_by, changed = [], []
    for row, control in zip(observations, baseline, strict=True):
        actual, original = row["observed"], control["observed"]
        row["changed"] = sorted(set(differences(original, actual)) | (actual.keys() - original.keys()))
        if row["changed"]:
            changed.append(row["id"])
        if row["failed"]:
            killed_by.append(row["id"])
    require(count or not changed, "Inconsistent mutant observations")
    status, gap = "SURVIVED", None
    if count == 0:
        status = "EQUIVALENT"
    elif not cases:
        status = "NOT_RUN"
    elif killed_by:
        status = "KILLED"
    else:
        gap = "UNASSERTED_OUTPUT" if changed else "INPUT_GAP"
    return dict(status=status, differing_inputs=count, witness=witness, observations=observations,
                killed_by=killed_by, changed_cases=changed, gap=gap)


STATES = ("KILLED", "SURVIVED", "EQUIVALENT", "NOT_RUN", "INVALID_BASELINE", "ERROR")


def summary(rows):
    counts = Counter(r["status"] for r in rows)
    killed, available = counts["KILLED"], counts["KILLED"] + counts["SURVIVED"]
    return {"counts": {k: counts[k] for k in STATES}, "planned": len(rows),
            "score": rate(killed, available),
            "coverage": rate(available, len(rows) - counts["EQUIVALENT"]),
            "survivors": [r["id"] for r in rows if r["status"] == "SURVIVED"]}


def measure(name, product, cases):
    domain = verify_original(name, product, cases)
    baseline = execute_cases(product, None, cases)
    invalid = [r["id"] for r in baseline if r["failed"]]
    rows = []
    for change, label in product.changes.items():
        row = {"id": change, "product": name, "change": label}
        if invalid:
            row.update(status="INVALID_BASELINE", error="Incorrect original expectations: " + ", ".join(invalid))
        else:
            try:
                row.update(trial(product, change, cases, baseline, domain))
            except Exception as exc:
                # Preserve diagnostics and let other variants run. Never count a crash as a kill.
                row.update(status="ERROR", error=f"{type(exc).__name__}: {exc}")
        rows.append(row)
    return dict(product=name, domain_size=len(domain), cases=cases, baseline=baseline,
                invalid_cases=invalid, rows=rows, summary=summary(rows))


def evaluate(data, limit=None):
    suites = unpack(data)
    if limit is not None:
        require(type(limit) is int and limit > 0, "Use a positive prefix length")
        suites = {k: v[:limit] for k, v in suites.items()}
    products = [measure(name, p, suites.get(name, [])) for name, p in PRODUCTS.items()]
    rows = [r for block in products for r in block["rows"]]
    require(rows and len({r["id"] for r in rows}) == len(rows), "Missing or duplicate mutation ID")
    metrics = summary(rows)
    c = metrics["counts"]
    status = ("ERROR" if c["ERROR"] else "INVALID_BASELINE" if c["INVALID_BASELINE"]
              else "NOT_RUN" if not any(suites.values()) else "PARTIAL" if c["NOT_RUN"]
              else "COMPLETE")
    return dict(format="mutation-report-v1", status=status, summary=metrics, products=products,
                provenance=(data.get("provenance", {"origin": "unknown"}) if limit is None else
                            {"origin": "prefix", "per_product": limit, "source": digest(data)}),
                suite_sha256=digest(data), inputs=inputs(data.get("provenance", {}).get("budget", 8)),
                cases=sum(len(cases) for cases in suites.values()), curve=curve(products))


def augment(data, extra, limit=None):
    """Keep the original cases and report discovery separately from directed follow-up."""
    before = evaluate(data, limit)
    require(before["status"] == "COMPLETE", "Need a complete baseline before adding tests")
    first = {p["product"]: p["cases"] for p in before["products"]}
    more = unpack(extra)
    require(any(more.values()), "No additional tests")
    suites = [{"product": name, "cases": first.get(name, []) + more.get(name, [])} for name in PRODUCTS]
    after = evaluate({"suites": suites})
    before_ids = set(before["summary"]["survivors"])
    gains = [r["id"] for p in after["products"] for r in p["rows"]
             if r["id"] in before_ids and r["status"] == "KILLED"]
    after.update(before=before, supplement_sha256=digest(extra), newly_killed=gains,
                 provenance={"origin": "informed"})
    return after


def control(data):
    """Weaken only the oracle on a copy. Not an additional blind design."""
    suites = unpack(data)
    selected = []
    for name, rows in suites.items():
        require(all("status" in row["expect"] for row in rows), "Control requires an existing status assertion")
        cases = [{**row, "expect": {"status": row["expect"]["status"]}} for row in rows]
        selected.append(dict(product=name, cases=cases))
    original = evaluate(data)
    require(original["status"] == "COMPLETE", "Control requires valid, complete original tests")
    result = evaluate({"suites": selected})
    result.update(provenance={"origin": "status-only"}, source_sha256=digest(data))
    return result


def curve(blocks):
    """Replay prefixes using only observed kills in the submitted order."""
    points = []
    for n in range(1, max((len(b["cases"]) for b in blocks), default=0) + 1):
        kills = count = size = 0
        for block in blocks:
            ids = {c["id"] for c in block["cases"][:n]}
            size += len(ids)
            for row in block["rows"]:
                if row["status"] in ("KILLED", "SURVIVED"):
                    count += 1
                    kills += bool(ids.intersection(row["killed_by"]))
        points.append({"limit": n, "cases": size, "score": rate(kills, count)})
    return points


def ratio(r):
    pct = "UNKNOWN" if r["percent"] is None else f'{r["percent"]:g}%'
    return f'{r["numerator"]}/{r["denominator"]} · {pct}'


def lines(report):
    if "before" in report:
        yield "原始案例 " + ratio(report["before"]["summary"]["score"])
        yield "追加後首次抓到 " + (", ".join(report["newly_killed"]) or "—")
    yield f'突變測試 {report["status"]} · {report["provenance"]["origin"]} · {report["cases"]} cases'
    s = report["summary"]
    yield "突變分數 " + ratio(s["score"]) + "  有效執行覆蓋 " + ratio(s["coverage"])
    yield "  ".join(f"{k} {v}" for k, v in s["counts"].items())
    for block in report["products"]:
        yield block["product"] + "  " + ratio(block["summary"]["score"])
        for row in block["rows"]:
            if row["status"] not in ("KILLED", "EQUIVALENT"):
                yield "  " + " ".join(filter(None, (row["id"], row["status"], row.get("gap"),
                                                     row["change"], row.get("error"))))
    yield "僅限合成產品的指定輸入與觀察範圍。分數不能用來核准放行。"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("check-suite", help="Validate the fixed products and frozen design")
    p = commands.add_parser("stage", help="Stage isolated design tasks")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--budget", type=int, default=8, help="Maximum cases per product, 1 to 8")
    p = commands.add_parser("freeze", help="Preserve source metadata and submitted cases")
    p.add_argument("directory", type=Path)
    p.add_argument("--model", required=True)
    p.add_argument("--settings", default="UNKNOWN")
    p.add_argument("--origin", choices=ORIGINS, default="unknown")
    p.add_argument("--out", type=Path, required=True)
    p = commands.add_parser("run", help="Run JSON test data on trusted internal functions only")
    p.add_argument("file", nargs="?", type=Path, default=BANK / "first.json")
    variants = p.add_mutually_exclusive_group()
    variants.add_argument("--add", type=Path, help="Measure a follow-up separately")
    variants.add_argument("--status-only", action="store_true", help="Negative oracle control")
    p.add_argument("--limit", type=int, help="Replay only the first N cases per product")
    p.add_argument("--fail-on-survivor", action="store_true", help="Exit 1 for a complete run with survivors")
    p.add_argument("--json", action="store_true")
    p.add_argument("--html", type=Path, help="Write a new offline report")
    args = parser.parse_args()
    try:
        if args.cmd == "stage":
            data = stage(args.out, args.budget)
        elif args.cmd == "freeze":
            data = freeze(args.directory.resolve(), args.model, args.settings, args.origin, args.out)
        elif args.cmd == "check-suite":
            design = load(BANK / "first.json")
            require("provenance" in design, "Missing frozen design")
            report = evaluate(design)
            reduced = load(BANK / "short.json")
            require("provenance" in reduced, "Missing limited design")
            other = evaluate(reduced)
            require(report["status"] == other["status"] == "COMPLETE", "Fixture or baseline verification failed")
            unpack(load(BANK / "followup.json"))
            data = {"valid": True, "products": len(report["products"]), "cases": report["cases"],
                    "limited_cases": other["cases"], "limited_counts": other["summary"]["counts"],
                    "domain_size": sum(b["domain_size"] for b in report["products"]),
                    "mutations": report["summary"]["planned"], "counts": report["summary"]["counts"]}
        else:
            cases = load(args.file)
            if args.add:
                data = augment(cases, load(args.add), args.limit)
            elif args.status_only:
                require(args.limit is None, "Use a separate prefix or status control")
                data = control(cases)
            else:
                data = evaluate(cases, args.limit)
            if args.html:
                require(args.html.suffix.lower() == ".html", "Use a new .html file")
                if __package__:
                    from .mutation.report import render
                else:
                    from mutation.report import render
                new_file(args.html, render(data))
            print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else "\n".join(lines(data)))
            if args.fail_on_survivor and data["status"] == "COMPLETE" and data["summary"]["survivors"]:
                return 1
            return {"COMPLETE": 0, "ERROR": 2}.get(data["status"], 3)
        print(json.dumps(data, ensure_ascii=False))
        return 0
    except (ValueError, KeyError, OSError, TypeError, AttributeError, RecursionError) as error:
        parser.exit(2, "Error: " + str(error) + "\n")


if __name__ == "__main__":
    sys.exit(main())
