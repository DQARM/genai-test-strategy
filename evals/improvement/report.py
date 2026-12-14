"""Self-contained, text-escaped evidence report for the improvement experiment."""
from html import escape as esc
import json

if "." in __package__:
    from ..mutation.report import CSS, NAMES
else:
    from mutation.report import CSS, NAMES

LABELS = {"review": "只看規格", "feedback": "另給漏測提示", "first": "改寫前"}
STYLES = """
header a{color:#bef9ef}h2{font-size:20px}h3{margin:12px 0 6px}
.meta{display:flex;gap:9px;flex-wrap:wrap;align-items:center}
.meta span{margin-right:6px;border:1px solid #6696a7;border-radius:6px;padding:3px 9px}
.meta strong{color:#b7f2df}.note{background:#fff4e5;border-left:4px solid #cb762f;padding:10px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(315px,100%),1fr));gap:10px}
.grid pre{margin:3px 0 8px}.row{padding:10px 0;border-top:1px dashed #c8d6df}
summary{font-weight:bold}details[open]>summary{margin-bottom:8px}
.idx{font:13px monospace;letter-spacing:1px;color:#42718a}small{font-size:13px}
nav{position:sticky;top:0;z-index:1;padding:8px 15px}details{scroll-margin-top:130px}
:target{outline:2px solid #259b8b}p,code{overflow-wrap:anywhere}td b{font-variant-numeric:tabular-nums}
@media(max-width:660px){nav{position:static}details{scroll-margin-top:8px}}
@media print{nav{display:none}.scroll{overflow:visible}table{white-space:normal;font-size:11px}}
"""
JS = """
const by = id => document.getElementById(id);
const records = [...document.querySelectorAll('details[data-task]')];
const filters = ['arm','product','kind'].map(by);
function filter() {
  let n = 0;
  for (const row of records) {
    row.hidden = !filters.every(f => !f.value || row.dataset[f.id].split(' ').includes(f.value));
    if (!row.hidden) ++n;
  }
  by('count').textContent = n + ' / ' + records.length;
}
function clearAll() { filters.forEach(f => f.value = ''); filter(); }
filters.forEach(f => f.addEventListener('change', filter));
by('clear').addEventListener('click', clearAll);
function jump(){
  const dest = by(location.hash.slice(1));
  if (!records.includes(dest)) return;
  clearAll();
  dest.open = true;
  dest.scrollIntoView();
}
window.addEventListener('hashchange', jump);
document.querySelectorAll('a[data-link]').forEach(a => a.addEventListener('click', () => {
  if (a.hash === location.hash) jump();
}));
filter(); jump();
"""


def encode(value):
    return esc(json.dumps(value, ensure_ascii=False, separators=(", ", ": ")))


def ratio(value):
    if not value or value["percent"] is None:
        return "UNKNOWN"
    return f"{value['numerator']}/{value['denominator']} · {value['percent']:g}%"


def title(key):
    name, _, index = key.partition("-")
    return LABELS[name] + (f" 第 {index} 輪" if index else "")


def label(item):
    return f"{item['arm']}-{item['round']}"


def link(item):
    return f'<a data-link href="#{item["key"]}">{NAMES[item["product"]]} {item["key"]}</a>'


def table(report):
    yield '<section id="scores"><span class="idx">01 / DETECTION</span><h2>改寫後，新抓到多少、又失去多少？</h2>'
    yield ('<p>公開題用來觀察已知缺口，保留題另行計分。新增與退步都以改寫前為準，'
           '同一缺陷只計一次。點選產品可查看原案、改寫理由與實際斷言。</p>')
    yield '<div class="scroll"><table><thead><tr><th>設計</th><th>公開題</th><th>新增 / 退步</th>'
    yield '<th>保留題</th><th>新增 / 退步</th><th>保留原檢出</th><th>改動輸入</th></tr></thead><tbody>'
    for key in report["known"]["results"]:
        group = [a for a in report["answers"] if label(a) == key]
        yield f'<tr data-design="{key}"><td><b>{title(key)}</b></td>'
        for pool in ("known", "holdout"):
            result = report[pool]["results"][key]["overall"] if report[pool] else None
            if result:
                delta = ("—" if key == "first" else
                         f'+{len(result["gained"])} / −{len(result["lost"])}')
                yield f'<td class="{pool}"><b>{ratio(result["score"])}</b></td>'
                yield f'<td class="{"gap" if result["lost"] else "hit"}">{delta}</td>'
            else:
                yield f'<td class="{pool}">{"UNKNOWN" if report[pool] else "NOT_RUN"}</td><td>—</td>'
        retention = ratio(result["preservation"]) if result else "—"
        edited = sum(d["changed"] for a in group for d in a.get("diff", []))
        amount = "—" if not group else str(edited) if all(a["status"] == "VALID" for a in group) else "UNKNOWN"
        yield f'<td>{retention}</td><td>{amount}</td></tr>'
    yield '</tbody></table></div>'
    for arm in report["known"]["results"]:
        if arm != "first":
            links = " · ".join(link(a) for a in report["answers"] if label(a) == arm)
            yield f'<p><strong>{title(arm)}</strong>　{links}</p>'
    yield '</section>'
    yield '<section><span class="idx">02 / PAIRED</span><h2>提供漏測提示，效果有差嗎？</h2>'
    if not report["holdout"]:
        yield '<p>保留題 NOT_RUN，無法評估未曝光缺陷。</p>'
    for pool, name in (("known", "公開"), ("holdout", "保留")):
        if report[pool]:
            for pair in report[pool]["paired"]:
                v = pair["comparison"]
                text = (f'兩組都抓到 {len(v["both"])}，只有規格組 {len(v["review_only"])}，'
                        f'只有提示組 {len(v["feedback_only"])}，兩組皆漏 {len(v["neither"])}'
                        if v else "UNKNOWN")
                yield f'<p data-pair="{pool}"><b>{name} · 第 {pair["round"]} 輪</b>　{text}</p>'
    yield '<small>同批題目重複觀察，輪次沒有增加獨立缺陷數。UNKNOWN 代表該組資料不完整。</small></section>'


