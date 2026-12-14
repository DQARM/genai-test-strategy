"""Human-readable diagnostics and offline sequence explorer."""
from html import escape
import json
from pathlib import Path

from .report import CSS, STYLE, fraction

LABELS = {"states": "狀態", "transitions": "單步轉移", "sequences": "連續轉移",
          "failures": "失效觸發", "recoveries": "失效後復原", "observations": "觀測點"}

ADVICE = {
    "NO_RULE": "規格未定，先確認此狀態下的事件是否適用及預期結果",
    "UNREACHABLE": "從初態無法抵達，請核對前置條件與轉移規則",
    "NO_ORACLE": "缺少判準，請先確認應觀測到的值",
    "SHARED_SOURCE": "來源同組，請確認符合獨立性規則的觀測點",
    "NO_FAULT_PROBE": "規格未定義如何確認失效已發生",
    "NO_ROUTE": "步數內無法復原，請核對路徑與步數依據",
    "NO_RESTORE": "請確認復原動作及允許的步數",
    "EXCLUDED": "已排除的事件，請核對測試範圍",
    "UNRESOLVED": "前序無法推導，先釐清前一步",
    "MISSING": "漏查，請補同一步的觀測與斷言",
    "WRONG_SOURCE": "觀測來源不符，請使用指定的量測點",
    "MISMATCH": "預期值或型別與規格不符",
    "WRONG_CLOCK": "復原量測時鐘不符",
    "NO_TIMING": "缺相對時間或量測誤差",
    "LATE": "觀測設計晚於規格時窗",
    "UNCERTAIN_TIME": "誤差範圍跨出時窗，請調整量測設計",
    "UNSPECIFIED_CHECK": "檢查未列入判準，請核對訊號名稱",
    "INCOMPLETE": "尚未走到指定的復原步驟",
    "INTERRUPTED": "其他失效或復原插入，中止本段追蹤",
    "STEP_LIMIT": "已超過復原步數",
    "WEAK": "走到復原但前序或觀測有缺漏",
    "CHECKED": "復原路徑與觀測設計完整",
}


def lines(data):
    yield f'{data["status"]} · {data["model"]["scope"]} · 連續深度 {data["depth"]}'
    yield "指標　原案選到 → 提案選到　／　原案完整 → 提案完整"
    for group, label in LABELS.items():
        totals = [v[group] for v in data["totals"].values()]
        yield label + "　" + "　／　".join(" → ".join(fraction(t[k]) for t in totals)
                                        for k in ("hit", "complete"))
    for gap in data["spec_gaps"]:
        yield f'{ADVICE[gap["kind"]]}　{gap}'
    for alias in data["aliases"]:
        yield f'相同回覆可能遮蔽不同狀態　{alias}'
    for group, rows in data["groups"].items():
        for row in rows:
            if not row["proposed"]["complete"]:
                subject = row.get("rules", row.get("rule", row.get("state")))
                route = (row["path"] or "初態") if row["path"] is not None else "UNKNOWN"
                yield (f'{row["id"]} {LABELS[group]} {row["check_change"]}　{row["context"]} '
                       f'{subject} {row.get("signal", "")}　參考路徑 {route}')
    for cid, case in data["cases"]["proposed"].items():
        for code in case["initial_issues"]:
            yield f"{cid} 初態　{ADVICE[code]}"
        for step in case["steps"]:
            if "reason" in step:
                yield f'{cid} #{step["step"]}　{ADVICE[step["reason"]]}'
            for code in step.get("time_issues", ()):
                yield f'{cid} #{step["step"]} 復原計時　{ADVICE[code]}'
            for signal, codes in step.get("issues", {}).items():
                yield f'{cid} #{step["step"]} {signal}　' + "、".join(ADVICE[c] for c in codes)
        for recovery in case["recoveries"]:
            yield f'{cid} #{recovery["start"]} {recovery["rule"]}　{ADVICE[recovery["status"]]}'
    yield "僅核對規格與設計，沒有執行產品、量測設備或核准放行。"


