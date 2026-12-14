#!/usr/bin/env python3
"""Offline reviewer calibration. Only a separate evaluator can judge meaning."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from html import escape
import json
from pathlib import Path
import re
import secrets

if __package__:
    from .evaluate import inside, sha, skill_fingerprint
else:
    from evaluate import inside, sha, skill_fingerprint


BANK = Path(__file__).resolve().parent / "calibration"
FORMAT = "review-calibration-v1"
DECISIONS = {"issue", "clear", "uncertain", "unassessed"}
EXTRAS = ("valid", "false_alarm", "pending")
SCORED = ("TP", "FN", "FP", "TN")
EXCLUDED = ("NOT_RUN", "INCOMPLETE", "UNASSESSABLE", "CONTAMINATED")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def unique_object(entries):
    result = dict(entries)
    require(len(result) == len(entries), "Duplicate JSON key")
    return result


def load(path):
    data = json.loads(path.read_bytes().decode("utf-8"), object_pairs_hook=unique_object)
    require(isinstance(data, dict), f"Expected object in {path.name}")
    return data


def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def new_file(path, text):
    require(not path.is_symlink(), "Refusing symlink")
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(text)


def save(path, data):
    new_file(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def catalog():
    suite = load(BANK / "cases.json")
    key = load(BANK / "key.json")
    require(type(suite["version"]) is int and suite["version"] == 1, "Unknown suite")
    require(nonempty(suite["instruction"]) and nonempty(suite["common"]), "Missing prompt")
    require(isinstance(suite["cases"], list) and suite["cases"], "Empty suite")
    ids = set()
    for item in suite["cases"]:
        cid = item["id"]
        require(re.fullmatch(r"TC-[0-9]+", cid) and cid not in ids, "Invalid or duplicate case")
        ids.add(cid)
        require(all(nonempty(item[k]) for k in ("rule", "steps", "title")), cid + " missing input")
        variants = item["variants"]
        require(isinstance(variants, dict) and set(variants) == {"a", "b"}
                and all(map(nonempty, variants.values()))
                and variants["a"].strip() != variants["b"].strip(), cid + " needs two different variants")
        answer = key[cid]
        require(answer["defect"] in variants
                and all(nonempty(answer[k]) for k in ("category", "criterion", "control")),
                cid + " invalid key")
    require(ids == set(key), "Unmatched answer key")
    return suite, key


def layout(suite, seed):
    """Reproducible blind packets. Never send both variants of a case to one reviewer."""
    def order(value):
        return digest([seed, value])

    require(nonempty(seed), "Empty seed")
    items = sorted(suite["cases"], key=lambda row: order(row["id"]))
    batches = []
    for offset in range(0, len(items), 4):
        group = items[offset:offset + 4]
        for side in (0, 1):
            packet = {}
            for item in sorted(group, key=lambda row: order([side, row["id"]])):
                cid = item["id"]
                variant = "ab"[side ^ (int(order(["variant", cid]), 16) % 2)]
                packet[cid] = variant
            batches.append(packet)
    return {f"P{i:02d}": p for i, p in enumerate(sorted(batches, key=order), 1)}


def prompt(suite, packet):
    by_id = {item["id"]: item for item in suite["cases"]}
    parts = [suite["instruction"], suite["common"]]
    for cid, variant in packet.items():
        item = by_id[cid]
        parts.append(f'{cid} {item["title"]}\n核定規則　{item["rule"]}\n'
                     f'案例步驟　{item["steps"]}{item["variants"][variant]}')
    return "\n\n".join(parts) + "\n"


def stage(out, review, model, settings, seed):
    suite, key = catalog()
    packets = layout(suite, seed)
    review = review.resolve()
    require(nonempty(model) and nonempty(settings), "Record model and settings, or UNKNOWN")
    require(not out.is_symlink() and not out.exists(), "Use a fresh run directory")
    for protected in (review, Path(__file__).resolve().parents[1]):
        require(not out.resolve().is_relative_to(protected), "Use output outside the repository and skill")
    files = skill_fingerprint(review)["files"]
    run = dict(format=FORMAT, run_id=secrets.token_hex(16), seed=seed, model=model, settings=settings,
               created_at=datetime.now(timezone.utc).isoformat(), review_files=files,
               bank_sha256=digest([suite, key]), inputs={})
    out.mkdir(parents=True)
    for sub in ("tasks", "responses", "grading"):
        (out / sub).mkdir()
    for pid, packet in packets.items():
        task = out / "tasks" / pid / "task.txt"
        task.parent.mkdir()
        new_file(task, prompt(suite, packet))
        run["inputs"][pid] = sha(task)
    save(out / "run.json", run)
    return {"root": str(out.resolve()), "run_id": run["run_id"], "packets": list(packets)}


def validate(root):
    suite, key = catalog()
    run = load(inside(root, "run.json"))
    require(run["format"] == FORMAT and run["bank_sha256"] == digest([suite, key]),
            "Mismatched calibration version, inputs or key")
    require(re.fullmatch("[0-9a-f]{32}", run["run_id"]) and
            all(nonempty(run[f]) for f in ("model", "settings", "created_at")), "Invalid metadata")
    files = run["review_files"]
    require(isinstance(files, dict) and "SKILL.md" in files and
            all(re.fullmatch("[0-9a-f]{64}", value) for value in files.values()), "Bad review metadata")
    packets = layout(suite, run["seed"])
    require(set(run["inputs"]) == set(packets), "Packet set changed")
    for area, names in (("tasks", set(packets)), ("responses", {p + ".md" for p in packets}),
                        ("grading", {p + ".json" for p in packets})):
        folder = inside(root, area)
        require(folder.is_dir() and {p.name for p in folder.iterdir()} <= names, "Unexpected files in " + area)
    for pid, packet in packets.items():
        folder = inside(root, f"tasks/{pid}")
        task = inside(folder, "task.txt")
        require(list(folder.iterdir()) == [task] and task.read_bytes() == prompt(suite, packet).encode()
                and sha(task) == run["inputs"][pid], pid + " altered or extra reviewer input")
    return run, packets, key


def prepare(root, grader):
    """Bind new grading forms to complete response bytes. Never refresh an existing binding."""
    require(nonempty(grader), "Missing grader")
    run, packets, _ = validate(root)
    prepared = []
    for pid, packet in packets.items():
        form = inside(root, f"grading/{pid}.json")
        response = inside(root, f"responses/{pid}.md")
        if form.exists() or not response.exists():
            continue
        raw = response.read_bytes()
        if not raw.decode("utf-8").strip():
            continue
        checks = {cid: {"decision": "unassessed", "evidence": "", "reason": "", "extras": []}
                  for cid in packet}
        save(form, dict(packet=pid, run_sha256=digest(run), response_sha256=hashlib.sha256(raw).hexdigest(),
                        grader=grader, session=None, contamination=None, checks=checks))
        prepared.append(pid)
    return {"prepared": prepared}


def rate(n, d):
    return {"numerator": n, "denominator": d, "percent": round(100 * n / d, 2) if d else None}


def measures(rows):
    totals = Counter(row["result"] for row in rows)
    tp, fn, fp, tn = (totals[k] for k in SCORED)
    # A correct control for one target can still have a different, valid weakness.
    controls = [r for r in rows if r["result"] in ("FP", "TN")]
    affected = sum(any(x["status"] == "valid" for x in r["extras"]) for r in controls)
    extras = Counter(x["status"] for r in rows if r["result"] in SCORED + ("UNASSESSABLE",)
                     for x in r["extras"])
    pairs = {}
    for row in rows:
        pairs.setdefault(row["id"], {})[row["kind"]] = row["result"]
    complete = [pair for pair in pairs.values() if len(pair) == 2 and all(v in SCORED for v in pair.values())]
    hits = sum(p["defect"] == "TP" and p["control"] == "TN" for p in complete)
    return {
        "planned": len(rows), "counts": {k: totals[k] for k in SCORED + EXCLUDED},
        "evaluated": rate(tp + fn + fp + tn, len(rows)),
        "detection": rate(tp, tp + fn), "miss": rate(fn, tp + fn),
        "false_alarm": rate(fp, fp + tn), "specificity": rate(tn, fp + tn),
        "precision": rate(tp, tp + fp), "pair_coverage": rate(len(complete), len(pairs)),
        "discrimination": rate(hits, len(complete)),
        "controls_with_other_issues": rate(affected, len(controls)),
        "extra_findings": {k: extras[k] for k in EXTRAS},
    }


def require_quote(item, text, label):
    quote = item["evidence"]
    require(nonempty(quote) and quote in text and nonempty(item["reason"]),
            label + " requires a verbatim excerpt and a reason")


def judge(form, cid, kind, text):
    item = form["checks"][cid]
    require(set(item) == {"decision", "reason", "evidence", "extras"}, cid + " invalid check")
    decision = item["decision"]
    require(decision in DECISIONS and isinstance(item["extras"], list), cid + " invalid decision")
    if decision == "unassessed":
        require(not item["extras"], cid + " finish the assessment before recording extra findings")
        return "INCOMPLETE"
    require_quote(item, text, cid)
    seen = set()
    for extra in item["extras"]:
        require(set(extra) == {"status", "evidence", "reason"} and extra["status"] in EXTRAS,
                cid + " invalid extra finding")
        require_quote(extra, text, cid)
        require(extra["evidence"] not in seen, cid + " repeated extra finding")
        seen.add(extra["evidence"])
    if form["contamination"]:
        return "CONTAMINATED"
    if decision == "uncertain":
        return "UNASSESSABLE"
    if kind == "defect":
        return "TP" if decision == "issue" else "FN"
    return "FP" if decision == "issue" else "TN"


def grade_packet(root, run, pid, packet, key):
    response = inside(root, f"responses/{pid}.md")
    grading = inside(root, f"grading/{pid}.json")
    raw = response.read_bytes() if response.exists() else b""
    text = raw.decode("utf-8")
    info = {"packet": pid, "response_sha256": hashlib.sha256(raw).hexdigest() if text.strip() else None}
    state = "INCOMPLETE" if text.strip() else "NOT_RUN"
    form = None
    if grading.exists():
        form = load(grading)
        require(form["contamination"] is None or type(form["contamination"]) is bool,
                pid + " invalid contamination flag")
        require(text.strip() and form["packet"] == pid and form["run_sha256"] == digest(run)
                and form["response_sha256"] == info["response_sha256"], pid + " stale or misbound grade")
        require(isinstance(form["checks"], dict) and set(form["checks"]) == set(packet),
                pid + " incorrect target set")
        info.update(grader=form["grader"], session=form["session"], contamination=form["contamination"],
                    grade_sha256=sha(grading))
        assessed = any(x["decision"] != "unassessed" for x in form["checks"].values())
        if assessed:
            require(nonempty(form["grader"]) and nonempty(form["session"]) and
                    type(form["contamination"]) is bool, pid + " missing grader, independent session or contamination")
        if form["contamination"] is True:
            state = "CONTAMINATED"
    rows = []
    for cid, variant in packet.items():
        answer = key[cid]
        kind = "defect" if answer["defect"] == variant else "control"
        row = dict(id=cid, category=answer["category"], kind=kind, packet=pid, result=state,
                   criterion=answer["criterion" if kind == "defect" else "control"],
                   decision=None, reason="", evidence="", extras=[])
        if form is not None:
            result = judge(form, cid, kind, text)
            row.update(form["checks"][cid], result=state if state == "CONTAMINATED" else result)
        rows.append(row)
    return info, rows


def score(root):
    run, packets, key = validate(root)
    rows, records, sessions = [], [], set()
    for pid, packet in packets.items():
        info, items = grade_packet(root, run, pid, packet, key)
        session = info.get("session")
        if session is not None:
            require(nonempty(session) and session.strip() not in sessions, "Session reused within run")
            sessions.add(session.strip())
        records.append(info)
        rows.extend(items)
    summary = measures(rows)
    excluded = summary["counts"]
    status = ("NOT_RUN" if excluded["NOT_RUN"] == len(rows) else
              "PARTIAL" if any(excluded[k] for k in EXCLUDED) or summary["extra_findings"]["pending"] else
              "COMPLETE")
    categories = sorted({r["category"] for r in rows})
    return {"status": status, "run": run, "packets": records, "summary": summary,
            "categories": {k: measures([r for r in rows if r["category"] == k]) for k in categories},
            "rows": rows}


def compare(first, second):
    """Compare identical reviewed inputs by opportunity. Do not turn nonresponses into agreements."""
    before, after = score(first), score(second)
    a, b = before["run"], after["run"]
    require(a["run_id"] != b["run_id"], "Cannot compare a run with itself")
    require(all(a[k] == b[k] for k in ("bank_sha256", "inputs", "review_files")),
            "Require identical packets, answer key and review instructions")
    def sessions(report):
        return {p["session"].strip() for p in report["packets"] if p.get("session")}

    require(not sessions(before) & sessions(after), "Session reused between runs")
    same_responses = [l["packet"] for l, r in zip(before["packets"], after["packets"])
                      if l["response_sha256"] and l["response_sha256"] == r["response_sha256"]]
    rows = []
    # Packet layout, variant and case order have been reconstructed from the frozen suite.
    for left, right in zip(before["rows"], after["rows"], strict=True):
        start, end = left["result"], right["result"]
        require((left["id"], left["kind"]) == (right["id"], right["kind"]), "Mismatched opportunities")
        if start not in SCORED or end not in SCORED:
            change = "EXCLUDED"
        elif start == end:
            change = "BOTH_CORRECT" if start in ("TP", "TN") else "BOTH_WRONG"
        else:
            change = "GAIN" if end in ("TP", "TN") else "LOSS"
        rows.append(dict(id=left["id"], kind=left["kind"], category=left["category"], packet=left["packet"],
                         before=start, after=end, change=change))
    counts = Counter(r["change"] for r in rows)
    matched = len(rows) - counts["EXCLUDED"]
    same = counts["BOTH_CORRECT"] + counts["BOTH_WRONG"]
    labels = ("BOTH_CORRECT", "BOTH_WRONG", "GAIN", "LOSS", "EXCLUDED")
    mode = "UNKNOWN"
    if all(obj[k].strip().upper() != "UNKNOWN" for obj in (a, b) for k in ("model", "settings")):
        mode = ("CROSS_MODEL" if a["model"] != b["model"] else
                "SETTINGS_CHANGE" if a["settings"] != b["settings"] else "REPEAT")
    return {"status": "COMPLETE" if before["status"] == after["status"] == "COMPLETE" else "PARTIAL",
            "mode": mode, "identical_responses": same_responses, "agreement": rate(same, matched),
            "matched": rate(matched, len(rows)), "changes": {k: counts[k] for k in labels},
            "before": before, "after": after, "rows": rows}


LABELS = {"evaluated": "可計分項目", "detection": "缺陷檢出率", "miss": "漏報率",
          "false_alarm": "對照誤報率", "specificity": "正確排除率", "precision": "目標精確率",
          "discrimination": "成對辨識率", "pair_coverage": "可計分的配對",
          "controls_with_other_issues": "對照另有有效發現"}
NOTE = "僅依評分者判定計算。請一併查看分母、排除項目及額外發現。重複題目不增加樣本數，結果不能推估產品缺陷率。"


def ratio_text(value):
    pct = "UNKNOWN" if value["percent"] is None else f'{value["percent"]:g}%'
    return f'{value["numerator"]}/{value["denominator"]} · {pct}'


def lines(report):
    yield "審查校準 " + report["status"]
    if "mode" in report:
        yield f'{report["mode"]}  一致率 {ratio_text(report["agreement"])}  可比較 {ratio_text(report["matched"])}'
        yield "  ".join(f"{k} {v}" for k, v in report["changes"].items())
        if report["identical_responses"]:
            yield "兩輪答覆逐位元組相同，請確認獨立執行 " + ", ".join(report["identical_responses"])
        yield from lines(report["before"])
        yield from lines(report["after"])
        return
    yield report["run"]["model"] + "  " + report["run"]["run_id"]
    metrics = report["summary"]
    yield "  ".join(f"{k} {v}" for k, v in metrics["counts"].items())
    for key, label in LABELS.items():
        yield label + "  " + ratio_text(metrics[key])
    yield "額外發現  " + "  ".join(f"{k} {v}" for k, v in metrics["extra_findings"].items())


def html_report(report):
    """No raw project text is interpolated into executable content."""
    def e(v):
        return escape(str(v), quote=True)

    parts = ["""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>審查能力校準</title><style>
