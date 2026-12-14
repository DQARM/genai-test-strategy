#!/usr/bin/env python3
"""Offline risk discovery calibration. Keep the bank, answers and all scores private."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from .discovery import protocol, calibration, calibration_demo, calibration_report
else:
    from discovery import protocol, calibration, calibration_demo, calibration_report

m = protocol.m


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("check-suite", help="Check public controls only")
    for cmd in ("example", "lock", "prepare"):
        sub = actions.add_parser(cmd, help={"example": "Create a public synthetic bank",
                                           "lock": "Check and commit to a private bank",
                                           "prepare": "Create a blank review for frozen answers"}[cmd])
        sub.add_argument("--out", required=True, type=Path, help="New JSON file")
        if cmd == "lock":
            sub.add_argument("bank", type=Path)
        if cmd == "prepare":
            sub.add_argument("folder", type=Path)
            sub.add_argument("--reviewer", required=True)
    stage = actions.add_parser("stage", help="Create one packet per independent conversation")
    stage.add_argument("--lock", type=Path, required=True)
    stage.add_argument("--mode", choices=list(protocol.ARMS), default="single")
    stage.add_argument("--rounds", type=int, default=1)
    stage.add_argument("--out", type=Path, required=True, help="New directory outside the repository")
    actions.add_parser("freeze", help="Record raw bytes, including missing attempts").add_argument("folder", type=Path)
    for cmd in ("score", "demo"):
        sub = actions.add_parser(cmd, help="0 complete, 3 incomplete or unreviewed, 2 invalid input or I/O")
        if cmd == "score":
            sub.add_argument("folder", type=Path)
            sub.add_argument("--bank", required=True, type=Path)
            sub.add_argument("--review", type=Path)
            sub.add_argument("--lock-sha256", help="Independently retained lock fingerprint")
            sub.add_argument("--frozen-sha256", help="Independently retained freeze fingerprint")
        sub.add_argument("--json", action="store_true")
        sub.add_argument("--out", type=Path, help="New private JSON report")
        sub.add_argument("--html", type=Path, help="New offline HTML report with private evidence")
    return parser, parser.parse_args(argv)


def run(args):
    cmd = args.command
    if cmd == "check-suite":
        return calibration_demo.check_suite()
    if cmd == "stage":
        return protocol.stage(args.out, m.load(args.lock), args.mode, args.rounds)
    if cmd == "freeze":
        return protocol.freeze(args.folder)
    for path, suffix in ((args.out, ".json"), (getattr(args, "html", None), ".html")):
        if path:
            m.require(path.suffix.lower() == suffix and not path.exists() and not path.is_symlink()
                      and path.parent.is_dir(), f"Choose a new {suffix} file in an existing directory")
    if cmd in ("example", "lock", "prepare"):
        if cmd == "example":
            doc = protocol.examples()
        elif cmd == "lock":
            doc = protocol.lock(m.load(args.bank))
        else:
            _, frozen, answers = protocol.read_frozen(args.folder)
            doc = calibration.form(frozen, answers, args.reviewer)
        m.save(args.out, doc)
        return dict(format=doc["format"], sha256=doc.get("sha256", m.digest(doc)))
    if cmd == "demo":
        result = calibration_demo.demo()
    else:
        result = calibration.score(args.folder, m.load(args.bank), m.load(args.review) if args.review else None,
                                   frozen_sha256=args.frozen_sha256, lock_sha256=args.lock_sha256)
    html = calibration_report.render(result) if args.html else None
    if args.out:
        m.save(args.out, result)
    if args.html:
        m.new_file(args.html, html)
    return result


def main(argv=None):
    parser, args = arguments(argv)
    try:
        data = run(args)
        if args.command in ("score", "demo") and not args.json:
            print("\n".join(calibration_report.lines(data)))
        else:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0 if data.get("status", "COMPLETE") == "COMPLETE" else 3
    except (ValueError, TypeError, KeyError, AttributeError, OSError, RecursionError, OverflowError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
