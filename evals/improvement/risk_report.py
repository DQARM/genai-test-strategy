"""One-file risk review, with no interpolated project data inside scripts."""
from html import escape
from .report import CSS, encode, ratio

VERDICTS = {
    "PROTECTED": ("提案符合已列條件", "仍需查核未列入的風險及實測證據。"),
    "REPAIR_AVAILABLE": ("原提案有缺口，可在預算內修補", "核對下方替換內容與未保留的輸入，再送人工審查。"),
    "BUDGET_SHORTFALL": ("預算不足", "請比對案數與時間選項，調整預算前不提供可採用清單。"),
    "UNSUPPORTED": ("缺少可用案例", "先解決設備、前置、資料或最低支援不足。增加時間未必有效。"),
    "INCOMPATIBLE": ("條件互相衝突", "同一輸入與設備只能選一個修訂。請合併必要斷言或補適用案例。"),
    "UNKNOWN_DURATION": ("時間待確認", "補上候選估時，才能核對時間上限。"),
    "LIMIT_EXCEEDED": ("尚未證明最低預算", "精確搜尋超限。請縮小候選集，保留全部必要目標。"),
}
FLAGS = {"MISSING_TARGET": "未滿足必要目標", "MISSING_CASE": "漏選必測案",
         "UNAVAILABLE_OR_PREREQUISITE": "案例或前置條件不可用", "CASE_CAP": "超出案數",
         "TIME_CAP": "超出時間", "UNKNOWN_DURATION": "缺估時"}
STATES = {"REGRESSION": "改寫後流失", "EXISTING_GAP": "原有缺口", "RECOVERED": "補回", "RETAINED": "保留"}
KINDS = {"defect": "歷史缺陷", "device": "設備", "risk": "風險", "condition": "條件",
         "acceptance": "驗收條件", "requirement": "需求", "mutation": "突變", "boundary": "邊界"}
SCOPES = {"DECLARED": "依提供的設計資料核對，沒有驗證外部判準或實測。",
          "PUBLIC_LAB": "計分器僅載入公開突變。另列規則和作答來源由提供者確認。",
          "EXPLORATORY": "已使用揭題後的保留資料。僅供探索，不可列為首次盲測。"}
STYLE = """
header{border-top-color:#48c7ad}.verdict{display:inline-block;border:1px solid #8fdacb;border-radius:6px;
padding:4px 9px;color:#bcf8ec;margin-bottom:10px;font-weight:600}
.meta{font-size:14px;color:#477183}.warn{padding:12px 14px;background:#fff2db;border-left:4px solid #bf7216}
.cards{grid-template-columns:repeat(auto-fit,minmax(min(175px,100%),1fr))}
.card strong{font-size:20px}td{white-space:normal;overflow-wrap:anywhere;min-width:85px}
a[data-jump]{display:inline-block;padding:2px 4px;margin:2px 3px;border-radius:4px;background:#e7f2f8}
#targets td:nth-child(2){text-align:left;min-width:160px}#targets td:first-child{min-width:116px}
nav{padding:10px 12px;margin:8px 0}nav label{margin-right:10px}
:target{outline:2px solid #00816e}summary b{margin-right:8px}
#records{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(335px,100%),1fr));gap:10px}
#records details{border:1px solid #dce8ef;border-radius:7px;padding:10px}
#records pre{margin:6px 0}#records summary{font-size:15px}
[hidden]{display:none!important}h3{font-size:16px;margin:14px 0 5px}small{font-size:13px}
"""
JS = """
const by = id => document.getElementById(id);
const rows = Array.from(document.querySelectorAll('[data-target]'));
function refresh(){
  let count = 0;
  for(const r of rows){
    r.hidden = (by('state').value && by('state').value !== r.dataset.state) ||
               (by('kind').value && by('kind').value !== r.dataset.kind);
    if(!r.hidden) count++;
  }
  by('shown').textContent = count + ' / ' + rows.length;
}
for(const id of ['state','kind']) by(id).addEventListener('change',refresh);
by('clear').addEventListener('click', () => {
  by('state').value = by('kind').value = ''; refresh();
});
function openCase(){
  const el = by(location.hash.slice(1));
  if(el && el.matches('details[data-case]')) { el.open = true; el.scrollIntoView(); }
}
document.querySelectorAll('[data-jump]').forEach(a => a.addEventListener('click', () => {
  if(a.hash === location.hash) openCase();
}));
window.addEventListener('hashchange',openCase);
refresh(); openCase();
"""


