(d => {
  const checks = [];
  function check(ok,label) {
    if (!ok) throw new Error("Sequence: " + label);
    checks.push(label);
  }
  const by = id => document.getElementById(id);
  const all = sel => Array.from(document.querySelectorAll(sel));
  function change(id,value) {
    by(id).value = value;
    by(id).dispatchEvent(new Event(id === "search" ? "input" : "change"));
  }
  const rows = () => all("#list tr").slice(1);
  const ratio = n => n.numerator + "/" + n.denominator;
  check(location.protocol === "file:" && document.readyState === "complete","file load");
  check(decodeURIComponent(location.pathname).includes("序列分析 #4 & 50%"),"Unicode and punctuation");
  check(!window.injected && !document.querySelector("img") && by("scope").textContent.includes(d.model.scope),
        "untrusted text");
  check(by("model").textContent.includes(d.source.model_sha256),"model");
  check(by("verdict").textContent.includes(d.status),"proposal verdict");
  check(by("meta").textContent.includes("深度 "+d.depth),"depth");
  check(by("grid").querySelectorAll("button").length===d.model.states.length*d.model.events.length,"matrix");
  for (const [toggle,stage] of [["old","original"],["new","proposed"]]) {
    by(toggle).click();
    check(by(toggle).getAttribute("aria-pressed")==="true",stage);
    const ts = d.totals[stage];
    check(by("case").options.length===ts.cases, stage+" case count");
    for (const [group,list] of Object.entries(d.groups)) {
      const card = document.querySelector('[data-group="'+group+'"]');
      const n = ts[group].complete;
      check(card.querySelector("strong").textContent===ratio(n) &&
            card.textContent.includes(n.percent===null?"UNKNOWN":n.percent+"%") &&
            card.textContent.includes("選到 "+ratio(ts[group].hit)), stage+" metrics "+group);
      card.click();
      check(by("view").value===group && by("shown").textContent===list.length+" 筆",stage+" links "+group);
    }
    check(by("weak").textContent.includes(ts.weak.length+" / "+ts.cases), stage+" weak count");
  }
  change("view","transitions");
  for (const flag of ["OPEN","LOST","GAINED","RETAINED"]) {
    change("filter",flag);
    check(rows().length===d.groups.transitions.filter(t=>t.check_change===flag).length,flag);
  }
  change("search","no.such.identifier");
  check(rows().length===0,"no matches");
  by("clear").click();
  check(rows().length===d.groups.transitions.length && !by("search").value,"clear");
  by("gaps").click();
  check(rows().length===d.spec_gaps.length && by("filter").disabled,"gaps");
  by("aliases").click();
  check(rows().length===d.aliases.length,"aliases");
  const omitted = document.querySelector("#grid .excluded");
  omitted.click();
  check(by("inspect").textContent.includes(d.excluded.find(x=>x.basis===d.excluded[0].basis).basis),"exclusion");
  if (d.status==="NO_SCOPE") {
    check(by("caption").textContent.includes("UNKNOWN") && !by("case").options.length,"empty");
  } else {
    change("view","transitions");
    rows()[0].querySelector("button").click();
    check(by("selected").textContent.includes(d.groups.transitions[0].id),"target");
    by("selected").querySelector(".ref").click();
    check(by("case").value===d.groups.transitions[0].proposed.refs[0].case &&
          document.querySelector("#trail .focus").dataset.step==="1","case anchor");
  }
  if (d.model.contexts.length>1) {
    change("context",d.model.contexts[1]);
    check(!by("grid").querySelector(".good") && by("grid").textContent.includes("不可達"),"guard separation");
  }
  if (d.model.product==="gateway-lab") {
    document.querySelector('[data-rule="CUT"]').click();
    check(by("inspect").textContent.includes("未提交名單") && by("inspect").textContent.includes("BACK"),"recovery contract");
    document.querySelector('[data-reason="規格未定"]').click();
    check(by("inspect").textContent.includes("規格未定"),"unconfirmed");
    by("weak").click();
    check(rows().length===3,"weak filter");
    rows()[0].querySelector("button").click();
    check(by("trail").textContent.includes("來源不符") && by("trail").textContent.includes("漏查"),"proxy and missing");
    change("case","DROP-1");
    check(by("trail").textContent.includes("誤差範圍") && by("recovery").textContent.includes("缺漏"),"uncertain time");
    change("case","CUT-1");
    check(by("recovery").textContent.includes("尚未"),"truncated recovery");
    by("old").click();
    check(by("recovery").textContent.includes("設計完整"),"previous recovery");
  }
  if (d.groups.sequences.length>30) {
    change("view","sequences");
    by("next").click();
    check(rows()[0].textContent.includes(d.groups.sequences[30].id),"next page");
    by("prev").click();
    check(rows()[0].textContent.includes(d.groups.sequences[0].id),"previous page");
  }
  return checks;
})
