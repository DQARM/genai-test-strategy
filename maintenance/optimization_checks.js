(d => {
  const checks = [];
  function check(ok, label) {
    if (!ok) throw new Error("Optimization: " + label);
    checks.push(label);
  }
  const one = s => document.querySelector(s);
  const all = s => Array.from(document.querySelectorAll(s));
  const text = s => one(s).textContent;
  const visible = () => all("[data-case]").filter(tr => !tr.hidden);
  const ratio = r => !r ? "NOT_RUN" : r.denominator ? r.numerator + "/" + r.denominator + " · " + r.percent + "%" : "UNKNOWN";
  check(location.protocol === "file:" && document.readyState === "complete", "standalone file");
  check(!window.injected && !one("img") && all("script").length === 1, "safe labels");
  check(decodeURIComponent(location.pathname).includes("最佳化 #1 & 50%"), "unicode path");
  check(text("body").includes("不得據此刪案"), "scope");
  if (d.plans) {
    check(all("[data-plan]").length === d.plans.length, "strategy count");
    for (const p of d.plans) {
      const row = all("[data-plan]").find(r => r.dataset.plan === p.name);
      check(row.cells[1].textContent === String(p.selected.length) &&
        row.cells[2].textContent === String(p.minutes) && row.cells[3].textContent === ratio(p.known) &&
        row.cells[4].textContent === String(p.singletons), p.name + " measurements");
      check(row.cells[5].textContent === ratio(p.holdout) && row.cells[6].textContent === ratio(p.retained),
        p.name + " challenge and retention");
      row.querySelector("button").click();
      check(one("#detail").dataset.current === p.name && row.classList.contains("active") &&
        p.selected.every(i => text("#detail").includes(i)), p.name + " plan details");
      check(p.holdout ? all("#detail tbody tr").length === p.holdout.denominator :
        text("#detail").includes("NOT_RUN"), p.name + " assessment boundary");
    }
  } else {
    check(text("#summary").includes(d.status), "status");
    check(text("#cards").includes(ratio(d.original.coverage)), "baseline");
    if (!d.selected) {
      check(!one("input") && text("#cards").includes("UNKNOWN"), "no false recommendation");
      check(text("#main").includes(d.reason), "reason");
      return checks;
    }
    check(text("#cards").includes(ratio(d.coverage)), "recommended coverage");
    check(text("#main").includes("<img src=x>"), "escaped content");
    check(all("[data-target]").length === d.targets.length, "actual denominator");
    const cb = id => one('[aria-label="' + id + '"]');
    const start = text("#preview");
    check(start.includes("14 分鐘") && start.includes("AC-02"), "budget, lost condition");
    check(cb("TC-06").disabled, "unavailable");
    cb("TC-01").click();
    check(text("#preview").includes("缺必測") && text("#preview").includes("缺前置"), "dependencies");
    cb("TC-02").click();
    check(text("#preview").includes("未達最低案數"), "minimum coverage");
    one("#reset").click();
    cb("TC-05").click();
    check(text("#preview").includes("超過") && text("#preview").includes("4/5"), "overrun");
    one("#filter").value = "same";
    one("#filter").dispatchEvent(new Event("change"));
    check(visible().length === 4, "overlapping cases");
    one("#search").value = "TC-05";
    one("#search").dispatchEvent(new Event("input"));
    check(visible().length === 2, "search alternative and peer");
    one("#filter").value = "omit";
    one("#filter").dispatchEvent(new Event("change"));
    check(visible().length === 1 && visible()[0].dataset.case === "TC-04", "combined filters");
    one("#reset").click();
    check(text("#preview") === start && visible().length === d.cases.length, "restore original solution");
    for (const t of d.targets) {
      const tr = all("[data-target]").find(r => r.dataset.target === t.id);
      check(tr.cells[4].textContent === (t.retained.join("、") || "—"), "owners " + t.id);
    }
  }
  return checks;
})
