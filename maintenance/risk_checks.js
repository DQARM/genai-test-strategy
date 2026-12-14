(async d => {
  const checks = [];
  function check(ok, label) {
    if (!ok) throw new Error("Risk review: " + label);
    checks.push(label);
  }
  const one = s => document.querySelector(s);
  const all = s => Array.from(document.querySelectorAll(s));
  const text = s => one(s).textContent;
  const rows = () => all("[data-target]").filter(el => !el.hidden);
  const choose = (s, val) => {
    one(s).value = val;
    one(s).dispatchEvent(new Event("change", {bubbles: true}));
  };
  const coverage = t => t ? t.coverage.numerator + "/" + t.coverage.denominator + " · " + t.coverage.percent + "%" : "無建議";
  check(location.protocol === "file:" && document.readyState === "complete", "offline");
  check(decodeURIComponent(location.pathname).includes("風險改善 #2 & 30%"), "unicode path");
  check(!window.injected && !one("img") && all("script").length === 1, "no markup injection");
  check(text("header").includes(d.source.scope) && text("body").includes(d.cases.find(c => c.id.includes("案例")).id), "literal text");
  check(text("#verdict").includes(d.status), "verdict");
  check(text("body").includes("不得據此刪案"), "review scope");
  for(const stage of ["original", "proposed", "recommendation"]) {
    check(text("#" + stage) === coverage(d[stage]), stage + " thresholds");
  }
  check(Number(text("#loss")) === (d.transitions.REGRESSION || 0), "loss");
  for (const key of ["minimum_cases","minimum_minutes","extra_cases","extra_minutes"]) {
    check(text("#" + key) === (d.budget[key] == null ? "—" : String(d.budget[key])), key);
  }
  check(all("[data-option]").length === d.budget.frontier.length, "trade-offs");
  check(rows().length === d.targets.length && all("[data-case]").length === d.cases.length, "scope");
  check(rows().every((r,i) => r.dataset.state === d.targets[i].state && r.dataset.kind === d.targets[i].kind), "transitions");
  check(all("[data-jump]").every(a => one(a.hash) && one(a.hash).querySelector("b").textContent === a.textContent), "all anchors");
  choose("#state","REGRESSION");
  check(rows().length === (d.transitions.REGRESSION || 0), "regression filter");
  choose("#kind","device");
  check(rows().length === d.targets.filter(r => r.kind === "device" && r.state === "REGRESSION").length, "combined filters");
  one("#clear").click();
  check(rows().length === d.targets.length && text("#shown") === d.targets.length + " / " + d.targets.length, "clear");
  choose("#kind","defect");
  check(rows().length === 1 && rows()[0].textContent.includes("failure"), "historical counterexample");
  one("#clear").click();
  const link = all("[data-jump]").find(el => el.textContent === "TC-REAL");
  link.click();
  for (let i=0; i<50 && !one(link.hash).open; i++) await new Promise(r => setTimeout(r,20));
  check(location.hash === link.hash && one(link.hash).open, "detail jump");
  check(text(link.hash).includes("3.2") && text(link.hash).includes("Hub R1") && text(link.hash).includes("LAB"), "firmware and setup");
  check(text("body").includes(d.source.source_sha256) && text("body").includes(d.source.policy_sha256), "provenance");
  return checks;
})
