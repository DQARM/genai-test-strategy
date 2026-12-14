"""Exercise the generated file:// report on a disposable synthetic project."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import test_qa_project as fixtures  # noqa: E402

EVIDENCE = "觀測 #1 & 50%.log"
SCRIPT = HERE / "report_checks.js"


def make_report(fixture):
    _, case = fixture.fixture()
    root = fixture.root
    fixture.run_tool("baseline", "--id", "BL-001", "--approval", "qa/approvals/APP-001.json")
    # Change the design after approval. Historical records must still show their own version.
    other = {**case, "id": "TC-002", "title": "中文 & 邊界 <篩選>", "level": "system",
             "purpose": "另一筆離線資料", "status": "draft", "type": "automated"}
    fixtures.put(root / "qa/cases/TC-002.json", other)
    evidence = "qa/evidence/" + EVIDENCE
    (root / evidence).write_text("Synthetic browser observation", encoding="utf-8")
    for status in ("PASS", "FAIL", "BLOCKED", "INCONCLUSIVE", "NOT_RUN"):
        rid = "RUN-" + status
        fixture.run_tool("start-run", "--id", rid, "--case", "TC-001",
                         "--sut-version", "synthetic-1", "--environment", "offline")
        if status != "NOT_RUN":
            observed = fixture.observation(status=status, actual="Synthetic " + status, evidence=[evidence])
            fixture.record_result([observed], run_id=rid, finish=True,
                                  started_at="2026-11-14T10:00:00+08:00",
                                  finished_at="2026-11-14T10:00:03+08:00")
        fixture.run_tool("check-run", "--id", rid)
    invalid = fixtures.get(root / "qa/runs/RUN-PASS.json")
    invalid.update(id="RUN-DAMAGED", environment="")
    invalid["steps"][0]["evidence"][0]["path"] = "qa/evidence/missing.log"
    fixtures.put(root / "qa/runs/RUN-DAMAGED.json", invalid)
    fixture.run_tool("render")
    return root / "qa/report.html"


@contextmanager
def loopback_control():
    """Serve only a fixed control response. Never expose the checkout over HTTP."""
    class Control(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"offline control")

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Control) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/"
        finally:
            server.shutdown()
            worker.join()


def calibration_reports(root):
    """Fake judgments, including a repeatable error and a reversal, exercise the report only."""
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        import calibrate as cal
        from test_calibrate import fixture, REVIEW
    finally:
        sys.path.pop(0)
    cid, other = list(cal.catalog()[1])[:2]
    one = fixture(root / "first", overrides={(cid, "defect"): "clear", (other, "control"): "issue"})
    two = fixture(root / "second", overrides={(cid, "defect"): "clear", (other, "defect"): "clear"})
    cal.stage(root / "empty", REVIEW, "synthetic", "UNKNOWN", "test")
    reports = []
    for label, data in (("單輪", cal.score(one)), ("重複", cal.compare(one, two)),
                        ("未執行", cal.score(root / "empty"))):
        page = root / ("校準 #1 & 50% " + label + ".html")
        cal.new_file(page, cal.html_report(data))
        reports.append((page, data))
    return reports


def mutation_reports(root):
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        import mutate as mut
        from mutation.report import render
    finally:
        sys.path.pop(0)
    design = mut.load(mut.BANK / "first.json")
    invalid = {"suites": [dict(product="fees", cases=[{
        "id": "TC-01", "purpose": "<img src=x></script><script>window.injected=true</script>",
        "input": {"minutes": 15, "weekend": False, "member": True}, "expect": {"blocks": 1}}])]}
    reports = []
    for title, data in (("截短", mut.evaluate(design, 4)), ("狀態碼", mut.control(design)),
                        ("補測", mut.augment(design, mut.load(mut.BANK / "followup.json"), 4)),
                        ("錯誤判準", mut.evaluate(invalid)), ("未執行", mut.evaluate({"suites": []}))):
        page = root / ("突變 #1 & 50% " + title + ".html")
        mut.new_file(page, render(data))
        reports.append((page, data))
    return reports


def optimization_reports(root):
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        from optimization import experiment as exp
        from optimization.report import render
        from test_optimize import example, control
    finally:
        sys.path.pop(0)
    data = example()
    data["cases"][0]["note"] = "中文 <img src=x></script><script>window.injected=true</script>"
    plan = exp.solve(data, minutes=14)
    rejected = exp.solve(data, minutes=10)
    for item in (plan, rejected):
        item["source"] = {"scope": "合成案例"}
    frozen = exp.benchmark()
    review = exp.assess(frozen, control(frozen))
    reports = []
    for label, report in (("試算", plan), ("受限", rejected), ("凍結", frozen), ("對照", review)):
        page = root / ("最佳化 #1 & 50% " + label + ".html")
        exp.mut.new_file(page, render(report))
        reports.append((page, report))
    return reports


def improvement_reports(root):
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        from improvement import trial as t
        from improvement.repair import suggest
        from improvement.report import render
    finally:
        sys.path.pop(0)
    folder = root / "合成作答"
    challenge = t.control()
    note = '中文 <img src=x></script><script>window.injected=true</script>'
    frozen = t.sample(folder, challenge, note=note)
    full = t.assess(folder, frozen, challenge, [])
    full["repair"] = suggest(full, challenge)
    public = t.assess(folder, frozen)
    # A separate negative control with a missing response and an exposed session.
    other = root / "異常作答"
    t.sample(other, challenge, note=note)
    (other / "responses/Q001.json").unlink()
    meta = t.m.load(other / "metadata.json")
    meta["Q002"]["exposure"] = "contaminated"
    (other / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    invalid = t.assess(other, t.freeze(other), challenge, [])
    reports = []
    for label, data in (("完整", full), ("未開題", public), ("未計分", invalid)):
        page = root / ("案例改善 #1 & 50% " + label + ".html")
        t.m.new_file(page, render(data))
        reports.append((page, data))
    return reports


def discovery_reports(root):
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        import discover
    finally:
        sys.path.pop(0)
    fees = discover.load(discover.EXAMPLES / "fees.json")
    network = discover.load(discover.EXAMPLES / "network.json")
    minimal = dict(format="discovery-model-v1", product="exercise", scope="雙模式", basis="示範規格",
                   factors={"mode": {"values": ["一般", "精簡"]}}, outputs=["visible"],
                   rules=[dict(id="R", basis="介面契約", when={}, expect=dict(visible=True))],
                   original=[], proposed=[dict(id=name, input=dict(mode=name), expect=dict(visible=True))
                                           for name in ("一般", "精簡")])
    none = dict(minimal, proposed=[], exclude=[dict(id="D", basis="不在測試範圍",
                                                    when={"mode": ["一般", "精簡"]})])
    grid = dict(minimal, factors={k: dict(min=0, max=4, step=1, cuts=[2] if k == "x" else [], unit="格")
                                  for k in ("x", "y")},
                proposed=[dict(id="左", input=dict(x=1, y=0), expect=dict(visible=True)),
                          dict(id="右", input=dict(x=2, y=1), expect=dict(visible=True))])
    reports = []
    for label, doc in (("費率", fees), ("閘道", network), ("完整", minimal), ("排除", none), ("跨界", grid)):
        doc["scope"] += ' 中文 & <img src=x></script><script>window.injected=true</script>'
        result = discover.analysis.analyze(doc)
        path = root / ("缺口探索 #3 & 20% " + label + ".html")
        discover.new_file(path, discover.report.render(result))
        reports.append((path, result))
    return reports


def sequence_reports(root):
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        import discover
    finally:
        sys.path.pop(0)
    gateway = discover.load(discover.EXAMPLES / "gateway-sequence.json")
    queue = discover.load(discover.EXAMPLES / "dispatch-sequence.json")
    empty = dict(queue, initial="new", states=["new"], events=["submit"], transitions=[], original=[],
                 proposed=[], exclude=[{"id": "X", "from": "new", "event": "submit", "basis": "本輪排除"}])
    contexts = dict(queue, contexts=["batch", "補送 & 部分"], states=queue["states"] + ["ghost"])
    reports = []
    for label, model, depth in (("閘道", gateway, 2), ("工單", queue, 2), ("空範圍", empty, 2),
                                ("條件", contexts, 2), ("長序列", gateway, 4)):
        doc = dict(model, scope=model["scope"] + ' 中文 & <img src=x></script><script>window.injected=true</script>')
        result = discover.sequence.analyze(doc, depth=depth)
        path = root / ("序列分析 #4 & 50% " + label + ".html")
        discover.new_file(path, discover.sequence_report.render(result))
        reports.append((path, result))
    return reports


def risk_calibration_reports(root):
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        from discovery import protocol, calibration, calibration_demo, calibration_report
    finally:
        sys.path.pop(0)
    manifest, frozen, answers = calibration_demo.build(root / "risk-calibration")
    grade = calibration_demo.grade(frozen, answers)
    grade["reviewer"] = '中文 & <img src=x></script><script>window.injected=true</script>'
    bank = protocol.examples()
    reports = []
    empty = [dict(a, status="NOT_RUN", cases=[], forecasts={}) for a in answers]
    for label, attempts, marks in (("雙組", answers, grade), ("未複核", answers, None),
                                    ("缺卷", empty[:1]+answers[1:], None), ("未測", empty, None)):
        result = calibration.summarize(manifest, frozen, attempts, bank, marks)
        path = root / ("探索校準 #5 & 50% " + label + ".html")
        protocol.m.new_file(path, calibration_report.render(result))
        reports.append((path, result))
    return reports


def risk_reports(root):
    sys.path.insert(0, str(HERE.parent / "evals"))
    try:
        from improvement import risk, risk_cmd
    finally:
        sys.path.pop(0)
    demo = risk.m.load(risk_cmd.EXAMPLES / "gateway.json")
    demo["scope"] += ' 中文 <img src=x></script><script>window.injected=true</script>'
    demo["cases"][0]["id"] = demo["original"][0] = '案例 " & <img src=x>'
    short = risk.evaluate(demo)
    repair = risk.evaluate(demo, cap=5)
    demo["proposed"] = repair["recommendation"]["ids"]
    complete = risk.evaluate(demo, cap=5)
    demo["cases"][3]["minutes"] = None
    uncertain = risk.evaluate(demo, cap=5)
    demo["cases"][3]["available"] = False
    blocked = risk.evaluate(demo, cap=5)
    reports = []
    for name, obj in (("預算", short), ("修補", repair), ("符合", complete),
                      ("缺估時", uncertain), ("設備受阻", blocked)):
        page = root / ("風險改善 #2 & 30% " + name + ".html")
        risk.m.new_file(page, risk_cmd.render(obj))
        reports.append((page, obj))
    return reports


class ReportBrowserTests(unittest.TestCase):
    def test_offline_report(self):
        from playwright.sync_api import Error, sync_playwright

        fixture = fixtures.WorkflowTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        report = make_report(fixture)
        errors, web = [], []
        with loopback_control() as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                context = browser.new_context(service_workers="block")
                context.set_default_timeout(10000)
                control = context.new_page()
                self.assertEqual(control.goto(url).text(), "offline control")
                page = context.new_page()
                context.set_offline(True)

                def check_offline(stage):
                    # Check a real uncached request, independent of the OS connectivity hint.
                    with self.assertRaisesRegex(Error, "net::ERR_INTERNET_DISCONNECTED"):
                        control.goto(url + stage)

                check_offline("before")
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("console", lambda entry: errors.append(entry.text) if entry.type == "error" else None)
                page.on("request", lambda req: web.append(req.url) if req.url.startswith(("http:", "https:")) else None)
                page.goto(report.as_uri(), wait_until="load")
                print("Reported navigator.onLine:", page.evaluate("navigator.onLine"))
                # Native keyboard and pointer interaction in addition to the shared DOM checks.
                page.locator("#case-filter-search").fill("中文")
                page.get_by_text("顯示 1 / 2 筆案例", exact=True).wait_for()
                page.get_by_role("button", name="清除篩選").click()
                page.get_by_text("顯示 2 / 2 筆案例", exact=True).wait_for()
                page.locator("#case-index").get_by_text("TC-001", exact=True).first.click()
                page.wait_for_function("document.querySelector(':target')?.dataset.recordId === 'TC-001'")
                checks = page.evaluate(SCRIPT.read_text(encoding="utf-8"))
                self.assertTrue(checks)
                print(json.dumps({"chromium": browser.version, "checks": checks}, ensure_ascii=False))
                evidence = page.locator('[data-record-id="RUN-PASS"] a').filter(has_text=EVIDENCE).first
                evidence.click()
                page.wait_for_url((report.parent / "evidence" / EVIDENCE).as_uri())
                self.assertIn("Synthetic browser observation", page.locator("body").inner_text())
                check_offline("after")
                self.assertEqual(errors, [], "JavaScript or console errors")
                self.assertEqual(web, [], "Unexpected web requests")
            finally:
                browser.close()

    def test_release_dashboard(self):
        from playwright.sync_api import Error, sync_playwright
        from test_release import Synthetic, make_handover
        from test_same_source import demo

        s = Synthetic("V6", "院內部署")
        self.addCleanup(s.f.tearDown)
        cases = []
        for name, code in (("空資料", 5), ("交付", 3), ("異常", 3)):
            if name == "交付":
                make_handover(s)
            if name == "異常":
                (s.runs / "broken.json").write_bytes(b"{")
            path = s.root / ("放行 #1 & 50% " + name + ".html")
            data = json.loads(s.cli("--json", "--html", str(path), code=code))
            cases.append((path, data))
        other = Synthetic()
        self.addCleanup(other.f.tearDown)
        other.reg["project"]["name"] = '測試 <img src="test"> </script><script>window.inserted=true</script>'
        other.freeze()
        other.run("BLOCKED", rid="RUN-LAB", day=12)
        path = other.root / "放行 #1 & 50% 受阻.html"
        cases.append((path, json.loads(other.cli("--json", "--html", str(path), code=4))))
        other.run("PASS", rid="RUN-OK", day=13)
        path = other.root / "放行 #1 & 50% 可送審.html"
        cases.append((path, json.loads(other.cli("--json", "--html", str(path)))))
        other.run("FAIL")
        other.run("PASS", rid="RUN-002", day=15)
        path = other.root / "放行 #1 & 50% 重測.html"
        cases.append((path, json.loads(other.cli("--json", "--html", str(path), code=3))))
        specimen = Synthetic()
        self.addCleanup(specimen.f.tearDown)
        demo(specimen)
        sources = []
        for name, command in (("判準", "same-source"), ("放行", "release-readiness")):
            path = specimen.root / ("同源 #1 & 50% " + name + ".html")
            raw = (specimen.f.run_tool(command, "--json", "--html", str(path)).stdout if command == "same-source"
                   else specimen.cli("--json", "--html", str(path)))
            sources.append((path, json.loads(raw)))
        script = (HERE / "release_checks.js").read_text(encoding="utf-8")
        source_script = (HERE / "source_checks.js").read_text(encoding="utf-8")
        cal_script = (HERE / "calibration_checks.js").read_text(encoding="utf-8")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        calibration = calibration_reports(Path(temp.name).resolve())
        mutation_script = (HERE / "mutation_checks.js").read_text(encoding="utf-8")
        mutations = mutation_reports(Path(temp.name).resolve())
        opt_script = (HERE / "optimization_checks.js").read_text(encoding="utf-8")
        plans = optimization_reports(Path(temp.name).resolve())
        improvement_script = (HERE / "improvement_checks.js").read_text(encoding="utf-8")
        improvements = improvement_reports(Path(temp.name).resolve())
        risk_script = (HERE / "risk_checks.js").read_text(encoding="utf-8")
        risk_cases = risk_reports(Path(temp.name).resolve())
        discovery_script = (HERE / "discovery_checks.js").read_text(encoding="utf-8")
        discovery = discovery_reports(Path(temp.name).resolve())
        sequence_script = (HERE / "sequence_checks.js").read_text(encoding="utf-8")
        sequences = sequence_reports(Path(temp.name).resolve())
        risk_cal_script = (HERE / "risk_calibration_checks.js").read_text(encoding="utf-8")
        risk_cal = risk_calibration_reports(Path(temp.name).resolve())
        with loopback_control() as url, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                context = browser.new_context(service_workers="block")
                control = context.new_page()
                self.assertEqual(control.goto(url).text(), "offline control")
                context.set_offline(True)
                with self.assertRaisesRegex(Error, "net::ERR_INTERNET_DISCONNECTED"):
                    control.goto(url + "before")
                for path, report in (cases + sources + calibration + mutations + plans + improvements
                                     + risk_cases + discovery + sequences + risk_cal):
                    with self.subTest(name=path.name):
                        page = context.new_page()
                        errors = []
                        page.on("pageerror", lambda exc: errors.append(str(exc)))
                        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
                        page.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
                        page.goto(path.as_uri(), wait_until="load")
                        if (path, report) in risk_cal:
                            checks = page.evaluate(risk_cal_script, report)
                        elif (path, report) in sequences:
                            checks = page.evaluate(sequence_script, report)
                        elif (path, report) in discovery:
                            checks = page.evaluate(discovery_script, report)
                        elif (path, report) in risk_cases:
                            checks = page.evaluate(risk_script, report)
                        elif (path, report) in improvements:
                            checks = page.evaluate(improvement_script, report)
                        elif (path, report) in plans:
                            checks = page.evaluate(opt_script, report)
                        elif (path, report) in mutations:
                            checks = page.evaluate(mutation_script, report)
                        elif (path, report) in calibration:
                            checks = page.evaluate(cal_script, report)
                        elif (path, report) in sources:
                            page.locator("#source-filter").select_option("SAME_SOURCE")
                            self.assertEqual(page.locator("[data-source-state]:visible").count(), 1)
                            page.get_by_role("button", name="顯示全部來源").click()
                            checks = page.evaluate(source_script, report)
                        else:
                            page.locator("#kind").select_option("blocker")
                            self.assertEqual(page.locator("[data-tags]:visible").count(),
                                             sum(i["level"] == "blocker" for i in report["issues"]))
                            page.get_by_role("button", name="清除篩選").click()
                            checks = page.evaluate(script, report)
                        self.assertTrue(checks)
                        print(json.dumps({"dashboard": path.name, "checks": checks}, ensure_ascii=False))
                        self.assertEqual(errors, [])
                        page.close()
                with self.assertRaisesRegex(Error, "net::ERR_INTERNET_DISCONNECTED"):
                    control.goto(url + "after")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
