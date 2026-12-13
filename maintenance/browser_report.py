"""Exercise the generated file:// report on a disposable synthetic project."""
import json
from pathlib import Path
import sys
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


class ReportBrowserTests(unittest.TestCase):
    def test_offline_report(self):
        from playwright.sync_api import sync_playwright

        fixture = fixtures.WorkflowTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        report = make_report(fixture)
        errors, web = [], []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(offline=True)
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.on("console", lambda entry: errors.append(entry.text) if entry.type == "error" else None)
                page.on("request", lambda req: web.append(req.url) if req.url.startswith(("http:", "https:")) else None)
                page.set_default_timeout(10000)
                page.goto(report.as_uri(), wait_until="load")
                self.assertFalse(page.evaluate("navigator.onLine"))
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
                self.assertEqual(errors, [], "JavaScript or console errors")
                self.assertEqual(web, [], "Unexpected web requests")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
