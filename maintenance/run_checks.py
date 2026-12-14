"""Discover tests and retain per-suite diagnostics even when another suite fails."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import traceback
import unittest

ROOT = Path(__file__).resolve().parents[1]


def suite_check(folder, pattern, log):
    suite = unittest.TestLoader().discover(str(ROOT / folder), pattern=pattern)
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    if not result.testsRun:
        raise ValueError(f"No tests discovered in {folder}")
    return {"status": "FAIL" if not result.wasSuccessful() else ("NOT_RUN" if result.skipped else "PASS"),
            "tests": result.testsRun, "skipped": len(result.skipped), "errors": len(result.errors),
            "failures": len(result.failures)}


def command_check(command, log):
    run = subprocess.run([sys.executable, *command], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    return {"status": "PASS" if run.returncode == 0 else "FAIL", "returncode": run.returncode}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    sys.dont_write_bytecode = True
    tasks = {"scripts": ("scripts", "test_*.py"), "evals": ("evals", "test_*.py"),
             "maintenance": ("maintenance", "test_*.py"),
             "check-suite": ["evals/evaluate.py", "check-suite"],
             "calibration": ["evals/calibrate.py", "check-suite"],
             "mutation": ["evals/mutate.py", "check-suite"],
             "optimization": ["evals/optimize.py", "check-suite"],
             "improvement": ["evals/improve.py", "check-suite"],
             "risk-review": ["evals/improve.py", "risk-check"],
             "risk-calibration": ["evals/risk_calibrate.py", "check-suite"],
             "sequence": ["evals/discover.py", "check-sequence"],
             "discovery": ["evals/discover.py", "check-suite"],
             "repository": ["maintenance/check_repository.py"]}
    if args.browser:
        tasks = {"browser": ("maintenance", "browser_report.py")}
    version = f"{platform.system()} {platform.release()} / Python {platform.python_version()}"
    summary = [f"### {version}", "", "| Check | Status | Tests | Skipped | Seconds |",
               "|---|---|---:|---:|---:|"]
    results = {}
    for name, task in tasks.items():
        start = time.monotonic()
        path = args.output / f"{name}.log"
        print(f"Running {name}", flush=True)
        with path.open("w", encoding="utf-8") as log, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                if isinstance(task, tuple):
                    row = suite_check(*task, log)
                else:
                    row = command_check(task, log)
            except Exception:
                traceback.print_exc(file=log)
                row = {"status": "FAIL"}
        row["seconds"] = round(time.monotonic() - start, 2)
        results[name] = row
        summary.append(f"| {name} | {row['status']} | {row.get('tests', '–')} | "
                       f"{row.get('skipped', '–')} | {row['seconds']} |")
        print(summary[-1], flush=True)
        if row["status"] != "PASS":
            print(path.read_text(encoding="utf-8", errors="replace")[-6000:])
    body = "\n".join(summary) + "\n"
    (args.output / "summary.md").write_text(body, encoding="utf-8")
    (args.output / "results.json").write_text(json.dumps({"environment": version, "checks": results}, indent=2),
                                               encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(body)
    return int(any(r["status"] != "PASS" for r in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
