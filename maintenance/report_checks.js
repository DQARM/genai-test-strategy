(async () => {
  const verified = [];
  function check(condition, label) {
    if (!condition) throw new Error("Offline report check failed: " + label);
    verified.push(label);
  }
  const one = selector => document.querySelector(selector);
  const all = selector => Array.from(document.querySelectorAll(selector));
  const record = id => one('[data-record-id="' + id + '"]');
  const pause = () => new Promise(resolve => setTimeout(resolve, 30));
  const rows = () => all("#case-index tr").filter(row => !row.hidden && getComputedStyle(row).display !== "none");
  function apply(id, value) {
    const control = one("#case-filter-" + id);
    control.value = value;
    control.dispatchEvent(new Event(id === "search" ? "input" : "change", { bubbles: true }));
  }
  check(location.protocol === "file:" && document.readyState === "complete" &&
        document.title.includes("Synthetic fixture") && decodeURIComponent(location.pathname).includes("專案 with spaces"), "local file, Unicode and spaces");
  check(!one("#case-filters").hidden && rows().length === 2, "filter initialization");
  apply("search", "中文");
  check(rows().length === 1 && rows()[0].textContent.includes("中文 & 邊界 <篩選>"), "escaped text search");
  apply("level", "unit");
  check(rows().length === 0 && one("#case-filter-count").textContent.includes("0 / 2"), "empty intersection");
  apply("search", "tc-001");
  apply("type", "manual");
  apply("technique", "state-transition");
  check(rows().length === 1 && rows()[0].textContent.includes("TC-001"), "combined filters");
  one('#case-filters button[type="reset"]').click();
  await pause();
  check(rows().length === 2 && all("#case-filters input, #case-filters select").every(el => !el.value),
        "clear filters");
  const ids = all("[id]").map(el => el.id);
  check(new Set(ids).size === ids.length && all('a[href^="#"]').every(a =>
    document.getElementById(decodeURIComponent(a.hash.slice(1)))), "unique and valid internal anchors");
  for (const [from, to] of [["REQ-001", "TC-001"], ["TC-001", "RISK-001"],
                            ["RISK-001", "REQ-001"], ["REQ-001", "AC-001"],
                            ["AC-001", "TC-001"], ["TC-001", "AC-001"]]) {
    const target = record(to);
    const link = record(from).querySelector('a[href="#' + target.id + '"]');
    check(!!link, from + " links to " + to);
    link.click();
    await pause();
    check(one(":target") === target, "jump to " + to);
  }
  for (const id of ["BL-001", "REV-001", "APP-001"]) {
    check(record(id).querySelector(".badge").textContent.includes("歷史版本"), id + " historical");
  }
  for (const status of ["PASS", "FAIL", "BLOCKED", "INCONCLUSIVE", "NOT_RUN"]) {
    const run = record("RUN-" + status);
    check(run.querySelector("strong").textContent === "登錄結果：" + status &&
          !run.querySelector(".gap"), status + " actual record");
  }
  const broken = record("RUN-DAMAGED");
  check(broken.querySelector(".badge").textContent.includes("紀錄檢查有缺口") &&
        broken.textContent.includes("environment") && broken.textContent.includes("檔案不可用"),
        "missing evidence and damaged record");
  const evidence = record("RUN-PASS").querySelector('a[href*="evidence/"]');
  check(!evidence.hash && decodeURIComponent(evidence.pathname).endsWith("/qa/evidence/觀測 #1 & 50%.log"),
        "escaped local evidence path");
  return verified;
})()