def record(item, repair):
    key, status = item["key"], item["status"]
    evidence = item.get("evidence", [])
    tags = {e["kind"] for e in evidence}
    if status != "VALID":
        tags.add("invalid")
    if repair:
        tags.add("repair")
    yield (f'<details id="{key}" data-task="{key}" data-arm="{item["arm"]}" '
           f'data-product="{item["product"]}" data-kind="{" ".join(sorted(tags))}">')
    warning = ' <span class="pill SURVIVED">有退步</span>' if "lost" in tags else ""
    yield f'<summary>{key}　{title(label(item))} · {NAMES[item["product"]]}　{status}{warning}</summary>'
    yield f'<p>{esc(item["model"])} · {esc(item["session"])} · {item["exposure"]}</p>'
    if status != "VALID":
        yield f'<pre>{encode(item.get("reason") or item.get("failed") or "無可採用的作答")}</pre></details>'
        return
    if item["lost_conditions"]:
        yield f'<p class="note">原輸入條件未保留　{encode(item["lost_conditions"])}</p>'
    for e in evidence:
        pool = "公開" if e["pool"] == "known" else "保留"
        legend = "新增 · 改寫後" if e["kind"] == "gained" else "退步 · 僅原案"
        yield (f'<div class="trace" data-proof="{e["kind"]}"><b>{pool} {esc(e["target"])} · {legend} '
               f'{e["case"]}</b>　{encode(e["input"])}<br>')
        for field in e["failed"]:
            yield f'{esc(field)}　預期 {encode(e["expected"][field])}，突變實際 {encode(e["actual"][field])}　'
        yield '</div>'
    for d in item["diff"]:
        yield f'<div class="row"><b>{d["id"]} · {"改寫" if d["changed"] else "保留"}</b><p>{esc(d["purpose"])}</p>'
        yield '<div class="grid">'
        for name, x, y in (("原案", "old", "old_expect"), ("交卷", "new", "expect")):
            yield f'<div>{name}<pre>{encode(d[x])}\n→ {encode(d[y])}</pre></div>'
        yield '</div></div>'
    if repair:
        yield f'<aside class="note"><b>EXPLORATORY · 揭題後 {repair["status"]}</b>'
        if "proposal" in repair:
            c = repair["proposal"]
            yield (f'<p>可替換 {c["id"]}，相同步數下共有 {repair["options"]} 種可行替換。'
                   f'取回 {encode(repair["lost"])}，額外抓到 {encode(repair["additional"])}。</p>'
                   f'<pre>{encode(c["input"])}\n→ {encode(c["expect"])}</pre>'
                   f'<p>替換後可能失去的輸入條件　{encode(repair["lost_conditions"])}</p>')
        else:
            yield '<p>無法只換一案同時保住原案與改寫案的所有檢出。</p>'
        yield '請另核對需求與邊界。這項建議未列入首次成績。</aside>'
    yield '</details>'


def render(report):
    fixes = report.get("repair", {}).get("items", {})
    parts = ['<!doctype html><html lang="zh-Hant"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<title>AI 測試案例改善</title><style>', CSS, STYLES, '</style><body><main>',
             '<header><small>QA LAB　/　04 C　　AI TEST CASE IMPROVEMENT</small>',
             '<h1>同樣的測試預算，改寫能多抓到缺陷嗎？</h1>',
             f'<p>各組 {report["cases"]} 案 · {report["steps"]} 步 · {report["rounds"]} 輪 · 四個離線合成產品</p>',
             f'<div class="meta"><span id="status">作答 {report["status"]}</span>',
             f'<span id="held">保留題 {report["holdout_status"]}</span>',
             f'<strong>{esc(", ".join(report["exposure"]))}</strong></div>',
             '<p>僅供改善案例與審查取捨。不得據此刪案或核准放行。</p></header>', *table(report)]
    if "repair" in report:
        parts.append(f'<section><h2>揭題後的修補試算 · EXPLORATORY</h2><p>有 {len(fixes)} 份作答出現退步。'
                     '下列建議已使用評分資料，須再以新題驗證。未更動交卷或首次分數。</p></section>')
    parts.append('<nav>')
    for key, name, values in (("arm", "組別", {k: LABELS[k] for k in ("review", "feedback")}),
                              ("product", "產品", NAMES),
                              ("kind", "觀察", {"lost": "退步", "gained": "新增", "invalid": "未計分", "repair": "修補"})):
        parts.append(f'<label>{name} <select id="{key}"><option value="">全部</option>')
        parts.extend(f'<option value="{k}">{v}</option>' for k, v in values.items())
        parts.append('</select></label>')
    parts.append('<button id="clear">清除篩選</button><output id="count"></output></nav>'
                 '<section><span class="idx">03 / TRACE</span><h2>逐案改動與斷言證據</h2>')
    for item in report["answers"]:
        parts.extend(record(item, fixes.get(item["key"])))
    parts.append('</section><section><h2>識別碼 · SHA-256</h2>')
    for key in ("lock", "manifest", "frozen"):
        parts.append(f'<p>{key}　<code>{report[key]}</code></p>')
    parts.extend(['</section></main><script>', JS, '</script></body></html>'])
    return "".join(parts)
