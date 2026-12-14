"""Standalone, offline plan inspector. All labels in supplied data are plain text."""
import json

if "." in __package__:
    from ..mutation.report import CSS
else:
    from mutation.report import CSS


STYLE = """
button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #dc8912}
input{font:inherit;max-width:100%;padding:6px 9px;accent-color:#006c61}input[type=checkbox]{width:18px;height:18px}
td.note{max-width:390px;min-width:190px;white-space:normal;text-align:left;overflow-wrap:anywhere}
.warning{color:#8c3b16;background:#fff1de;border-radius:7px;padding:10px}
#summary{margin:0}.card strong{font-variant-numeric:tabular-nums}tr.active{background:#e4f5f0}
#preview{background:#e8f5f6;padding:14px;border-radius:6px;border-left:4px solid #128785;margin:8px 0}
#preview.warning{background:#fff1de;border-color:#98380b}.bar{margin:4px 0;min-width:90px}
button.show{font-size:14px;padding:5px 9px}.bar.other span{background:#9e5423}td .bar{height:6px}
pre{max-height:14rem;overflow:auto}header small{overflow-wrap:anywhere}
"""

SCRIPT = r"""
const by = id => document.getElementById(id);
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
const join = values => values.length ? values.join('、') : '—';
const pct = r => !r ? 'NOT_RUN' : r.denominator ? r.numerator + '/' + r.denominator + ' · ' + r.percent + '%' : 'UNKNOWN';
function card(label, value) {
  const box = node('div', label, 'card');
  box.append(node('strong', value));
  by('cards').append(box);
}
function table(where, headings) {
  const parent = node('div', undefined, 'scroll'), el = node('table'), head = el.createTHead().insertRow();
  headings.forEach(h => head.append(node('th', h)));
  parent.append(el); where.append(parent);
  return el.createTBody();
}
function cell(tr, value, css) {
  const td = node('td', value, css); tr.append(td); return td;
}
function bar(tr, rate, cls) {
  const td = cell(tr, pct(rate));
  if (rate && rate.denominator) {
    const line = node('div', undefined, 'bar ' + cls), fill = node('span');
    fill.style.width = rate.percent + '%'; line.append(fill); td.append(line);
  }
}
function compare(d) {
  by('title').textContent = '精簡後還能抓到多少缺陷？';
  by('summary').textContent = d.observations_sha256 ? '選案已固定，另以保留突變評估。' : '僅重播已知突變。尚未讀取保留測試。';
  const box = by('main');
  box.append(node('h2','七組方案對照'), node('p','兩批 AI 案例來自不同設計任務。時間為合成估計。單案檢出指該已知突變只被一案抓到。'));
  const body = table(box, ['方案','案數','分鐘','已知突變','單案檢出','保留突變','保住原檢出','明細']);
  const details = by('detail');
  d.plans.forEach(p => {
    const tr = body.insertRow(); tr.dataset.plan = p.name;
    cell(tr,p.name); cell(tr,p.selected.length); cell(tr,p.minutes);
    bar(tr,p.known,''); cell(tr,p.singletons); bar(tr,p.holdout,'other'); cell(tr,pct(p.retained));
    const button = node('button','查看','show'); button.setAttribute('aria-label','查看 ' + p.name);
    cell(tr).append(button);
    button.onclick = () => {
      for (const row of body.rows) row.classList.toggle('active', row === tr);
      details.textContent = ''; details.dataset.current = p.name;
      details.append(node('h2',p.name + ' · ' + p.goal),node('p','來源批次 ' + p.batch),
        node('p','選用　' + join(p.selected)),node('p','已知漏測　' + join(p.lost)));
      if (p.holdout) {
        details.append(node('p','保留突變漏測　' + join(p.missed)),
          node('p','相對第一批完整案例流失　' + join(p.lost_vs_full)),
          node('p','相對第一批新增　' + join(p.new_vs_full)));
        const hits = table(details,['保留突變','檢出案例']);
        for (const [id,cases] of Object.entries(p.detected)) {
          const r = hits.insertRow(); cell(r,id); cell(r,join(cases),cases.length?'hit':'gap');
        }
      } else details.append(node('p','保留測試 NOT_RUN'));
    };
  });
  box.append(node('p','保住原檢出的分母為完整第一批抓到的保留突變。未知資料不計為通過。'));
  body.querySelector('button').click();
}
function planning(d) {
  by('title').textContent = '本輪保留哪些測試？';
  by('summary').textContent = d.status + ' · ' + d.goal + ' · ' + d.source.scope;
  const box = by('main'), detail = by('detail');
  card('候選案例',d.original_cases); card('原有目標覆蓋',pct(d.original.coverage));
  card('建議保留',d.selected ? d.selected.length : 'UNKNOWN');
  card('建議目標覆蓋',d.selected ? pct(d.coverage) : 'UNKNOWN');
  card('建議分鐘',d.estimated_minutes === null ? 'UNKNOWN' : d.estimated_minutes);
  box.append(node('h2','限制與來源'),node('p','案數上限 ' + (d.max_cases ?? '未設') + ' · 分鐘上限 ' + (d.minutes ?? '未設') +
    ' · 需保留 ' + join(d.forced)),node('p','不可選 ' + join(d.unavailable) + ' · 估時未知 ' + join(d.unknown_minutes)),
    node('p','原無對應 ' + join(d.original.unmapped)));
  if (d.source.selection_sha256) box.append(node('pre',JSON.stringify(d.source,null,2)));
  if (!d.selected) {
    box.append(node('p',d.reason,'warning')); detail.append(node('h2','無可採用的建議'),node('p','請先核對上述限制與資料。'));
    return;
  }
  box.append(node('p','建議新增缺口 ' + join(d.lost) + ' · 僅剩一案 ' + d.singletons),
    node('p',Object.entries(d.by_kind).map(([k,v]) => k + ' ' + pct(v)).join(' · ')));
  const preview = node('div'); preview.id = 'preview'; preview.setAttribute('aria-live','polite');
  const nav = node('nav'), query = node('input'), filter = node('select'), reset = node('button','還原建議');
  query.id='search'; query.placeholder='搜尋案例、目標或備註'; query.setAttribute('aria-label',query.placeholder);
  filter.id='filter'; filter.setAttribute('aria-label','篩選案例'); reset.id='reset';
  for (const [value,label] of [['','全部'],['chosen','試算保留'],['omit','試算省略'],['single','唯一支援'],['same','相同目標']]) {
    const o=node('option',label);o.value=value;filter.append(o);
  }
  nav.append(query,filter,reset);box.append(node('h2','逐案試算'),node('p','勾選只改下方試算。相同目標不保證操作或判準相同。試算欄的單獨支援項不含前置依賴的連帶影響。'),nav,preview);
  const body = table(box,['選用','案例','分鐘','建議原因','試算單獨支援','相同目標案例','目標與備註']);
  const reasons={UNAVAILABLE:'不可選',REQUIRED:'必測',PREREQUISITE:'前置',MINIMUM:'最低案數',SINGLE:'唯一支援',BACKUP:'增加備援',OMITTED:'省略'};
  const checks = new Map();
  for (const r of d.cases) {
    const tr=body.insertRow(), cb=node('input');cb.type='checkbox';cb.checked=r.selected;cb.disabled=d.unavailable.includes(r.id);
    cb.setAttribute('aria-label',r.id);tr.dataset.case=r.id;
    cell(tr).append(cb);cell(tr,r.id);cell(tr,r.minutes ?? 'UNKNOWN');cell(tr,reasons[r.reason]);
    const single=cell(tr);cell(tr,join(r.same_coverage));cell(tr,join(r.covers) + '　' + (r.note || ''),'note');
    checks.set(r.id,{cb,tr,single});
  }
  detail.append(node('h2','逐項核對'),node('p','未對應為原始缺口，流失為本輪缺口。存在多案不代表證據來源獨立。'));
  const matrix=table(detail,['目標','類型','至少','原有案例','試算保留','狀態']);
  function refresh() {
    const kept=new Set(d.cases.filter(c=>checks.get(c.id).cb.checked).map(c=>c.id));
    let unknown=false, cost=0, hit=0;
    const issues=[], single=new Map(), lost=[];
    for (const c of d.cases) {
      if (!kept.has(c.id)) continue;
      if (c.minutes == null) unknown=true; else cost+=Math.round(c.minutes*1000);
      for (const dep of c.requires || []) if (!kept.has(dep)) issues.push('缺前置 '+dep);
    }
    for (const i of d.required) if (!kept.has(i)) issues.push('缺必測 '+i);
    if (d.max_cases!==null && kept.size>d.max_cases) issues.push('超過案數');
    if (d.minutes!==null && (unknown || cost>Math.round(d.minutes*1000))) issues.push(unknown?'時間未知':'超過時間上限');
    matrix.textContent='';
    for (const t of d.targets) {
      const owners=t.original.filter(i=>kept.has(i));
      if (owners.length) hit++; else if (t.original.length) lost.push(t.id);
      if (owners.length===1) {
        if (!single.has(owners[0])) single.set(owners[0],[]);
        single.get(owners[0]).push(t.id);
      }
      if (owners.length<d.minimum[t.id]) issues.push('未達最低案數 '+t.id);
      const tr=matrix.insertRow(); tr.dataset.target=t.id;
      cell(tr,t.id);cell(tr,t.kind);cell(tr,d.minimum[t.id]);cell(tr,join(t.original),'note');cell(tr,join(owners),'note');
      cell(tr,owners.length===1?'單一':owners.length?'多案':t.original.length?'流失':'未對應',owners.length?'hit':'gap');
    }
    for (const c of d.cases) {
      const {tr,single:cell}=checks.get(c.id);
      cell.textContent=join(single.get(c.id)||[]);
      const f=filter.value, match=!f || (f==='chosen'&&kept.has(c.id)) || (f==='omit'&&!kept.has(c.id)) ||
        (f==='single'&&single.has(c.id)) || (f==='same'&&c.same_coverage.length);
      tr.hidden=!match || !tr.textContent.toLowerCase().includes(query.value.toLowerCase().trim());
    }
    preview.className=issues.length?'warning':'';
    preview.textContent='試算 '+kept.size+' 案 · '+(unknown?'UNKNOWN':cost/1000)+' 分鐘 · 目標 '+hit+'/'+d.targets.length+
      ' · 流失 '+join(lost)+' · '+(issues.length?join(issues):'符合已列限制');
  }
  for (const x of checks.values()) x.cb.onchange=refresh;
  filter.onchange=refresh;query.oninput=refresh;
  reset.onclick=()=>{query.value='';filter.value='';for(const c of d.cases) checks.get(c.id).cb.checked=c.selected;refresh()};
  refresh();
}
if (data.plans) compare(data); else planning(data);
"""


def render(data):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # JSON.parse keeps even keys such as __proto__ as data. No project HTML.
    literal = json.dumps(raw, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>測試案例集最佳化</title><style>{CSS}{STYLE}</style></head>
<body><main><header><small>TEST SUITE OPTIMIZATION　/　04 B</small><h1 id="title"></h1>
<p id="summary"></p></header><div id="cards" class="cards"></div>
<section id="main"></section><section id="detail"></section>
<p>僅供選案比較。省略案例仍屬原設計範圍。不得據此刪案、變更基線或核准放行。</p>
</main><script>const data=JSON.parse({literal});{SCRIPT}</script></body></html>
"""