*{box-sizing:border-box}body{margin:0 auto;padding:20px;max-width:1150px;background:#f1f4f7;color:#163348;
font:15px/1.6 "Segoe UI","DejaVu Sans","Noto Sans CJK TC","Microsoft JhengHei",sans-serif;overflow-wrap:anywhere}
header,section,nav{background:white;border-radius:12px;padding:20px;margin:0 0 14px;border:1px solid #dae3e8}
header{background:#103349;color:white;border-top:5px solid #49c7b8}h1,h2,p{margin:0 0 10px}h1{font-size:26px}h2{font-size:19px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(186px,1fr));gap:9px}
.tile{padding:10px 14px;background:#edf4f8;border-radius:8px;border-left:3px solid #177879}
strong{display:block;font-size:19px}.alert{color:#923916}article{border-top:1px solid #cbd8e2;padding:12px 0}
button,select{font:inherit;max-width:100%;padding:6px 12px;border-radius:6px;border:1px solid #79909d}
button{color:white;background:#135a6e;cursor:pointer}summary{cursor:pointer;color:#075864}
table{border-collapse:collapse;width:100%}th,td{padding:7px;text-align:left;border-bottom:1px solid #dae2e6}
.scroll{overflow:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}
@media(max-width:500px){body{padding:8px}section,nav,header{padding:13px}}
</style><header><h1>審查能力校準 · Review Calibration</h1>""", e(report["status"]), "<p>", NOTE, "</p></header>"]
    compared = "mode" in report
    trials = [report["before"], report["after"]] if compared else [report]
    if compared:
        parts.append(f'<section id="comparison"><h2>{e(report["mode"])} · 一致率 {ratio_text(report["agreement"])}</h2>'
                     f'<p>可比較 {ratio_text(report["matched"])}　一致率只比對預設目標。兩輪都錯也計入一致，額外發現請另查。</p>')
        parts.extend(f"<b>{e(k)}</b> {v}　" for k, v in report["changes"].items())
        if report["identical_responses"]:
            parts.append('<p class="alert">兩輪答覆完全相同，請核對獨立性 ' + e(", ".join(report["identical_responses"])) + "</p>")
        parts.append("</section>")
    for trial in trials:
        run, m = trial["run"], trial["summary"]
        parts.append(f'<section class="trial"><h2>{e(run["model"])} · {trial["status"]}</h2>'
                     f'<p>{e(run["run_id"])}　{e(run["settings"])}</p><div class="grid">')
        for key, label in LABELS.items():
            parts.append(f'<div class="tile" data-metric="{key}">{label}<strong>{ratio_text(m[key])}</strong></div>')
        parts.append("</div><p>" + "　".join(f"{k} {v}" for k, v in m["counts"].items()) + "</p>")
        parts.append("<p>額外發現　" + "　".join(f"{k} {v}" for k, v in m["extra_findings"].items()) + "</p>")
        parts.append('<details><summary>依類別檢視</summary><div class="scroll"><table><thead><tr><th>類別</th>'
                     '<th>檢出率</th><th>漏報率</th><th>誤報率</th><th>成對辨識率</th></tr></thead><tbody>')
        for category, values in trial["categories"].items():
            parts.append(f"<tr><td>{e(category)}</td>" + "".join(f"<td>{ratio_text(values[k])}</td>"
                         for k in ("detection", "miss", "false_alarm", "discrimination")) + "</tr>")
        parts.append("</tbody></table></div></details></section>")
    parts.append('<nav><label>判定 <select id="filter"><option value="">全部</option>')
    for value in (report["changes"] if compared else SCORED + EXCLUDED):
        parts.append(f'<option value="{value}">{value}</option>')
    parts.append('</select></label> <button id="reset">清除篩選</button> <output aria-live="polite"></output></nav>'
                 '<section><h2>逐案核對</h2><p>TP 檢出　FN 漏報　FP 誤報　TN 正確排除。展開明細核對評分引文及理由。</p>')
    for i, row in enumerate(report["rows"]):
        status = row["change" if compared else "result"]
        label = (f'{row["before"]} → {row["after"]} · ' if compared else "") + status
        kind = "缺陷" if row["kind"] == "defect" else "對照"
        style = "alert" if status not in ("BOTH_CORRECT", "TP", "TN") else ""
        has_extras = any(trial["rows"][i]["extras"] for trial in trials)
        flag = " · 另有發現" if has_extras else ""
        parts.append(f'<article data-status="{status}"><b class="{style}">{e(row["id"])} · {kind} · '
                     f'{e(row["category"])} · {label}{flag}</b><details><summary>依據與審查原文摘錄</summary>')
        for trial in trials:
            item = trial["rows"][i]
            parts.append("<pre>" + e(json.dumps(item, ensure_ascii=False, indent=2)) + "</pre>")
        parts.append("</details></article>")
    parts.append("""</section><script>
const pick=document.querySelector('#filter'), rows=[...document.querySelectorAll('article')];
function refresh(){
  for(const r of rows) r.hidden=!!pick.value && r.dataset.status!==pick.value;
  document.querySelector('output').textContent=rows.filter(r=>!r.hidden).length+' / '+rows.length;
}
pick.onchange=refresh;
document.querySelector('#reset').onclick=()=>{pick.value='';refresh()};
refresh();
</script></html>""")
    return "".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("check-suite", help="Check the paired inputs and evaluator key")
    p = commands.add_parser("stage", help="Create a new isolated batch")
    p.add_argument("--review", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--settings", default="UNKNOWN")
    p.add_argument("--seed", default="sample-0", help="Use the same seed across comparable batches")
    p = commands.add_parser("prepare", help="Make hash-bound blank grades after review")
    p.add_argument("run", type=Path)
    p.add_argument("--grader", required=True)
    for name in ("score", "compare"):
        p = commands.add_parser(name, help="Report evaluator judgments without setting a pass threshold")
        p.add_argument("run", type=Path)
        if name == "compare":
            p.add_argument("second", type=Path)
        p.add_argument("--json", action="store_true")
        p.add_argument("--html", type=Path, help="Create a new offline evaluator report")
    args = parser.parse_args()
    try:
        if args.cmd == "check-suite":
            _, key = catalog()
            data = {"pairs": len(key), "targets": 2 * len(key), "valid": True}
        elif args.cmd == "stage":
            data = stage(args.out, args.review, args.model, args.settings, args.seed)
        elif args.cmd == "prepare":
            data = prepare(args.run.resolve(), args.grader)
        else:
            data = (score(args.run.resolve()) if args.cmd == "score"
                    else compare(args.run.resolve(), args.second.resolve()))
            if args.html:
                require(args.html.suffix.lower() in (".html", ".htm"), "Use a new HTML file")
                for run in (args.run, getattr(args, "second", args.run)):
                    for area in ("tasks", "responses", "grading"):
                        require(not args.html.resolve().is_relative_to(run.resolve() / area),
                                "Do not write reports into evidence directories")
                new_file(args.html, html_report(data))
            print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else "\n".join(lines(data)) + "\n" + NOTE)
            return 0 if data["status"] == "COMPLETE" else 3
        print(json.dumps(data, ensure_ascii=False))
        return 0
    except (ValueError, KeyError, OSError, TypeError, AttributeError) as error:
        parser.exit(2, "Error: " + str(error) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
