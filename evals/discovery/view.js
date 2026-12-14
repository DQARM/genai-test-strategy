(() => {
  "use strict";
  const by = id => document.getElementById(id);
  const data = JSON.parse(by("data").textContent), model = data.model;
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  const button = (label, run) => {
    const b = node("button", label, "light");
    b.addEventListener("click", run);
    return b;
  };
  const json = x => JSON.stringify(x, null, 2);
  const list = a => a.length ? a.join("、") : "—";
  const ratio = v => v.numerator + "/" + v.denominator + " · " + (v.percent == null ? "UNKNOWN" : v.percent + "%");
  const keys = data.factor_order;
  const rows = new Map(data.matrix.concat(data.excluded).map(r => [r.id, r]));
  const points = new Map(data.boundary.map(r => [r.id, r]));
  const issues = data.masked;
  const titles = {matrix:"完整組合", combinations:data.strength+" 因子組合", boundary:data.depth+" 值邊界",
                  pairs:"同條件跨界", assertions:"逐案斷言", excluded:"排除依據"};
  const hints = {
    matrix:"以完整的可行組合為分母。每個數值分區由左端點代表，未選到的條件仍會列出。",
    combinations:"只計可延伸為可行完整組合的投影，重複出現只算一次。低階組合齊全仍可能漏掉多項條件同時成立的情境。",
    boundary:"同一分區內分別檢查端點，三值模式加查相鄰值。其他因子固定到同一分區，顯示該分區的代表值。",
    pairs:"範例列出分區代表值。跨過切點時，其餘實際輸入必須逐一相同。若某欄不變，另一欄卻改變，單看不變的欄位可能漏掉錯誤。",
    assertions:"缺欄位、預期值不符和規格未定分開列。斷言是案例中的預期，這裡沒有執行產品。",
    excluded:"僅排除有明列依據的條件。未確認的判準保留在完整組合中。"
  };
  let stage = "proposed", page = 0, selected;
  const levels = (key, x) => {
    const spec = model.factors[key];
    if (spec.values) return JSON.stringify(x);
    const next = spec.cuts.find(n => n > x);
    const end = next === undefined ? spec.max : next - spec.step;
    return x + (end === x ? "" : "–"+end) + " "+spec.unit;
  };
  const context = (obj, raw=false) => Object.keys(obj).map(k =>
    k+"="+(raw ? JSON.stringify(obj[k]) : levels(k,obj[k]))).join(" · ");
  const lost = r => r.check_change === "LOST" || r.input_change === "LOST";
  const state = s => !s.hit ? (s.split ? "兩側背景不同" : "缺輸入") : s.complete ? "已核對" : "核對不足";
  const movement = r => r.input_change === "LOST" ? "失去輸入" : r.check_change === "LOST" ? "失去完整斷言" :
    r.input_change === "GAINED" ? "新增輸入" : r.check_change === "GAINED" ? "補回斷言" : "";
  const unresolved = r => r.conflicts.length || r.unknown.length;
  const detail = obj => {
    by("detail").textContent = json(obj);
    by("record").open = true;
    by("record").scrollIntoView({block:"start"});
  };
  function record(stage, id) {
    const item = data.cases[stage][id];
    detail({stage, item, decision:rows.get(item.cell)});
  }
  function inspect(id) {
    const r = rows.get(id), box = by("inspect");
    selected=id;
    box.textContent="";
    box.append(node("h3",id+"　"+context(r.levels)));
    if(r.exclusions) {
      box.append(node("p","已排除　"+model.exclude.filter(e=>r.exclusions.includes(e.id)).map(e=>e.id+" "+e.basis).join(" · ")));
      return;
    }
    const linked = new Set(Object.values(r.sources).flat());
    box.append(node("p","已確認預期　"+JSON.stringify(r.expect)));
    box.append(node("p","依據　"+list(model.rules.filter(e=>linked.has(e.id)).map(e=>e.id+" "+e.basis)),"muted"));
    if(unresolved(r)) box.append(node("p","規格待釐清　缺少 "+list(r.unknown)+"　衝突 "+list(r.conflicts)));
    for(const s of ["original","proposed"]) {
      const p=node("div",(s==="original"?"原案":"提案")+"　"+state(r[s])+"　");
      for(const cid of r[s].ids) p.append(button(cid,()=>record(s,cid)));
      box.append(p);
    }
  }
  function grid() {
    const table = by("grid");
    table.textContent="";
    if(rows.size>240) {
      by("legend").textContent="超過 240 格，請在下方分頁查看全部組合及排除依據。";
      return;
    }
    const axis=keys[0], axisSpec=model.factors[axis];
    const bins=axisSpec.values || [axisSpec.min,...axisSpec.cuts];
    const columns=rows.size/bins.length;
    const head=table.createTHead().insertRow(), body=table.createTBody();
    head.append(node("th",axis));
    for(let i=1;i<=columns;i++) {
      const labels=Object.assign(Object.create(null),rows.get("C"+String(i).padStart(4,"0")).levels);
      delete labels[axis];
      head.append(node("th",context(labels)||"完整組合"));
    }
    bins.forEach((value,x)=>{
      const tr=body.insertRow();
      tr.append(node("th",levels(axis,value)));
      for(let y=1;y<=columns;y++) {
        const id="C"+String(x*columns+y).padStart(4,"0"), r=rows.get(id);
        const b=button("",()=>{inspect(id);by("inspect").scrollIntoView({block:"nearest"});});
        b.dataset.cell=id;
        if(r.exclusions) {b.textContent="已排除";b.className="excluded";}
        else {
          const now=r[stage], move=stage==="proposed"?movement(r):"";
          b.className=move && lost(r)?"loss":unresolved(r)?"warn":move?"gain":now.complete?"good":"";
          const msg=now.ids.length ? list(now.ids.slice(0,2))+(now.ids.length>2?" …":"") : "";
          b.textContent=(move ? move+" · ":"")+(unresolved(r)?"規格待確認":state(now))+(msg?"\n"+msg:"");
        }
        tr.insertCell().append(b);
      }
    });
    by("legend").textContent="點選格子查看依據與案號。流失與新增以提案對照原案。排除項目未計入分母。";
  }
  function choose(key, flag="all") {
    by("view").value=key;by("filter").value=flag;by("search").value="";
    redraw();by("review").scrollIntoView({block:"start"});
  }
  function overview() {
    by("old").setAttribute("aria-pressed",String(stage==="original"));
    by("new").setAttribute("aria-pressed",String(stage==="proposed"));
    const stats=data.totals[stage], holder=by("cards");
    holder.textContent="";
    for(const key of ["matrix","combinations","boundary","pairs","assertions"]) {
      const metric=stats[key], b=button(titles[key],()=>choose(key));
      b.className="card"; b.dataset.metric=key;
      b.append(node("strong",ratio(metric.complete||metric)));
      b.append(node("small",metric.hit ? "有輸入 "+metric.hit.numerator+"/"+metric.hit.denominator :
                    "核對不足 "+stats.weak.length+" 案"));
      holder.append(b);
    }
    const summary=by("summary");
    summary.textContent=(stage==="original"?"原案":"提案")+" "+stats.cases+" 案　";
    summary.append(button("完整斷言流失 "+data.lost.matrix.check_change.length,()=>choose("matrix","lost")),
                   button("遮蔽候選 "+issues.length,()=>choose("pairs","masked")),
                   button("規格待確認 "+data.spec_gaps.length,()=>choose("matrix","spec")),
                   button("排除 "+data.excluded.length,()=>choose("excluded")));
    grid();
    inspect(selected || data.lost.matrix.check_change[0] || data.spec_gaps[0] || rows.keys().next().value);
    redraw();
  }
  function describe(view,r) {
    if(view==="assertions") {
      const advice=[];
      if(r.missing.length) advice.push("缺斷言 "+list(r.missing));
      if(r.mismatch.length) advice.push("預期不符 "+list(r.mismatch));
      if(r.unresolved.length) advice.push("規格待確認 "+list(r.unresolved));
      return [context(r.input,true),advice.join(" · ") || "已核對 "+list(r.checked)];
    }
    if(view==="excluded") return [context(r.levels),model.exclude.filter(x=>r.exclusions.includes(x.id)).map(x=>x.id+" "+x.basis).join(" · ")];
    if(view==="pairs"){
      const a=points.get(r.left), b=points.get(r.right);
      const msgs=[];
      if(r.masked_by.length) msgs.push("遮蔽候選　"+list(r.masked_by)+" 不變");
      if(r.changed.length) msgs.push("應改變 "+list(r.changed));
      if(r.unknown.length) msgs.push("規格待確認 "+list(r.unknown));
      if(!r[stage].hit) msgs.push("其餘輸入固定，補兩側對照");
      return [context(a.example,true)+" → "+r.factor+"="+b.value,msgs.join(" · ") || "核對跨界行為"];
    }
    const cell=view==="matrix"?r:view==="boundary"?rows.get(r.cell):null;
    const desc=view==="boundary"?context(r.example,true):context(r.levels);
    if(cell && unresolved(cell)) return [desc,"待確認 "+list(cell.unknown.concat(cell.conflicts))];
    return [desc,!r[stage].hit?"確認適用性後補案":!r[stage].complete?"查看缺少或不符的欄位":"同案有完整斷言"];
  }
  function redraw(){page=0;render();}
  function render(){
    const view=by("view").value, filter=by("filter").value, query=by("search").value.toLowerCase().trim();
    const isCase=view==="assertions", excluded=view==="excluded";
    const all=isCase?Object.values(data.cases[stage]):data[view];
    const visible=all.filter(r=>{
      const active=isCase?r:r[stage];
      const ok=filter==="all" || (filter==="open" && active && !active.complete) ||
          (filter==="lost" && lost(r)) || (filter==="gained" && (r.check_change==="GAINED" || r.input_change==="GAINED")) ||
          (filter==="masked" && r.masked_by && r.masked_by.length) || (filter==="split" && active && active.split) ||
          (filter==="spec" && ((r.conflicts && unresolved(r)) || (r.unresolved && r.unresolved.length) || (r.unknown && r.unknown.length)));
      return ok && (!query || (describe(view,r).join(" ")+JSON.stringify(r)).toLowerCase().includes(query));
    });
    const shown=visible.slice(page*40,(page+1)*40), table=by("list");
    table.textContent="";
    by("hint").textContent=hints[view];by("shown").textContent=visible.length+" / "+all.length;
    const header=table.createTHead().insertRow();
    const titles=["定位","輸入或條件",...(isCase?["已核對"]:excluded?[]:["原案","提案","變化"]),"需核對事項"];
    for(const title of titles) header.append(node("th",title));
    const body=table.createTBody();
    for(const r of shown) {
      const tr=body.insertRow(), [desc,note]=describe(view,r);
      tr.dataset.row=r.id;tr.dataset.loss=String(lost(r));
      tr.insertCell().append(button(r.id,()=>{
        if(isCase) record(stage,r.id);
        else if(view==="matrix"||excluded) {inspect(r.id);by("inspect").scrollIntoView({block:"nearest"});}
        else if(view==="pairs") detail({pair:r,left:points.get(r.left),right:points.get(r.right),
          decisions:[rows.get(points.get(r.left).cell),rows.get(points.get(r.right).cell)]});
        else detail(r.cell?{probe:r,decision:rows.get(r.cell)}:r);
      }));
      tr.insertCell().textContent=desc;
      if(isCase) tr.insertCell().textContent=list(r.checked);
      else if(!excluded){
        for(const s of ["original","proposed"]){
          const el=tr.insertCell(), side=r[s];
          el.textContent=state(side);
          const ids=side.ids || side.left.concat(side.right);
          for(const cid of ids.slice(0,3)) el.append(button(cid,()=>record(s,cid)));
          if(ids.length>3) el.append(node("span"," 共 "+ids.length+" 案"));
        }
        tr.insertCell().textContent=movement(r)||"—";
      }
      tr.insertCell().textContent=note;
    }
    if(!visible.length) {
      const td=body.insertRow().insertCell();
      td.colSpan=titles.length;td.textContent="無符合項目，請核對篩選條件與分析範圍。";
    }
    by("pages").hidden=visible.length<=40;
    by("prev").disabled=page===0;by("next").disabled=(page+1)*40>=visible.length;
    by("page").textContent=(page+1)+" / "+Math.ceil(visible.length/40);
  }
  by("verdict").textContent=({COVERED:"模型內達標",REVIEW:"待審查",NO_SCOPE:"無可行範圍"})[data.status]+" · "+data.status;
  by("scope").textContent=model.scope+"　／　"+model.basis;
  by("model").textContent=json({model,source:data.source});
  for(const [k,v] of Object.entries(titles)) by("view").add(new Option(v,k));
  for(const [k,v] of Object.entries({all:"全部",open:"缺輸入或核對不足",lost:"比原案流失",gained:"新增或補回",
      masked:"遮蔽候選",spec:"規格待確認",split:"跨界背景不同"})) by("filter").add(new Option(v,k));
  by("view").onchange=()=>{by("filter").value="all";redraw();};
  by("filter").onchange=by("search").oninput=redraw;
  by("clear").onclick=()=>{by("filter").value="all";by("search").value="";redraw();};
  by("prev").onclick=()=>{--page;render();};
  by("next").onclick=()=>{++page;render();};
  for(const [id,value] of [["old","original"],["new","proposed"]])
    by(id).onclick=()=>{stage=value;by("record").open=false;overview();};
  overview();
})();
