"""Offline commands for risk review and preparation of isolated lab prompts."""
import json
from pathlib import Path
from . import risk, risk_lab
from .trial import m, unique_object
from .risk_report import render

EXAMPLES = Path(__file__).with_name("examples")


def options(group):
    review = group.add_parser("risk", help="Check a draft and find the minimum protected case budget")
    review.add_argument("policy", type=Path, nargs="?", default=EXAMPLES / "gateway.json")
    review.add_argument("--max-cases", type=int)
    review.add_argument("--minutes", type=float)
    source = review.add_mutually_exclusive_group()
    source.add_argument("--answer", type=Path, help="One synthetic product JSON answer")
    source.add_argument("--trial", type=Path, help="Open a previously frozen improvement trial")
    review.add_argument("--frozen", type=Path)
    review.add_argument("--task", help="One valid task in the frozen trial")
    review.add_argument("--challenge", type=Path)
    review.add_argument("--exclude", type=Path)
    brief = group.add_parser("risk-brief", help="Emit only the brief, original cases and declared lab policy")
    brief.add_argument("policy", type=Path)
    brief.add_argument("--out", type=Path, required=True)
    group.add_parser("risk-check", help="Verify public risk controls, no model call")
    return review


def execute(args):
    if args.cmd == "risk-check":
        gateway = m.load(EXAMPLES / "gateway.json")
        short = risk.evaluate(gateway)
        sufficient = risk.evaluate(gateway, cap=5)
        plan = m.load(EXAMPLES / "fees.json")
        answer = dict(product="fees", cases=m.unpack(m.load(m.BANK / "short.json"))["fees"])
        result = risk_lab.assess(plan, answer, {"origin": "published-example"})
        m.require(short["status"] == "BUDGET_SHORTFALL" and short["budget"]["extra_cases"] == 1
                  and sufficient["status"] == "REPAIR_AVAILABLE"
                  and not sufficient["recommendation"]["flags"]
                  and result["status"] == "REPAIR_AVAILABLE", "Risk controls failed")
        return dict(valid=True, minimum_cases=short["budget"]["minimum_cases"],
                    regressions=short["transitions"]["REGRESSION"], lab=result["source"]["domain"])
    plan = m.load(args.policy)
    if plan["format"] == risk.FORMAT:
        m.require(not (args.answer or args.trial or args.frozen or args.task or args.challenge or args.exclude),
                  "For the reviewed pool use its original and proposed lists")
        return risk.evaluate(plan, args.max_cases, args.minutes)
    m.require(plan["format"] == risk_lab.FORMAT, "Unknown policy format")
    m.require(bool(args.challenge) == bool(args.exclude), "Supply both challenge and exclusions")
    challenge = m.load(args.challenge) if args.challenge else None
    exclusions = (json.loads(args.exclude.read_bytes().decode("utf-8"), object_pairs_hook=unique_object)
                  if args.exclude else None)
    answer, info = risk_lab.load_draft(args, plan, challenge, exclusions)
    return risk_lab.assess(plan, answer, info, args.max_cases, args.minutes, challenge)


def lines(result):
    budget = result["budget"]
    yield f'{result["status"]} · {result["source"]["mode"]} · {result["source"]["scope"]}'
    yield f'原案 {m.ratio(result["original"]["coverage"])}　提案 {m.ratio(result["proposed"]["coverage"])}'
    for field, text in (("minimum_cases", "最少案數"), ("minimum_minutes", "最少分鐘"),
                        ("extra_cases", "保持時間上限時須增加的案數"), ("extra_minutes", "保持案數上限時須增加的分鐘")):
        value = budget[field]
        yield f'{text}　{value if value is not None else "—"}'
    for pool, values in result.get("detection", {}).items():
        yield f'檢出 {pool}　{m.ratio(values["original"]["score"])} → {m.ratio(values["proposed"]["score"])}'
    if result["removed_original"]:
        yield "提案未沿用　" + ", ".join(result["removed_original"])
    for r in result["targets"]:
        if r["state"] != "RETAINED":
            yield f'{r["state"]} {r["id"]} · {r["basis"]} · {r["original"]} → {r["proposed"]}'
    for key in ("unsupported", "blocked_required", "unknown_minutes"):
        if budget[key]:
            yield f'{key} {budget[key]}'
    if result["proposed"]["flags"]:
        yield "提案問題　" + ", ".join(result["proposed"]["flags"])
    if result["recommendation"]:
        yield "供審查　" + " → ".join(result["recommendation"]["ids"])
    yield "只核對案例設計。未執行產品、刪案或核准放行。"
