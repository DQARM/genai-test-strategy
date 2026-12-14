#!/usr/bin/env python3
"""Offline test-suite optimization. Never modifies project scope or starts a run."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import mutate as mut
    from .optimization import experiment as exp
    from .optimization.solver import FORMAT, identifiers, solve
else:
    import mutate as mut
    from optimization import experiment as exp
    from optimization.solver import FORMAT, identifiers, solve


def from_selection(data):
    """Read only the explicit design scope and risk links in a schema 1 export."""
    mut.require(data["kind"] == "execution-selection-proposal"
                and type(data["schema_version"]) is int and data["schema_version"] == 1,
                "Expected a schema 1 select-cases export")
    mut.require(isinstance(data["cases"], list) and mut.nonempty(data["artifact_digest"]),
                "Missing selection provenance")
    risks = identifiers(data["uncovered_selected_risk_ids"], "uncovered risk IDs")
    cases = []
    for row in data["cases"]:
        links = identifiers(row["risk_ids"], "risk links")
        risks.update(links)
        mut.require(type(row["in_design_scope"]) is bool and isinstance(row["blockers"], list)
                    and row["status"] in ("ready", "draft", "blocked", "retired"), "Invalid case state")
        ready = row["status"] == "ready" and row["in_design_scope"] and not row["blockers"]
        note = {field: row.get(field) for field in ("status", "in_design_scope", "blockers", "priority",
                                                    "unranked_risk_ids", "reasons")}
        cases.append(dict(id=row["case_id"], covers=sorted(links), minutes=row["estimated_minutes"],
                          available=ready, required=ready and not links, note=json.dumps(note, ensure_ascii=False)))
    return {"format": FORMAT, "cases": cases, "targets": [dict(id=t, kind="risk") for t in sorted(risks)]}


def propose(args):
    estimated = args.minutes
    details = {}
    if args.selection:
        source = mut.load(args.selection)
        pool = from_selection(source)
        if estimated is None:
            estimated = source["criteria"]["budget_minutes"]
        details = {key: source[key] for key in (
            "artifact_digest", "execution_profile_sha256", "criteria", "unresolved_reference_ids",
            "unmapped_changed_ids", "excluded", "warnings")}
        details["selection_sha256"] = mut.digest(source)
        details["scope"] = "僅依快照的風險連結選案。未查核時效、優先序、斷言或缺陷檢出。"
    elif args.pool:
        pool = mut.load(args.pool)
        details["scope"] = "外部資料的覆蓋聲明與時間估計，未核實執行或判準。"
    else:
        published = exp.published()
        pool = exp.build(published, args.conditions)
        details = {"design": published["suite_sha256"],
                   "scope": "第一批合成案例的已知突變。分鐘是合成估計，輸入類型不代表實測檢出。"}
    result = solve(pool, max_cases=args.max_cases, minutes=estimated, compact=args.compact,
                   keep=args.keep, protect=args.protect)
    result["source"] = details
    return result


def lines(data):
    if "plans" in data:
        for row in data["plans"]:
            extra = "  新突變 " + mut.ratio(row["holdout"]) if "holdout" in row else "  新突變 NOT_RUN"
            yield (f"{row['name']}  {len(row['selected'])} 案  {row['minutes']} 分鐘  "
                   f"已知 {mut.ratio(row['known'])}  單一檢出 {row['singletons']}" + extra)
        yield "合成案例估時。新突變只供選案後核對。"
    elif "status" in data:
        yield f"選案 {data['status']} · {data['goal']} · 原有 {data['original_cases']} 案"
        yield data["source"]["scope"]
        for message in data["source"].get("warnings", []):
            yield message
        if data["unavailable"]:
            yield "不可選 " + ", ".join(data["unavailable"])
        if data["selected"] is None:
            yield data["reason"]
        else:
            cost = data["estimated_minutes"]
            yield f"保留 {len(data['selected'])} 案 · 預估 {cost if cost is not None else 'UNKNOWN'} 分鐘"
            yield "目標 " + mut.ratio(data["coverage"]) + " · 僅剩一案 " + str(data["singletons"])
            for kind, r in data["by_kind"].items():
                yield f"{kind} " + mut.ratio(r)
            for title, field in (("選用", "selected"), ("新增缺口", "lost"), ("原無對應", "unmapped")):
                yield title + " " + (", ".join(data[field]) or "—")
            for entry in data["cases"]:
                if entry["sole_targets"]:
                    yield entry["id"] + " 唯一支援 " + ", ".join(entry["sole_targets"])
        yield "僅供安排本輪執行，省略案例仍屬原範圍。不得據此刪案或核准放行。"
    else:
        yield json.dumps(data, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_subparsers(dest="cmd", required=True)
    plan = group.add_parser("plan", help="Suggest a subset. Default: minimum cases for published coverage.")
    inputs = plan.add_mutually_exclusive_group()
    inputs.add_argument("--pool", type=Path, help="suite-pool-v1 JSON")
    inputs.add_argument("--selection", type=Path, help="Read a select-cases export, risk links only")
    inputs.add_argument("--conditions", action="store_true", help="Also preserve synthetic input diversity")
    plan.add_argument("--max-cases", type=int)
    plan.add_argument("--minutes", type=float, help="Maximum summed estimate in minutes")
    plan.add_argument("--compact", action="store_true", help="Prefer fewer cases over additional witnesses")
    plan.add_argument("--keep", action="append", default=[], metavar="CASE")
    plan.add_argument("--protect", action="append", default=[], metavar="TARGET")
    freeze = group.add_parser("freeze", help="Freeze benchmark recommendations before evaluation")
    audit = group.add_parser("assess", help="Evaluate a frozen comparison with separate data-only observations")
    audit.add_argument("frozen", type=Path)
    audit.add_argument("observations", type=Path)
    for cmd in (plan, freeze, audit):
        cmd.add_argument("--json", action="store_true")
        cmd.add_argument("--out", type=Path, help="Write a new JSON file")
        cmd.add_argument("--html", type=Path, help="Write a new offline report")
    group.add_parser("check-suite", help="Reconstruct published plans only")
    args = parser.parse_args()
    try:
        if args.cmd == "check-suite":
            fixed = exp.benchmark()
            sample = mut.load(Path(__file__).resolve().parent / "optimization/example.json")
            result = solve(sample)
            mut.require(result["status"] == "OPTIMAL", "Invalid example")
            print(json.dumps(dict(valid=True, strategies=len(fixed["plans"]), sha256=fixed["sha256"])))
            return 0
        for path, suffix in ((args.out, ".json"), (args.html, ".html")):
            if path is not None:
                mut.require(path.suffix.lower() == suffix and not path.is_symlink() and not path.exists()
                            and path.parent.is_dir(), f"Choose a new {suffix} file in an existing directory")
        if args.cmd == "plan":
            data = propose(args)
        elif args.cmd == "freeze":
            data = exp.benchmark()
        else:
            data = exp.assess(mut.load(args.frozen), mut.load(args.observations))
        if args.html:
            if __package__:
                from .optimization.report import render
            else:
                from optimization.report import render
            mut.new_file(args.html, render(data))
        if args.out:
            mut.save(args.out, data)
        print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else "\n".join(lines(data)))
        return 0 if data.get("status", "OPTIMAL") == "OPTIMAL" else 3
    except (ValueError, TypeError, KeyError, OSError, AttributeError, RecursionError, OverflowError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
