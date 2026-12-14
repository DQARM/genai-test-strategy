"""Offline HTML for the mutation evaluator. All dynamic content is text or escaped attributes."""
from html import escape
import json


NAMES = {"fees": "置物櫃費率", "sorter": "包裹分流", "links": "四路傳輸", "panel": "控制面板"}
ORIGINS = {"blind": "獨立設計", "informed": "看到結果後補測", "prefix": "依序截取",
           "status-only": "只查狀態碼", "synthetic": "合成對照", "unknown": "來源未知"}
LABELS = {"KILLED": "抓到", "SURVIVED": "漏測", "EQUIVALENT": "等價", "NOT_RUN": "未跑",
          "INVALID_BASELINE": "原案失敗", "ERROR": "錯誤"}
GAPS = {"INPUT_GAP": "需補輸入或操作序列", "UNASSERTED_OUTPUT": "已有差異，需補欄位斷言"}
CSS = """
*{box-sizing:border-box}body{margin:0;background:#eef3f6;color:#15364b;font:15px/1.55 'Segoe UI','Noto Sans CJK TC','Microsoft JhengHei',sans-serif}
main{max-width:1180px;margin:0 auto;padding:22px}header,section,nav{background:white;padding:20px 24px;margin:0 0 16px;border:1px solid #d9e4e8;border-radius:12px}
header{background:#113549;color:white;border-top:5px solid #53cbbb}h1,h2,p{margin:0 0 8px}h1{font-size:26px}h2{font-size:19px}
header small{color:#a5f0dd;font-size:14px;letter-spacing:.07em}header p{margin:4px 0;color:#d6e9f1}
.flex{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px}.number{font-size:31px;font-weight:700}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:9px;margin:16px 0 10px}
.card{padding:12px 14px;background:#f0f5f8;border-radius:8px;font-size:13px}.card strong{display:block;font-size:24px}
.KILLED{color:#00675d;background:#daf4ec}.SURVIVED,.INVALID_BASELINE,.ERROR{color:#882e0e;background:#ffebd9}
.pill{display:inline-block;font-size:13px;padding:3px 7px;border:1px solid;border-radius:5px;font-weight:600}
summary,a{color:#125d83;cursor:pointer}details{padding:9px 0;border-top:1px solid #e1e9ee;scroll-margin-top:15px}
select,button{max-width:100%;border:1px solid #849eae;border-radius:6px;background:white;color:#15364b;padding:6px 11px;font:inherit}
button{background:#145b76;color:white;cursor:pointer}nav{display:flex;align-items:center;flex-wrap:wrap}nav>*{margin:4px 16px 4px 0}
.scroll{overflow:auto;margin:12px 0}table{border-collapse:collapse;white-space:nowrap;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{padding:7px 10px;text-align:center;border:1px solid #dbe5eb}th{background:#edf4f7}td:first-child,th:first-child{text-align:left}
td.hit{color:#00675d;background:#d9f5eb;font-weight:700}td.gap{background:#fff0dc;color:#832b0d}
pre{background:#f3f7fa;padding:12px;white-space:pre-wrap;font-size:13px}pre,p,summary,code{overflow-wrap:anywhere}
.trace{margin:9px 0;padding-left:12px;border-left:3px solid #88bec8}.bar{background:#edf3f6;border-radius:6px;overflow:hidden;height:9px}
.bar span{display:block;background:#15857e;height:100%}.chart{display:grid;grid-template-columns:repeat(auto-fit,minmax(114px,1fr));gap:13px;margin:12px 0}
.chart strong{display:block;font-size:17px;margin:2px 0 6px}.chart small{color:#476577}
@media(max-width:580px){main{padding:8px}header,section,nav{padding:14px}h1{font-size:23px}}
"""
SCRIPT = """
const state = document.querySelector('#state'), product = document.querySelector('#product');
function refresh() {
  let visible = 0;
  for (const block of document.querySelectorAll('[data-product]')) {
    const enabled = !product.value || product.value === block.dataset.product;
    let count = 0;
    for (const row of block.querySelectorAll('tr[data-state]')) {
      const show = enabled && (!state.value || row.dataset.state === state.value);
      row.hidden = !show;
      document.getElementById(row.dataset.detail).hidden = !show;
      if (show) count++;
    }
    block.hidden = !count;
    visible += count;
  }
  document.querySelector('output').textContent = '顯示 ' + visible + ' 個突變';
}
product.onchange = state.onchange = refresh;
document.querySelector('#reset').onclick = () => {state.value = product.value = ''; refresh()};
for (const a of document.querySelectorAll('a[href^="#"]')) {
  a.onclick = () => {document.getElementById(a.hash.slice(1)).open = true};
}
refresh();
"""


def encoded(data):
    return escape(json.dumps(data, ensure_ascii=False, sort_keys=True))


def metric(value):
    percent = "UNKNOWN" if value["percent"] is None else f'{value["percent"]:g}%'
    return f'{value["numerator"]}/{value["denominator"]} · {percent}'


