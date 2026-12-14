(async d => {
  const checks = [];
  function check(ok, label) {
    if (!ok) throw new Error("Improvement: " + label);
    checks.push(label);
  }
  const one = s => document.querySelector(s);
  const all = s => Array.from(document.querySelectorAll(s));
  const visible = () => all("[data-task]").filter(row => !row.hidden);
  const select = (id, value) => {
    one(id).value = value;
    one(id).dispatchEvent(new Event("change", {bubbles: true}));
  };
  const ratio = r => r && r.denominator ? r.numerator + "/" + r.denominator + " · " + r.percent + "%" : "UNKNOWN";
  check(location.protocol === "file:" && document.readyState === "complete", "offline");
  check(decodeURIComponent(location.pathname).includes("案例改善 #1 & 50%"), "unicode path");
  check(!window.injected && !one("img") && all("script").length === 1, "escaped");
  check(document.body.textContent.includes("中文 <img src=x>"), "literal purpose");
  check(one("#status").textContent.includes(d.status), "answer status");
  check(one("#held").textContent.includes(d.holdout_status), "challenge status");
  check(one("header").textContent.includes(d.cases + " 案 · " + d.steps + " 步"), "budget");
  check(all("[data-design]").length === Object.keys(d.known.results).length, "design count");
  for (const el of all("[data-design]")) {
    const key = el.dataset.design;
    for (const pool of ["known", "holdout"]) {
      const row = d[pool] && d[pool].results[key].overall;
      const cell = el.querySelector("." + pool);
      check(cell.textContent === (d[pool] ? ratio(row && row.score) : "NOT_RUN"), key + " " + pool);
      const change = !row || key === "first" ? "—" : "+" + row.gained.length + " / −" + row.lost.length;
      check(cell.nextElementSibling.textContent === change, key + " " + pool + " delta");
    }
  }
  check(all("[data-pair]").length === d.rounds * (d.holdout ? 2 : 1), "paired sets");
  check(visible().length === d.answers.length, "all answers");
  check(all("[data-proof]").length === d.answers.reduce((n, a) => n + (a.evidence || []).length, 0), "witnesses");
  check(d.answers.every(a => one("#" + a.key + " summary").textContent.includes(a.status)), "per answer status");
  check(d.answers.filter(a => a.diff).every(a => one("#" + a.key).textContent.includes("原案")
    && one("#" + a.key).textContent.includes("交卷") && all("#" + a.key + " .grid").length === a.diff.length), "diffs");
  select("#arm", "review");
  check(visible().length === d.answers.filter(a => a.arm === "review").length, "arm");
  select("#product", "links");
  check(visible().length === d.rounds && visible().every(r => r.dataset.product === "links"), "combined");
  one("#clear").click();
  select("#kind", "lost");
  check(visible().length === d.answers.filter(a => (a.evidence || []).some(e => e.kind === "lost")).length, "lost");
  one("#clear").click();
  select("#kind", "invalid");
  check(visible().length === d.answers.filter(a => a.status !== "VALID").length, "invalid");
  const a = one("a[data-link]");
  a.click();
  for (let i = 0; i < 50 && !one(a.hash).open; i++) {
    await new Promise(resolve => setTimeout(resolve, 20));
  }
  check(location.hash === a.hash && one(a.hash).open && !one(a.hash).hidden, "jump resets filters");
  check(one("#count").textContent === d.answers.length + " / " + d.answers.length, "count");
  select("#kind", "repair");
  check(visible().length === Object.keys(d.repair ? d.repair.items : {}).length, "exploratory only");
  check(Boolean(one("aside")) === Boolean(d.repair), "repair suggestions");
  one("#clear").click();
  check(visible().length === d.answers.length && !window.injected, "clear");
  check(["lock", "manifest", "frozen"].every(k => document.body.textContent.includes(d[k])), "digests");
  return checks;
})
