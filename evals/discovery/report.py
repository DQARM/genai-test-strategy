"""Text overview and offline matrix. All project data stays outside executable code."""
from html import escape
import json
from pathlib import Path

if "." in __package__:
    from ..mutation.report import CSS
else:
    from mutation.report import CSS


def fraction(metric):
    return (f'{metric["numerator"]}/{metric["denominator"]} ({metric["percent"]}%)'
            if metric["denominator"] else "0/0 (UNKNOWN)")


def lines(data):
    yield f'{data["status"]} · {data["model"]["scope"]}'
    yield f'可行輸入 {data["feasible_size"]}/{data["raw_size"]}　排除 {len(data["excluded"])} 格'
    yield '指標　原案輸入 → 提案輸入　／　原案完整 → 提案完整'
    for key, title in (("matrix", "完整組合"), ("combinations", f'{data["strength"]} 因子組合'),
                       ("boundary", f'{data["depth"]} 值邊界'), ("pairs", "同條件跨界")):
        old, new = (data["totals"][s][key] for s in ("original", "proposed"))
        yield (f'{title}　{fraction(old["hit"])} → {fraction(new["hit"])}'
               f'　／　{fraction(old["complete"])} → {fraction(new["complete"])}')
    yield "逐案斷言　" + " → ".join(fraction(data["totals"][s]["assertions"]) for s in ("original", "proposed"))
    unresolved = set(data["spec_gaps"])
    for row in data["matrix"]:
        if "LOST" in (row["input_change"], row["check_change"]):
            yield f'流失 {row["id"]}　分區起點及類別 {row["levels"]}　原案 {row["original"]["ids"]}'
        if row["id"] in unresolved:
            yield f'規格待確認 {row["id"]}　缺 {row["unknown"]}　衝突 {row["conflicts"]}'
    for cid in data["totals"]["proposed"]["weak"]:
        case = data["cases"]["proposed"][cid]
        yield f'提案 {cid}　缺斷言 {case["missing"]}　值不符 {case["mismatch"]}　待釐清 {case["unresolved"]}'
    points = {r["id"]: r for r in data["boundary"]}
    for point in points.values():
        if "LOST" in (point["input_change"], point["check_change"]):
            yield f'邊界流失 {point["id"]}　{point["factor"]}={point["value"]}　原案 {point["original"]["ids"]}'
    for item in data["pairs"]:
        if item["masked_by"]:
            a, b = (points[item[k]] for k in ("left", "right"))
            yield (f'遮蔽候選 {item["id"]}　{a["example"]} → {item["factor"]}={b["value"]}'
                   f'　不變 {item["masked_by"]}　改變 {item["changed"]}')
    yield "只檢查設計，沒有執行產品或批准放行。未覆蓋的候選由 QA 確認。"