EXTRA = """
header{background:#123351;border-top-color:#4dcbc2}header small{color:#adf2ed}
header span{color:#fff}#cards .card[aria-pressed=true]{border-color:#08776f;background:#e1f4ef}
#cards button{min-width:0}#cards strong{font-variant-numeric:tabular-nums;color:#143b54}
#cards .bar{margin:7px 0;height:6px;background:#d5e3e6}#cards .bar span{height:100%;background:#117972}
#context,#case{max-width:100%}#trail{display:grid;gap:10px;padding:0;list-style:none}
#trail li{padding:12px 16px;border-left:4px solid #187669;background:#f2f8f6;overflow-wrap:anywhere}
#trail li.bad,.notice{background:#fff4e3;color:#763805;border-left-color:#c06a13}
#trail li.focus{outline:2px solid #1b5599}#trail details{margin-top:6px}
.notice{padding:10px 14px;margin:8px 0;border-left:4px solid #c06a13}
#list td{text-align:left}#list button{max-width:230px}#selected{padding:12px;background:#eff5f7}
#selected button{margin:4px 6px 4px 0}#list td:nth-child(3){min-width:200px}
#graph,#walk,#results{scroll-margin-top:10px}#grid td,#grid th{min-width:112px}
#grid th:first-child{position:sticky;left:0;z-index:1;background:#fff}
#grid button{font-size:13px}#grid button.blank{background:#fafafa;color:#64717b}
@media(max-width:600px){main{padding:10px}section,header{padding:14px}h1{font-size:22px}
#trail li{padding:10px}#cards{grid-template-columns:repeat(2,minmax(0,1fr))}nav{display:block}nav label{display:block}}
"""


def render(data):
    raw = json.dumps(dict(data=data, advice=ADVICE, labels=LABELS), ensure_ascii=False,
                     separators=(",", ":"), allow_nan=False)
    safe = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    script = Path(__file__).with_name("sequence_view.js").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>狀態轉移、失效與可觀測性</title><style>{CSS}{STYLE}{EXTRA}</style></head>
<body><main><header><div class="flex"><small>QA LAB　/　RISK DISCOVERY　05 B-2</small>
<span id="verdict"></span></div><h1>狀態轉移、失效與可觀測性</h1><p id="scope"></p><p id="meta"></p></header>
<noscript><pre>{escape(chr(10).join(lines(data)))}</pre></noscript>
<section><div class="flex"><h2>哪些路徑具備完整檢查？</h2>
<div class="tabs"><button id="old" class="light">原案</button><button id="new" class="light">提案</button></div></div>
<div id="cards" class="cards"></div><p class="muted">主數字為同案內從初態到該步都有充分檢查的項目。觀測點按訊號核對。點選卡片可查看參考路徑與案號。</p>
<div class="flex"><button id="gaps" class="light"></button><button id="aliases" class="light"></button>
<button id="weak" class="light"></button></div></section>
<section id="graph"><div class="flex"><h2>狀態 × 事件</h2><label>固定條件 <select id="context"></select></label></div>
<p class="muted">每列是事件前的狀態。點格子查看下一狀態、依據、失效影響與規格缺口。上方統計涵蓋所有條件。</p>
<div class="scroll"><table id="grid" aria-label="狀態與事件矩陣"></table></div>
<div id="inspect" aria-live="polite"></div></section>
<section id="results"><h2>設計缺口與參考路徑</h2><nav>
<label>項目 <select id="view"></select></label><label>篩選 <select id="filter"></select></label>
<label>搜尋 <input type="search" id="search" placeholder="狀態、事件、案號"></label>
<button id="clear">清除篩選</button><output id="shown"></output></nav>
<div class="scroll"><table id="list" aria-label="設計分析"></table></div>
<div class="flex" id="pages"><button id="prev">上一頁</button><span id="page"></span><button id="next">下一頁</button></div>
<div id="selected" hidden></div></section>
<section id="walk"><div class="flex"><h2>逐案追蹤</h2><label>案例 <select id="case"></select></label></div>
<p id="caption"></p><div id="recovery"></div><ol id="trail"></ol></section>
<section><h2>判讀限制</h2><p>僅分析指定規格和測試設計。空白路徑與相同回覆是待審查線索。此頁未執行產品、注入故障、證明量測來源獨立或批准放行。</p>
<details><summary>模型、排除依據及輸入摘要</summary><pre id="model"></pre></details></section>
</main><script type="application/json" id="payload">{safe}</script><script>{script}</script></body></html>"""
