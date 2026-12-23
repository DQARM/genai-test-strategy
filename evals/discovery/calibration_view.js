(() => {
  "use strict";
  const $ = id => document.getElementById(id), data = JSON.parse($("data").textContent);
  const arm = {open:"開放組", guided:"引導組", archive:"歷史重播"};
  const types = {matched:"符合行為", additional:"合理補充", pending:"待確認", duplicate:"重複", false_alarm:"誤報"};
  const unknown = "UNKNOWN";
  const rate = m => m && m.denominator ? m.numerator + "/" + m.denominator : unknown;
  const pct = m => m && m.denominator ? m.percent + "%" : unknown;
  const pair = (n, d) => d ? n + "/" + d : unknown;
  const show = (id, value) => { $(id).textContent = value; };
  function node(parent, name, text, cls) {
    const e = document.createElement(name);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    parent.append(e);
    return e;
  }
  function start(id, headers) {
    const grid = $(id);
    grid.textContent = "";
    const row = node(node(grid, "thead"), "tr");
    headers.forEach(name => node(row, "th", name));
    return node(grid, "tbody");
  }
  function row(parent, values) {
    const tr = node(parent, "tr");
    return values.map(v => node(tr, "td", v));
  }
  function card(name, value, desc, cls) {
    const tile = node($("cards"), "div", name, "card " + (cls || ""));
    node(tile, "strong", value);
    node(tile, "span", desc);
  }
  const hint = "點選首欄可檢視輸入、預期與差異。";
  const current = () => data.groups[$("group").selectedIndex];
  function overview(g) {
    const m = g.metrics, j = m && m.judgment, f = m && m.calibration, all = m && m.all;
    show("model", g.status + " · " + (g.model || unknown) + " · " + (g.settings || "未彙總，請查交卷紀錄"));
    show("cards", "");
    card("全部保留題", rate(all && all.score), pct(all && all.score));
    card("新檢出", m ? pair(m.detected_new.length, m.opportunities) : unknown, "含其他斷言捕捉");
    card("複核新發現", rate(m && m.verified_discovery), pct(m && m.verified_discovery), "up");
    card("原檢出流失", all ? all.lost.length : unknown, "保留 " + rate(all && all.preservation), "down");
    card("誤報占比", rate(j && j.false_share), "待確認 " + rate(j && j.pending));
    card("Brier 分數", f ? f.brier : unknown, "越接近零越準確");
    const comparison = data.paired.find(x => x.round === g.round);
    const delta = comparison && comparison.comparison;
    show("paired", !comparison ? "" : !delta ? "本輪組間不可比" :
      "新檢出　共同 " + delta.both.length + "　僅開放組 " + delta.open_only.length +
      "　僅引導組 " + delta.guided_only.length + "　引導組減開放組的複核差額 " +
      (delta.confirmed ? delta.confirmed.net : unknown));
    const repeat = data.repeat[g.arm];
    show("repeats", data.rounds < 2 ? "" : !repeat ? "跨輪不可比" :
      "每輪均新增 " + repeat.always_new.length + "　至少一輪新增 " + repeat.ever_new.length +
      "　至少一輪流失 " + repeat.ever_lost.length);
    const outcomes = start("outcomes", ["範圍","原案","改寫","新增","流失"]);
    if (m) for (const [key,title] of [["all","全部保留題"],["registered","已列管"],["unlisted","未列管"],
                                        ["unclassified","歸屬不明"],["known","公開題"]]) {
      const r = m[key], d = r.score.denominator;
      row(outcomes, [title, pair(r.lost.length + r.retained.length,d), rate(r.score),
                     d ? r.gained.length : "—", d ? r.lost.length : "—"]);
    }
    show("labels", j ? Object.keys(types).map(k => types[k] + " " + j.counts[k]).join("　") : "語意複核　UNKNOWN");
    const bins = start("bins", ["預估區間","平均預估","實際命中","命中率"]);
    if (f) for (const b of f.bins) {
      const cells = row(bins, [b.low + "–" + b.high + "%", b.count ? b.mean + "%" : "—",
                               b.count ? rate(b.observed) : "—", b.count ? pct(b.observed) : "—"]);
      if (b.count) node(node(cells[3],"div",null,"bar"),"span").style.width = pct(b.observed);
    }
    show("forecast", f ? "共 " + f.count + " 案。按指定欄位是否抓到新行為逐案計算。空區間沒有樣本。" :
      "UNKNOWN　缺少事前預測、可比資料或新發現機會。");
    show("bindings", JSON.stringify({binding:data.binding, products:g.by_product,
         families:m && m.families, public:g.public, paired:data.paired, repeat:data.repeat}, null, 2));
  }
  function records(g, view) {
    if (view === "attempts") return data.answers.filter(a => g.tasks.includes(a.key)).map(a =>
      [a.key, a.product + " · " + (a.model || unknown), a.status, a.exposure, a]);
    if (view === "claims") return g.claims.map(c => [
      c.key, c.product + " · " + c.case.purpose, c.review ? types[c.review.verdict] : unknown,
      c.forecast ? c.forecast.focus + " " + c.forecast.probability + "% · " +
      (c.observed == null ? unknown : c.observed ? "命中" : "未中") : unknown, c]);
    return data.targets.map(t => {
      const old = data.original.detected[t.id], now = g.detected[t.id];
      const state = !now ? unknown : old.length ? (now.length ? "保留" : "流失") :
        !now.length ? "都漏掉" : g.metrics && g.metrics.confirmed && g.metrics.confirmed.includes(t.id) ?
        "複核新發現" : "新增檢出";
      const initial = old.map(id => ({id, case:data.original.cases[t.product].find(c => t.product + "/" + c.id === id),
        evidence:data.original.evidence[id][t.id]}));
      const revised = g.claims.filter(c => Object.prototype.hasOwnProperty.call(c.evidence, t.id));
      return [t.id, t.product + " · " + t.basis, state,
        (t.registered == null ? unknown : t.registered ? "已列管" : "未列管") + " · " + t.family,
        {target:t, original:initial, revised:now ? revised : null}];
    });
  }
  let entries = [];
  function filter() {
    const view = $("view").value;
    const body = start("records", ["識別碼", view === "claims" ? "風險主張" : view === "targets" ? "行為依據" : "作答來源",
      "分類", view === "claims" ? "預測與結果" : view === "targets" ? "清單與類別" : "隔離紀錄"]);
    const search = $("search").value.trim().toLowerCase();
    const matches = entries.filter(r => (!$("filter").value || r[2] === $("filter").value) &&
       (!search || JSON.stringify(r).toLowerCase().includes(search)));
    show("inspect", hint);
    for (const [key, text, state, note, detail] of matches) {
      const cells = row(body, [null, text, state, note]);
      if (["流失","誤報"].includes(state)) cells[2].className = "gap";
      if (["複核新發現","符合行為"].includes(state)) cells[2].className = "hit";
      node(cells[0], "button", key, "light").onclick = () => {
        show("inspect", "");
        node($("inspect"), "h3", key + " · " + state);
        node($("inspect"), "pre", JSON.stringify(detail, null, 2));
        $("inspect").focus();
        $("inspect").scrollIntoView({block:"nearest"});
      };
    }
    show("shown", matches.length + " / " + entries.length + " 筆");
  }
  function reset() {
    entries = records(current(), $("view").value);
    show("filter", "");
    $("filter").add(new Option("全部", ""));
    for (const name of new Set(entries.map(r => r[2]))) $("filter").add(new Option(name, name));
    $("search").value = "";
    filter();
  }
  show("origin", {synthetic:"合成對照", private:"保留題評測", archive:"歷史重播"}[data.origin] + " · " + data.status);
  show("summary", "有效作答 " + data.valid + "/" + data.tasks + "　每組 " + data.scope.cases + " 案 · " +
       data.scope.steps + " 個操作　新模型測試 " + data.model_test);
  show("reviewer", "複核者　" + (data.reviewer || unknown));
  for (const g of data.groups) $("group").add(new Option(arm[g.arm] + " · 第 " + g.round + " 輪",g.label));
  $("group").onchange = () => { overview(current()); reset(); };
  $("view").onchange = $("clear").onclick = reset;
  $("filter").onchange = $("search").oninput = filter;
  $("group").onchange();
})();