def product_section(block):
    name = escape(block["product"])
    title = NAMES[name]
    cases = block["cases"]
    rows = block["rows"]
    yield (f'<section data-product="{name}"><div class="flex"><h2>{title} · {name}</h2>'
           f'<b>{metric(block["summary"]["score"])}</b></div>'
           f'<p>{len(cases)} 案 · 完整輸入域 {block["domain_size"]:,} 組</p>')
    if block["invalid_cases"]:
        yield '<p class="INVALID_BASELINE">正常版斷言失敗，整組暫停計分 ' + encoded(block["invalid_cases"]) + '</p>'
    yield '<details class="baseline"><summary>案例、預期與正常版實際回覆</summary>'
    for case, obs in zip(cases, block["baseline"], strict=True):
        yield (f'<div class="trace"><b>{escape(case["id"])}</b> {escape(case["purpose"])}'
               f'<pre>{encoded(case)}\n{encoded(obs)}</pre></div>')
    yield '</details><div class="scroll"><table><thead><tr><th>突變</th><th>結果</th>'
    for case in cases:
        yield f'<th>{escape(case["id"])}</th>'
    yield '</tr></thead><tbody>'
    for row in rows:
        key, status = escape(row["id"]), escape(row["status"])
        yield (f'<tr data-state="{status}" data-detail="{key}"><td><a href="#{key}">{key}</a> '
               f'{escape(row["change"])}</td><td class="{status}">{status}</td>')
        observations = row.get("observations", [])
        for index in range(len(cases)):
            if not observations:
                yield '<td>?</td>'
            elif observations[index]["failed"]:
                yield '<td class="hit">抓到</td>'
            elif observations[index]["changed"]:
                yield '<td class="gap">漏判</td>'
            else:
                yield '<td>—</td>'
        yield '</tr>'
    yield '</tbody></table></div>'
    for row in rows:
        key, status = escape(row["id"]), escape(row["status"])
        note = GAPS.get(row.get("gap"), "、".join(row.get("killed_by", [])))
        yield (f'<details id="{key}" class="mutant"><summary>{key} · '
               f'<span class="pill {status}">{status}</span> {escape(note)}</summary>')
        if "error" in row:
            yield f'<p>{escape(row["error"])}</p>'
        else:
            yield f'<p>{escape(row["change"])}。規定輸入域有 {row["differing_inputs"]:,} 組回覆與正常版不同。</p>'
            if row["witness"]:
                yield '<p>可區辨的輸入範例，僅供後續補測，未自動納入原案例。</p><pre>' + encoded(row["witness"]) + '</pre>'
            for case, obs, base in zip(cases, row["observations"], block["baseline"], strict=True):
                if obs["changed"]:
                    trace = {"input": case["input"], "expect": case["expect"], "original": base["observed"],
                             "mutant": obs["observed"], "failed": obs["failed"], "changed": obs["changed"]}
                    yield f'<div class="trace">{escape(case["id"])}<pre>{encoded(trace)}</pre></div>'
        yield '</details>'
    yield '</section>'


def render(report):
    metrics = report["summary"]
    origin = escape(report["provenance"]["origin"])
    counts = metrics["counts"]
    tag = ORIGINS[origin] + " / " + origin
    parts = [f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>突變測試 · 案例檢出能力</title><style>{CSS}</style><main>
<header><small>MUTATION TESTING　/　合成產品</small>
<div class="flex"><h1>案例能抓到哪些產品缺陷？</h1><div id="score" class="number">{metric(metrics["score"])}</div></div>
<p>{escape(report["status"])}　·　{tag}　·　{report["cases"]} 個案例　·　有效執行覆蓋 {metric(metrics["coverage"])}</p>
<p>分母只含已執行的非等價突變。請一併檢查排除項目。此結果不能推估產品缺陷率或取代放行審查。</p></header>
<section><h2>突變判定</h2><div class="cards">"""]
    parts.extend(f'<div class="card {k}">{LABELS[k]}<strong data-count="{k}">{n}</strong>{k}</div>'
                 for k, n in counts.items())
    parts.append('</div>')
    if "before" in report:
        parts.append('<p>補測前 ' + metric(report["before"]["summary"]["score"])
                     + '　額外抓到 ' + encoded(report["newly_killed"]) + '。補測已知悉結果。</p>')
    if origin == "status-only":
        parts.append('<p>負向對照。保留原輸入，只檢查 status，其他欄位即使改變也不會判錯。</p>')
    if report["curve"]:
        parts.append('<h2>依交付順序逐步加入案例</h2><div class="chart">')
        for point in report["curve"]:
            value = point["score"]
            parts.append(f'<div><small>每組前 {point["limit"]} 案 · 共 {point["cases"]} 案</small>'
                         f'<strong>{metric(value)}</strong><div class="bar">'
                         f'<span style="width:{value["percent"] or 0}%"></span></div></div>')
        parts.append('</div>')
    metadata = {k: report[k] for k in ("provenance", "suite_sha256", "source_sha256", "supplement_sha256", "inputs")
                if k in report}
    parts.append('<details><summary>設計來源及輸入指紋</summary><pre>'
                 + escape(json.dumps(metadata, ensure_ascii=False, indent=2)) + '</pre></details></section>')
    parts.append('<nav><label>產品 <select id="product"><option value="">全部</option>')
    parts.extend(f'<option value="{k}">{v}</option>' for k, v in NAMES.items())
    parts.append('</select></label><label>結果 <select id="state"><option value="">全部</option>')
    parts.extend(f'<option>{k}</option>' for k in counts)
    parts.append('</select></label><button id="reset">清除篩選</button><output aria-live="polite"></output></nav>'
                 '<p>點突變編號核對證據。抓到＝斷言失敗，漏判＝回覆有變但未檢查，—＝回覆相同，?＝無法計分。</p>')
    for block in report["products"]:
        parts.extend(product_section(block))
    parts.append(f'</main><script>{SCRIPT}</script></html>')
    return "\n".join(parts)
