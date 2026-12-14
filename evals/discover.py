#!/usr/bin/env python3
"""Review boundary, combination and assertion coverage of two offline test designs."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from .calibrate import load, new_file, require, save
    from .discovery import analysis, report, sequence, sequence_report
else:
    from calibrate import load, new_file, require, save
    from discovery import analysis, report, sequence, sequence_report


EXAMPLES = Path(__file__).resolve().parent / "discovery"


def read_suite(path, product):
    if not path:
        return None
    data = load(path)
    require(set(data) == {"product", "cases"} and data["product"] == product
            and isinstance(data["cases"], list), "Expected cases for " + product)
    return data["cases"]


def check_suite():
    """Public controls only. The expected gaps are intentional."""
    fees = analysis.analyze(load(EXAMPLES / "fees.json"))
    network = analysis.analyze(load(EXAMPLES / "network.json"))
    total = fees["totals"]["proposed"]
    require(fees["status"] == network["status"] == "REVIEW" and fees["feasible_size"] == 484
            and total["matrix"]["hit"] == analysis.rate(4, 20)
            and total["pairs"]["complete"] == analysis.rate(1, 16)
            and len(fees["lost"]["matrix"]["input_change"]) == 1
            and len(fees["masked"]) == 4, "Fee controls failed")
    probes = {r["id"]: r["value"] for r in fees["boundary"]}
    require(all((probes[p["left"]], probes[p["right"]]) == (105, 106)
                and p["changed"] == ["blocks"] for p in fees["pairs"] if p["masked_by"]),
            "Masked boundary control failed")
    checks = network["totals"]["proposed"]
    require(checks["matrix"]["hit"] == analysis.rate(4, 6)
            and checks["matrix"]["complete"] == analysis.rate(1, 6)
            and len(network["spec_gaps"]) == 1 and len(network["excluded"]) == 2
            and checks["assertions"] == analysis.rate(5, 8), "Network controls failed")
    return dict(valid=True, models=2, cells=[len(r["matrix"]) for r in (fees, network)],
                masked_pairs=len(fees["masked"]), weak=len(checks["weak"]))


def check_sequence():
    gateway = sequence.analyze(load(EXAMPLES / "gateway-sequence.json"))
    dispatch = sequence.analyze(load(EXAMPLES / "dispatch-sequence.json"))
    before, after = (gateway["totals"][s] for s in analysis.STAGES)
    require(gateway["status"] == "REVIEW" and len(gateway["spec_gaps"]) == 2
            and len(gateway["aliases"]) == 1 and after["failures"]["complete"] == analysis.rate(2, 2)
            and before["recoveries"]["complete"] == analysis.rate(1, 2)
            and after["recoveries"]["complete"] == analysis.rate(0, 2)
            and after["transitions"]["hit"] == analysis.rate(8, 9)
            and after["transitions"]["complete"] == analysis.rate(6, 9)
            and after["sequences"]["complete"] == analysis.rate(5, 18)
            and after["observations"]["complete"] == analysis.rate(18, 24), "Gateway control failed")
    require(dispatch["status"] == "COVERED"
            and dispatch["totals"]["original"]["sequences"]["complete"] == analysis.rate(4, 5)
            and dispatch["totals"]["proposed"]["sequences"]["complete"] == analysis.rate(5, 5),
            "Dispatch control failed")
    return dict(valid=True, models=2, transitions=[len(x["groups"]["transitions"]) for x in (gateway, dispatch)],
                gaps=len(gateway["spec_gaps"]), aliases=len(gateway["aliases"]))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-suite", help="Validate the two public controls")
    commands.add_parser("check-sequence", help="Validate transition and observation controls")
    for name, default in (("analyze", "fees.json"), ("sequence", "gateway-sequence.json")):
        review = commands.add_parser(name, help="0 covered, 3 review needed, 2 invalid input or tool error")
        review.add_argument("model", nargs="?", type=Path, default=EXAMPLES / default)
        for side in analysis.STAGES:
            review.add_argument("--" + side, type=Path, help="Replace the embedded suite with a product/cases JSON")
        if name == "analyze":
            review.add_argument("--strength", type=int, help="t-way projection, defaults to pairwise when possible")
            review.add_argument("--depth", type=int, choices=(2, 3), default=3, help="Boundary depth (default 3)")
        else:
            review.add_argument("--length", type=int, choices=(2, 3, 4), default=2,
                                help="Include adjacent sequences of length 2 through N")
        review.add_argument("--json", action="store_true", help="Print structured JSON")
        review.add_argument("--out", type=Path, help="New JSON file")
        review.add_argument("--html", type=Path, help="New offline HTML file")
    args = parser.parse_args(argv)
    try:
        if args.command in ("check-suite", "check-sequence"):
            print(json.dumps(check_suite() if args.command == "check-suite" else check_sequence()))
            return 0
        for path, suffix in ((args.out, ".json"), (args.html, ".html")):
            if path:
                require(path.suffix.lower() == suffix and not path.is_symlink() and not path.exists()
                        and path.parent.is_dir(), f"Choose a new {suffix} file in an existing directory")
        model = load(args.model)
        inputs = {s: read_suite(getattr(args, s), model["product"]) for s in analysis.STAGES}
        if args.command == "sequence":
            data = sequence.analyze(model, depth=args.length, **inputs)
            view = sequence_report
        else:
            data = analysis.analyze(model, strength=args.strength, depth=args.depth, **inputs)
            view = report
        html = view.render(data) if args.html else None
        if args.out:
            save(args.out, data)
        if args.html:
            new_file(args.html, html)
        print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else "\n".join(view.lines(data)))
        return 0 if data["status"] == "COVERED" else 3
    except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError, RecursionError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