STYLE = """
body{background:#f2f6f7;font-size:16px}main{max-width:1160px}header{background:#133842}
section{border-color:#dbe6e7}header span{font-size:13px;letter-spacing:0;border:1px solid #94c5c0;
padding:4px 10px;border-radius:7px}small,.muted{color:#50697a;font-size:14px}
button{cursor:pointer}button:hover,button:focus-visible{outline:2px solid #218b81;outline-offset:2px}
button.light[aria-pressed=true]{background:#164a54;color:white;border-color:#164a54}
button.light{background:#eef4f5;color:#275567;border:1px solid #dbe6ed;margin:2px}
.cards{grid-template-columns:repeat(auto-fit,minmax(min(166px,100%),1fr));margin-top:13px}
.card{font-size:14px;background:#f2f6f7;border:1px solid #dee9ea;padding:11px;text-align:left;color:inherit}
.card strong{font-size:20px}.card span{display:block;font-size:13px}.card small{color:inherit;font-size:13px}
td,th{white-space:normal;overflow-wrap:anywhere}td,th{min-width:90px}td:first-child{min-width:85px}
#grid td{padding:3px;border:none;text-align:center;min-width:122px}
#grid th{background:#fff;min-width:116px;border:none}
#grid button{font-size:14px;border:1px solid transparent;width:100%;min-height:56px;padding:7px;
background:#edf2f4;color:#475e6e;white-space:pre-wrap;overflow-wrap:anywhere}
#grid .good{background:#d9f1e8;color:#00574a}#grid .loss{color:#8f3609;background:#fff0dc;border:1px dashed #bd6939}
#grid .gain{background:#e0ebff;color:#194b8e}#grid .warn{background:#f6e8f6;color:#6f3777}
#grid .excluded{color:#435666;background:repeating-linear-gradient(-45deg,#fff,#fff 6px,#f0f2f3 6px,#f0f2f3 12px)}
#inspect{padding:14px 16px;border-left:4px solid #127e71;background:#f2f7f7;margin:10px 0;scroll-margin-top:10px}
#inspect p{margin-bottom:5px}#inspect pre{background:white}
h3{font-size:16px;margin:5px 0 7px}label,output{font-size:14px}select,input{max-width:100%;padding:7px 9px;
border:1px solid #9eb3be;border-radius:6px;font:inherit;background:white;color:inherit}
nav{padding:10px;margin-bottom:6px}nav>*{margin:3px 9px 3px 0}
input{width:170px}#summary{margin-bottom:8px}.tabs{display:flex;flex-wrap:wrap;gap:4px}
td button.light{font-size:14px;padding:4px 7px}#list td:nth-child(2){text-align:left;min-width:185px}
#list td:last-child{min-width:160px;text-align:left}#pages button:disabled{opacity:.45}
#list tr:hover{background:#f3f8f9}#list tr[data-loss=true]{background:#fff2df}
details{scroll-margin-top:20px}pre{font-size:14px;max-height:450px;overflow:auto}
[hidden]{display:none!important}button{overflow-wrap:anywhere}header,h2,div,p{overflow-wrap:anywhere}
@media(max-width:600px){.cards{grid-template-columns:1fr 1fr}.card strong{font-size:17px}
.card{padding:8px}header span{display:inline-block}nav{padding:6px}nav>*{max-width:100%}}
"""


def render(data):
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    safe = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    script = Path(__file__).with_name("view.js").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>風險探索與覆蓋矩陣</title><style>{CSS}{STYLE}</style></head>
<body><main><header><div class="flex"><small>QA LAB　/　RISK DISCOVERY　05 B-1</small>
<span id="verdict"></span></div><h1>風險探索與覆蓋矩陣</h1><p id="scope"></p><p id="domain">可行輸入 {data["feasible_size"]} / {data["raw_size"]}　·　排除 {len(data["excluded"])} 格</p></header>
<noscript><pre>{escape(chr(10).join(lines(data)))}</pre></noscript>
<section><div class="flex"><h2>哪些條件真的有檢查？</h2>
<div class="tabs"><button id="old" class="light">原案</button><button id="new" class="light">提案</button></div></div>
<div class="cards" id="cards"></div><p class="muted">上方主數字為具備完整斷言的比例。每格至少要有同一案核對全部欄位，不能跨案例拼湊。逐案斷言另以案例數乘欄位數為分母。</p>
<p id="summary"></p><div class="scroll"><table id="grid" aria-label="完整組合矩陣"></table></div>
<p id="legend" class="muted"></p><div id="inspect" aria-live="polite"></div></section>
<section id="review"><h2>缺口與建議核對項目</h2>
<nav><label>分析 <select id="view"></select></label><label>顯示 <select id="filter"></select></label>
<label>搜尋 <input id="search" type="search" placeholder="條件、案號或欄位"></label>
<button id="clear">清除篩選</button><output id="shown"></output></nav>
<p id="hint" class="muted"></p><div class="scroll"><table id="list" aria-label="分析明細"></table></div>
<div id="pages" class="flex"><button id="prev">上一頁</button><span id="page"></span><button id="next">下一頁</button></div>
<details id="record"><summary>查看案例輸入、斷言與規格依據</summary><pre id="detail"></pre></details></section>
<section><h2>判讀限制</h2><p>覆蓋空白是待審候選。請確認風險與成本，再決定是否補案。設計達標不能證明產品通過，這份報告未執行產品、修改基線或核准放行。</p>
<details><summary>模型、決策表、排除依據及來源摘要</summary><pre id="model"></pre></details></section>
</main><script type="application/json" id="data">{safe}</script><script>{script}</script></body></html>"""
