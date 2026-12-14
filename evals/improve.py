#!/usr/bin/env python3
"""Compare first attempts to improve fixed-budget synthetic test cases. Offline, no model API."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .calibrate import unique_object
    from .improvement import risk_cmd, trial as t
    from .improvement.repair import suggest
else:
    from calibrate import unique_object
    from improvement import risk_cmd, trial as t
    from improvement.repair import suggest

m = t.m


def demonstration():
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve() / "trial"
        challenge = t.control()
        frozen = t.sample(folder, challenge)
        return t.assess(folder, frozen, challenge, []), challenge


def summary(data):
    if data.get("format") == risk_cmd.risk.RESULT:
        yield from risk_cmd.lines(data)
        return
    if data.get("format") != t.FORMAT:
        yield json.dumps(data, ensure_ascii=False)
        return
    yield (f"{data['status']} · {', '.join(data['exposure'])} · "
           f"每組 {data['cases']} 案 / {data['steps']} 步 · 保留題 {data['holdout_status']}")
    for a in data["answers"]:
        if a["status"] != "VALID":
            yield f"{a['key']} {a['product']} {a['status']} {a.get('reason', '')}"
    for title, key in (("公開", "known"), ("保留", "holdout")):
        if data[key]:
            for k, row in data[key]["results"].items():
                value = row["overall"]
                if not value:
                    yield f"{title} {k} UNKNOWN"
                    continue
                yield (f"{title} {k} {m.ratio(value['score'])} "
                       f"新增 {len(value['gained'])} 退步 {len(value['lost'])}")
    if "repair" in data:
        yield "EXPLORATORY 揭題後的單案替換建議，未計入首次成績。"
        for key, row in data["repair"]["items"].items():
            yield f"{key} {row['status']} {json.dumps(row.get('proposal'), ensure_ascii=False)}"


def execute(args):
    if args.cmd in ("risk", "risk-check"):
        return risk_cmd.execute(args)
    if args.cmd in ("demo", "check-suite"):
        data, challenge = demonstration()
        if args.cmd == "check-suite":
            known = data["known"]["results"]
            lost = data["holdout"]["results"]["feedback-1"]["overall"]["lost"]
            m.require(data["status"] == "COMPLETE" and data["exposure"] == ["synthetic"]
                      and known["review-1"]["overall"] == known["first"]["overall"]
                      and known["feedback-1"]["overall"]["gained"] and lost == ["control-fees"],
                      "Invalid positive or negative control")
            return dict(valid=True, tasks=len(data["answers"]), cases=data["cases"], steps=data["steps"],
                        source="synthetic", public=known["first"]["overall"]["score"], control_losses=lost)
    elif args.cmd == "stage":
        return t.stage(args.out, m.load(args.lock), args.rounds)
    elif args.cmd == "freeze":
        return t.freeze(args.folder.absolute())
    else:
        m.require(bool(args.challenge) == bool(args.exclude), "Provide both --challenge and --exclude")
        challenge = m.load(args.challenge) if args.challenge else None
        exclusions = (json.loads(args.exclude.read_bytes().decode("utf-8"), object_pairs_hook=unique_object)
                      if args.exclude else None)
        if args.cmd == "lock":
            return t.lock(challenge, exclusions)
        data = t.assess(args.folder.absolute(), m.load(args.frozen), challenge, exclusions)
    if args.suggest:
        data["repair"] = suggest(data, challenge)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_subparsers(dest="cmd", required=True)
    lock = group.add_parser("lock", help="Commit to distinct observations before starting")
    stage = group.add_parser("stage", help="Prepare shuffled single-product task files outside the checkout")
    stage.add_argument("--lock", type=Path, required=True)
    stage.add_argument("--out", type=Path, required=True, help="New directory")
    stage.add_argument("--rounds", type=int, default=2)
    freeze = group.add_parser("freeze", help="Seal unedited responses and provenance without opening challenges")
    assess = group.add_parser("assess", help="Score frozen attempts and optionally open held-out observations")
    for command in (freeze, assess):
        command.add_argument("folder", type=Path)
    assess.add_argument("frozen", type=Path)
    for command in (lock, assess):
        command.add_argument("--challenge", type=Path, required=command is lock)
        command.add_argument("--exclude", type=Path, required=command is lock, help="Previous behavior hashes")
    demo = group.add_parser("demo", help="Run a public synthetic example, no AI or private data")
    review = risk_cmd.options(group)
    for command in (demo, assess, review):
        command.add_argument("--json", action="store_true")
        command.add_argument("--html", type=Path, help="New offline report")
    for command in (demo, assess):
        command.add_argument("--suggest", action="store_true", help="Separate post-hoc single-case repair")
    for command in (demo, assess, lock, freeze, review):
        command.add_argument("--out", type=Path, required=command in (lock, freeze), help="New JSON file")
    group.add_parser("check-suite", help="Verify public controls only")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "risk-brief":
            m.require(args.out.suffix.lower() == ".txt", "Use a new .txt file")
            m.new_file(args.out, risk_cmd.risk_lab.brief(m.load(args.policy)))
            print(json.dumps(dict(sha256=m.sha(args.out))))
            return 0
        output = None if args.cmd == "stage" else getattr(args, "out", None)
        page = getattr(args, "html", None)
        for path, suffix in ((output, ".json"), (page, ".html")):
            if path:
                m.require(path.suffix.lower() == suffix and not path.is_symlink() and not path.exists()
                          and path.parent.is_dir(), f"Choose a new {suffix} file in an existing directory")
        data = execute(args)
        if page:
            if args.cmd == "risk":
                render = risk_cmd.render
            elif __package__:
                from .improvement.report import render
            else:
                from improvement.report import render
            m.new_file(page, render(data))
        if output:
            m.save(output, data)
        print(json.dumps(data, ensure_ascii=False, indent=2) if getattr(args, "json", False)
              else "\n".join(summary(data)))
        if args.cmd == "risk":
            return 0 if data["status"] == "PROTECTED" else 3
        return 3 if data.get("status") == "INCOMPLETE" else 0
    except (ValueError, TypeError, KeyError, OSError, AttributeError, RecursionError, OverflowError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
