(data => {
  const checks = [];
  function check(ok, label) {
    if (!ok) throw new Error("Mutation: " + label);
    checks.push(label);
  }
  const one = s => document.querySelector(s);
  const all = s => Array.from(document.querySelectorAll(s));
  const ratio = r => r.numerator + "/" + r.denominator + " · " + (r.percent === null ? "UNKNOWN" : r.percent + "%");
  const rows = all("tr[data-state]");
  const entries = data.products.flatMap(p => p.rows);
  const shown = () => rows.filter(row => !row.hidden && !row.closest("section").hidden);
  function select(id, value) {
    one(id).value = value;
    one(id).dispatchEvent(new Event("change"));
  }
  check(location.protocol === "file:" && document.readyState === "complete", "offline load");
  check(!one("img") && !window.injected && all("script").length === 1, "escaped text");
  check(one("header").innerText.includes(data.status) && one("header").innerText.includes(data.provenance.origin), "mode");
  check(one("#score").textContent === ratio(data.summary.score), "rate or UNKNOWN");
  check(all("[data-count]").every(el => el.textContent === String(data.summary.counts[el.dataset.count])), "counts");
  check(rows.length === entries.length && entries.length === data.summary.planned, "planned");
  check(rows.every((row, i) => row.dataset.detail === entries[i].id && row.dataset.state === entries[i].status), "IDs and states");
  check(rows.every((row, i) => {
    const cells = Array.from(row.cells).slice(2);
    const obs = entries[i].observations;
    return cells.every((cell, j) => cell.innerText === (!obs ? "?" :
        obs[j].failed.length ? "抓到" : obs[j].changed.length ? "漏判" : "—"));
  }), "case matrix");
  check(all(".chart strong").length === data.curve.length &&
    all(".chart strong").every((el, i) => el.textContent === ratio(data.curve[i].score)), "ordered replay");
  for (const state of Object.keys(data.summary.counts)) {
    select("#state", state);
    check(shown().length === data.summary.counts[state] && shown().every(r => r.dataset.state === state), state + " filter");
  }
  select("#state", entries[0].status);
  select("#product", entries[0].product);
  check(shown().length === entries.filter(r => r.product === entries[0].product && r.status === entries[0].status).length, "intersection");
  one("#reset").click();
  check(shown().length === entries.length && !one("#state").value && !one("#product").value, "reset");
  rows[0].querySelector("a").click();
  check(location.hash === "#" + entries[0].id && document.getElementById(entries[0].id).open, "jump to detail");
  for (const el of all(".baseline")) el.querySelector("summary").click();
  check(all(".baseline").every(el => el.open) && all(".baseline pre").length === data.cases, "originals");
  check(all(".mutant").every((el, i) => {
    const item = entries[i];
    if (item.error) return el.textContent.includes(item.error);
    const obs = item.observations.filter(r => r.changed.length);
    return el.querySelectorAll(".trace").length === obs.length &&
      Array.from(el.querySelectorAll(".trace pre")).every((pre, j) => {
        const details = JSON.parse(pre.textContent);
        return JSON.stringify(details.failed) === JSON.stringify(obs[j].failed) &&
          Object.keys(obs[j].observed).every(k => details.mutant[k] === obs[j].observed[k]);
      });
  }), "differences and failed fields");
  if (data.before) check(document.body.innerText.includes(ratio(data.before.summary.score))
    && data.newly_killed.every(id => document.body.innerText.includes(id)), "before and after");
  return checks;
})
