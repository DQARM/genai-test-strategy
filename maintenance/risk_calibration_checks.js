(data => {
  const checks = [];
  function check(ok, label) {
    if (!ok) throw new Error("Risk calibration: " + label);
    checks.push(label);
  }
  const id = name => document.getElementById(name);
  const list = s => Array.from(document.querySelectorAll(s));
  function select(name, value) {
    id(name).value = value;
    id(name).dispatchEvent(new Event(name === "search" ? "input" : "change"));
  }
  const records = () => list("#records tbody tr");
  const ratio = r => r && r.denominator ? r.numerator + "/" + r.denominator : "UNKNOWN";
  check(location.protocol === "file:" && decodeURIComponent(location.pathname).includes("探索校準 #5 & 50%"), "offline filename");
  check(!window.injected && !document.querySelector("img,script[src],link[href]"), "inert content");
  check(id("origin").textContent.includes(data.status), "status");
  check(id("summary").textContent.includes(data.valid + "/" + data.tasks), "attempts");
  check(id("reviewer").textContent.includes(data.reviewer || "UNKNOWN"), "reviewer");
  check(id("group").options.length === data.groups.length, "all rounds");
  for (const g of data.groups) {
    select("group",g.label);
    const m = g.metrics;
    const cards = list("#cards strong").map(e => e.textContent);
    check(id("model").textContent.includes(g.status), "availability");
    check(cards.length === 6, "all cards");
    if (m) {
      check(cards[0] === ratio(m.all.score), "detected");
      check(cards[1] === m.detected_new.length + "/" + m.opportunities, "new detections");
      check(cards[2] === ratio(m.verified_discovery), "confirmed discoveries");
      check(cards[3] === String(m.all.lost.length), "losses");
      check(cards[4] === ratio(m.judgment && m.judgment.false_share), "false share");
      check(cards[5] === String(m.calibration.brier), "Brier score");
      for (const [i,k] of ["all","registered","unlisted","unclassified","known"].entries()) {
        const cells = list("#outcomes tbody tr")[i].cells;
        check(cells[2].textContent === ratio(m[k].score), k + " denominator");
      }
      for (const [i,b] of m.calibration.bins.entries()) {
        const cells = list("#bins tbody tr")[i].cells;
        check(cells[2].textContent === (b.count ? ratio(b.observed) : "—"), "forecast event count");
        check(cells[3].textContent === (b.count ? b.observed.percent + "%" : "—"), "observed frequency");
      }
    } else {
      check(cards.every(v => v === "UNKNOWN"), "no aggregate for incomplete run");
      check(list("#bins tbody tr").length === 0, "no bins");
    }
    select("view","targets");
    check(records().length === data.targets.length, "all behaviors");
    if (m && m.all.lost.length) {
      select("filter","流失");
      check(records().length === m.all.lost.length, "loss filter");
      records()[0].querySelector("button").click();
      check(JSON.parse(id("inspect").querySelector("pre").textContent).original.length > 0, "old witness");
    }
    select("search","no possible match");
    check(records().length === 0, "no search results");
    id("clear").click();
    check(records().length === data.targets.length, "clear search");
    select("view","claims");
    check(records().length === g.claims.length, "claim count");
    if (g.claims.length) {
      select("search",g.claims[0].key);
      check(records().length === 1, "claim search");
      records()[0].querySelector("button").click();
      check(id("inspect").textContent.includes(g.claims[0].case.purpose), "verbatim statement");
      check(document.activeElement === id("inspect"), "detail focus");
    }
    select("view","attempts");
    check(records().length === g.tasks.length, "retained all attempts");
    check(data.answers.filter(a => g.tasks.includes(a.key)).every(a =>
      records().some(row => row.cells[0].textContent === a.key && row.cells[2].textContent === a.status)), "attempt status");
  }
  return checks;
})