def value(n, missing="—"):
    if n is None:
        return missing
    return str(int(n)) if isinstance(n, float) and n.is_integer() else str(n)


def choices(field, title, values):
    yield f'<label>{title} <select id="{field}"><option value="">全部</option>'
    for k, v in values.items():
        yield f'<option value="{k}">{v}</option>'
    yield '</select></label>'


def content(data):
    ids = {row["id"]: "case-" + str(i) for i, row in enumerate(data["cases"])}

    def links(items):
        if items is None:
            return "無建議"
        return " ".join(f'<a data-jump href="#{ids[i]}">{escape(i)}</a>' for i in items) or "—"

    source = data["source"]
    b = data["budget"]
    status = data["status"]
    title, reason = VERDICTS[status]
    yield '<header><small>QA LAB　 /　 RISK-AWARE TEST CASE IMPROVEMENT</small>'
    yield f'<h1>風險感知的測試案例改善</h1><p>{escape(source["scope"])}</p>'
    yield f'<span class="verdict" id="verdict">{title}　{status}</span><p>{reason}</p>'
    yield f'<p>{source["mode"]} · {SCOPES[source["mode"]]}</p></header>'
    yield '<section><h2>原案與改寫的差異</h2><div class="cards">'
    for k, name in (("original", "原案"), ("proposed", "改寫"), ("recommendation", "供審查")):
        x = data[k]
        score = ratio(x["coverage"]) if x else "無建議"
        caption = (f'{x["count"]} 案 · {value(x["minutes"], "UNKNOWN")} 分鐘'
                   if x else '先處理缺口或預算')
        yield f'<div class="card">{name}達標目標<strong id="{k}">{score}</strong>{caption}</div>'
    n = data["transitions"].get("REGRESSION", 0)
    yield (f'<div class="card {"SURVIVED" if n else "KILLED"}">改寫後流失<strong id="loss">{n}</strong>'
           f'原有缺口仍在 {data["transitions"].get("EXISTING_GAP", 0)} 項</div></div>')
    for pool, series in data.get("detection", {}).items():
        label = "公開突變" if pool == "public" else "已開保留題"
        yield (f'<p>{label}檢出　{ratio(series["original"]["score"])} → {ratio(series["proposed"]["score"])}'
               f'　改寫後漏掉 {encode(series["proposed"]["missed"])}</p>')
    yield '<p>分母為明列的保護目標，達到各自的最低支援案數才計入。不得據此刪案、認定產品通過或放行。</p>'
    yield f'<p>提案未沿用的原案　{links(data["removed_original"])}</p>'
    yield f'<p>提案全案　{links(data["proposed"]["ids"])}</p>'
    for field, label in (("blocked", "受阻或前置未選"), ("missing_required", "漏選必測案")):
        if data["proposed"][field]:
            yield f'<p>{label}　{links(data["proposed"][field])}</p>'
    if data["proposed"]["flags"]:
        yield '<p class="warn">提案問題　' + ' · '.join(FLAGS[f] for f in data["proposed"]["flags"]) + '</p>'
    if data["recommendation"]:
        yield f'<p>供審查的執行順序　{links(data["recommendation"]["ids"])}</p>'
        yield f'<p>相對提案加回或新增　{links(data["add"])}　暫不採用　{links(data["omit"])}</p>'
    yield '</section><section><h2>最低預算與可行組合</h2>'
    yield (f'<p>本輪上限　{value(data["max_cases"], "未設")} 案 · {value(data["minutes"], "未設")} 分鐘。'
           '案數和時間的最低值可能來自不同方案。</p><div class="cards">')
    for key, label in (("minimum_cases", "最少案數"), ("minimum_minutes", "最少分鐘"),
                       ("extra_cases", "維持時間上限，需增幾案"), ("extra_minutes", "維持案數上限，需增幾分鐘")):
        yield f'<div class="card">{label}<strong id="{key}">{value(b[key])}</strong></div>'
    yield '</div><small>「—」代表未設該限制、資料未知，或單獨調整此項仍無解。下表是成本取捨，未自動擴大預算。</small>'
    for field, label in (("unknown_minutes", "缺估時"), ("blocked_required", "必測案不可用"),
                         ("unavailable", "不可用或前置受阻"), ("unsupported", "支援不足")):
        if b[field]:
            yield f'<p class="warn">{label}　{encode(b[field])}</p>'
    if b["status"] not in ("FEASIBLE", "BUDGET_SHORTFALL"):
        yield f'<p>預算分析　{b["status"]}</p>'
    if b["frontier"]:
        yield '<div class="scroll"><table><thead><tr><th>案數</th><th>分鐘</th><th>達成條件的組合</th></tr></thead><tbody>'
        for row in b["frontier"]:
            yield f'<tr data-option><td>{row["count"]}</td><td>{value(row["minutes"], "UNKNOWN")}</td><td>{links(row["ids"])}</td></tr>'
        yield '</tbody></table></div>'
    yield '</section><section id="review"><h2>必要條件與支持案例</h2><nav>'
    yield from choices("state", "狀態", STATES)
    yield from choices("kind", "類型", KINDS)
    yield '<button id="clear">清除篩選</button><output id="shown"></output></nav>'
    yield ('<div class="scroll"><table id="targets"><thead><tr><th>目標／類型</th><th>依據與最低案數</th>'
           '<th>狀態</th><th>原案</th><th>改寫</th><th>供審查</th></tr></thead><tbody>')
    for r in data["targets"]:
        state, kind = r["state"], r["kind"]
        style = "gap" if state in ("REGRESSION", "EXISTING_GAP") else "hit"
        yield (f'<tr data-target data-state="{state}" data-kind="{kind}"><td>{escape(r["id"])}<br>'
               f'<small>{KINDS[kind]}</small></td><td>{escape(r["basis"])} · 至少 {r["threshold"]} 案')
        if r.get("rules"):
            yield f'<details><summary>規則</summary><pre>{encode(r["rules"])}</pre></details>'
        yield f'</td><td class="{style}">{STATES[state]}</td>'
        for part in ("original", "proposed", "remaining"):
            yield f'<td>{links(r[part])}</td>'
        yield '</tr>'
    yield '</tbody></table></div></section><section><h2>逐案依據</h2><div id="records">'
    for c in data["cases"]:
        cid = c["id"]
        yield (f'<details data-case id="{ids[cid]}"><summary><b>{escape(cid)}</b>'
               f'{"候選" if c["eligible"] else "不可用"} · {value(c.get("minutes"), "UNKNOWN")} 分鐘</summary>')
        if c.get("note"):
            yield f'<p>{escape(c["note"])}</p>'
        if c.get("requires"):
            yield f'<p>前置　{links(c["requires"])}</p>'
        for key, text in (("input", "輸入"), ("expect", "預期"), ("device", "設備"),
                          ("covers", "目標對應"), ("conflicts", "預期衝突")):
            if c.get(key):
                yield f'{text}<pre>{encode(c[key])}</pre>'
        yield '<a href="#review">回到條件</a></details>'
    yield '</div></section><section><h2>核對來源</h2><pre>' + encode(source) + '</pre></section>'


def render(data):
    return "".join(['<!doctype html><html lang="zh-Hant"><meta charset="utf-8">',
                    '<meta name="viewport" content="width=device-width,initial-scale=1">',
                    '<title>風險感知的測試案例改善</title><style>', CSS, STYLE, '</style><body><main>',
                    *content(data), '</main><script>', JS, '</script></body></html>'])
