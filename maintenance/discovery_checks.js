(d => {
  const checks = [];
  function check(ok, label) {
    if (!ok) throw new Error("Discovery: " + label);
    checks.push(label);
  }
  const by = id => document.getElementById(id);
  const all = s => Array.from(document.querySelectorAll(s));
  const change = (id, v) => {
    by(id).value = v;
    by(id).dispatchEvent(new Event(id === "search" ? "input" : "change"));
  };
  const rows = () => all("[data-row]");
  const ratio = r => r.numerator+"/"+r.denominator+" · "+(r.percent == null?"UNKNOWN":r.percent+"%");
  check(location.protocol==="file:" && document.readyState==="complete","offline");
  check(decodeURIComponent(location.pathname).includes("缺口探索 #3 & 20%"),"Unicode path");
  check(!window.injected && !document.querySelector("img") && by("scope").textContent.includes(d.model.scope),"untrusted text only");
  check(by("verdict").textContent.includes(d.status),"status");
  check(by("domain").textContent.includes(d.feasible_size+" / "+d.raw_size),"feasible domain");
  check(by("model").textContent.includes(d.source.model_sha256),"model fingerprint");
  check(all("[data-cell]").length===d.matrix.length+d.excluded.length,"all cells");
  check(all("#grid .excluded").length===d.excluded.length,"excluded cells");
  check(all("#grid .loss").length===d.matrix.filter(r=>r.input_change==="LOST"||r.check_change==="LOST").length,"matrix loss");
  for(const [button,key] of [["old","original"],["new","proposed"]]){
    by(button).click();
    check(by(button).getAttribute("aria-pressed")==="true",key+" selected");
    for(const m of ["matrix","combinations","boundary","pairs","assertions"]){
      const stats=d.totals[key][m];
      check(document.querySelector('[data-metric="'+m+'"] strong').textContent===ratio(stats.complete||stats),key+" "+m);
    }
  }
  const cell=all("[data-cell]")[0];
  cell.click();
  check(by("inspect").textContent.includes(cell.dataset.cell),"cell detail");
  change("filter","lost");
  check(rows().length===d.matrix.filter(r=>r.input_change==="LOST"||r.check_change==="LOST").length,"loss filter");
  change("search","no such entry 937485");
  check(!rows().length && by("list").textContent.includes("無符合"),"empty search");
  by("clear").click();
  check(rows().length===d.matrix.length && by("shown").textContent===d.matrix.length+" / "+d.matrix.length,"reset");
  change("filter","spec");
  check(rows().length===d.spec_gaps.length,"spec filter");
  change("view","combinations");
  check(rows().length===d.combinations.length,"projection");
  change("view","boundary");
  check(rows().length===Math.min(40,d.boundary.length),"boundary count");
  if(d.boundary.length>40){
    by("next").click();
    check(rows()[0].dataset.row===d.boundary[40].id,"second page");
    by("prev").click();
    check(rows()[0].dataset.row===d.boundary[0].id,"first page");
  }
  change("view","pairs");
  change("filter","split");
  check(rows().length===d.pairs.filter(r=>r.proposed.split).length,"matched context");
  change("filter","masked");
  check(rows().length===d.masked.length,"mask count");
  if(d.masked.length){
    check(rows().every(r=>["105","106","total","blocks"].every(t=>r.textContent.includes(t))),"masked amounts");
    rows()[0].querySelector("button").click();
    check(by("record").open && by("detail").textContent.includes('"changed"'),"pair evidence");
  }
  change("view","assertions");
  change("filter","open");
  check(rows().length===d.totals.proposed.weak.length,"case filter");
  if(d.model.product==="filter"){
    check(["缺斷言","預期不符","規格待確認"].every(word=>by("list").textContent.includes(word)),"failure reasons");
    change("search","LAN-100");
    check(rows().length===1,"case lookup");
    rows()[0].querySelector("button").click();
    check(by("record").open && by("detail").textContent.includes("internet_blocked"),"field trace");
  }
  by("clear").click();
  change("view","excluded");
  check(rows().length===d.excluded.length,"explicit exclusions");
  if(d.excluded.length)check(by("list").textContent.includes(d.model.exclude[0].basis),"exclusion reason");
  check(document.body.textContent.includes("未執行產品"),"design only");
  return checks;
})
