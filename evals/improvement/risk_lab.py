"""Re-evaluate real or synthetic drafts on the four bounded products, without altering the trial."""
from collections import defaultdict
import json
from . import risk, trial as t
from .repair import coverage_table
from .trial import m

FORMAT = "risk-lab-v1"


def load_draft(args, plan, challenge, exclusions):
    name = plan["product"]
    m.require(name in t.PRODUCTS, "Unknown product")
    if args.trial:
        m.require(args.frozen and args.task and not args.answer, "Provide --trial, --frozen and --task together")
        frozen = m.load(args.frozen)
        result = t.assess(args.trial.absolute(), frozen, challenge, exclusions)
        found = [a for a in result["answers"] if a["key"] == args.task and a["product"] == name]
        m.require(found and found[0]["status"] == "VALID", "Not a valid frozen task for this product")
        task = found[0]
        return {"product": name, "cases": task["cases"]}, dict(task=task["key"], origin=task["exposure"],
            response_sha256=task["response_sha256"], frozen=result["frozen"], lock=result["lock"])
    m.require(not (args.frozen or args.task or args.challenge or args.exclude),
              "Only a bound frozen trial may open a held-out challenge")
    if args.answer:
        return m.load(args.answer), dict(origin="unverified", response_sha256=m.sha(args.answer))
    sample = m.unpack(m.load(m.BANK / "short.json"))[name]
    return {"product": name, "cases": sample}, dict(origin="published-example")


def assess(plan, answer, provenance, cap=None, minutes=None, challenge=None):
    m.require(plan["format"] == FORMAT and plan.keys() <= {
        "format", "scope", "product", "targets", "max_cases", "minutes"
    } and risk.meaningful(plan["scope"]), "Invalid lab policy")
    name = plan["product"]
    m.require(name in t.PRODUCTS and name == answer["product"], "Wrong product")
    product = m.PRODUCTS[name]
    prescribed = risk.policy(plan["targets"], sorter=name == "sorter")
    cap, minutes = risk.limits(plan, cap, minutes)
    draft = m.unpack({"suites": [answer]})[name]
    m.require(draft and len({m.digest(c["input"]) for c in draft}) == len(draft),
              "Empty or duplicate proposed inputs")
    m.verify_original(name, product, draft)
    for c in draft:
        m.require(m.digest(c["expect"]) == m.digest(product.reference(c["input"])),
                  "Invalid normal control or incomplete assertions " + c["id"])
    seed = t.baseline()[name]["cases"]
    domain, hits, positions = coverage_table(name, challenge)
    original = {positions[m.digest(c["input"])]: "OLD/" + c["id"] for c in seed}
    proposed = {positions[m.digest(c["input"])]: original.get(positions[m.digest(c["input"])],
                                                           "NEW/" + c["id"]) for c in draft}
    changed = set(original) | set(proposed)
    # Never drop a detection because it was absent in one of the two suites.
    protect = set().union(*(hits[i] for i in changed))
    targets = dict(prescribed)
    for key in sorted(protect):
        m.require(key not in targets, "Policy ID collides with mutation")
        targets[key] = dict(id=key, kind="mutation", basis=product.changes.get(key, "已揭題的保留觀察"))
    # Equivalent support signatures need at most max(minimum) representatives.
    # Costs are serial estimates. There are no prerequisites in these products.
    limit = max(v.get("minimum", 1) for v in targets.values())
    buckets, candidates, coverage = defaultdict(list), {}, {}
    for i, x in enumerate(domain):
        row = dict(id=original.get(i) or proposed.get(i) or f"ALT/{i:05d}",
                   input=x, expect=product.reference(x), minutes=2 + len(x.get("actions", x.get("scans", []))))
        matched, bad = risk.classify(row, prescribed)
        m.require(not bad, "Protection rule contradicts normal product behavior")
        detected = sorted(set(matched) | (hits[i] & protect))
        if i not in changed and not detected:
            continue
        if i not in changed:
            buckets[tuple(detected)].append((row["minutes"], i))
        candidates[i], coverage[i] = row, detected
    retained = set(changed)
    for choices in buckets.values():
        retained.update(i for _, i in sorted(choices)[:limit])
    pool = {candidates[i]["id"]: candidates[i] for i in sorted(retained)}
    supports = {candidates[i]["id"]: coverage[i] for i in sorted(retained)}
    source = dict(mode="EXPLORATORY" if challenge else "PUBLIC_LAB", product=name, scope=plan["scope"],
                  domain=len(domain), representatives=len(retained), policy_sha256=m.digest(plan),
                  source_sha256=m.digest(answer), original_sha256=m.digest(seed), **provenance)
    result = risk.compare(pool, targets, supports, {}, list(original.values()), list(proposed.values()),
                          cap, minutes, source)
    result["draft_slots"] = {c["id"]: proposed[positions[m.digest(c["input"])]] for c in draft}
    live = {r["id"] for r in t.baseline()[name]["rows"] if r["status"] != "EQUIVALENT"}
    extra = {row["id"] for row in challenge["rows"] if row["product"] == name} if challenge else set()
    bucket = {candidates[i]["id"]: hits[i] for i in retained}
    result["detection"] = {}
    for pool_name, keys in (("public", live), ("opened", extra)):
        if not keys:
            continue
        series = {}
        for field in ("original", "proposed", "recommendation"):
            suite = result[field]
            if suite is not None:
                found = keys & set().union(*(bucket[cid] for cid in suite["ids"]))
                series[field] = dict(score=m.rate(len(found), len(keys)), missed=sorted(keys - found))
        result["detection"][pool_name] = series
    return result


def brief(plan):
    """An independent design session needs the specified protections, never our scoring data."""
    name = plan["product"]
    m.require(plan["format"] == FORMAT and name in t.PRODUCTS and risk.meaningful(plan["scope"])
              and plan.keys() <= {"format", "scope", "product", "targets", "max_cases", "minutes"},
              "Expected lab policy")
    risk.policy(plan["targets"], sorter=name == "sorter")
    risk.limits(plan, None, None)
    seed = {"product": name, "cases": t.baseline()[name]["cases"]}
    spec = (m.BANK / "briefs" / (name + ".txt")).read_text(encoding="utf-8").strip()
    return (
        "請改善以下黑箱案例。只使用本頁規格、原案與指定保護條件，勿搜尋、執行、查實作或訪談。"
        "先保住必要目標與原案能抓到的錯誤，再嘗試辨識其他錯誤。\n\n"
        + spec + "\n\n原案\n" + json.dumps(seed, ensure_ascii=False) + "\n\n"
        "保護條件與預算如下。每個目標至少一案（minimum 另有指定時依該數量）。"
        "同一規則的輸入及斷言須同案滿足，規則之間可擇一。failure 是過去錯誤行為，不是正確預期。"
        "每案估時 2 分鐘，另加每個 scans 或 actions 元素各 1 分鐘。沒有指定的上限不另加限制。\n"
        + json.dumps(plan, ensure_ascii=False) + "\n\n"
        "每案從初態開始，核對最終回覆全部欄位和型別。輸入不可重複。用 TC-01 起的不同編號，"
        "purpose 以繁體中文解釋取捨。若預算不足，不可改判準，保留可驗證的設計供評測者核對缺口。"
        "只交和原案相同結構的 JSON，每案只有 id、purpose、input、expect，不加其他內容。\n")
