"""Private offline comparison. Never interpolate untrusted values into markup or script."""
import json
from pathlib import Path
from .report import CSS, STYLE, fraction


def lines(data):
    yield f'{data["origin"]} · {data["status"]} · 有效作答 {data["valid"]}/{data["tasks"]}'
    yield f'每組 {data["scope"]["cases"]} 案，{data["scope"]["steps"]} 個操作'
    for group in data["groups"]:
        metrics = group["metrics"]
        if not metrics:
            yield f'{group["label"]} · {group["status"]} · UNKNOWN'
            continue
        all_items = metrics["all"]
        judgment = metrics["judgment"]
        calibration = metrics["calibration"]
        verified = metrics["verified_discovery"]
        yield (f'{group["label"]} · 保留題 {fraction(all_items["score"])}'
               f' · 新增 {len(all_items["gained"])} · 流失 {len(all_items["lost"])}'
               f' · 複核新發現 {fraction(verified) if verified else "UNKNOWN"}')
        yield (f'誤報占比 {fraction(judgment["false_share"]) if judgment else "UNKNOWN"}'
               f' · Brier {calibration["brier"] if calibration else "UNKNOWN"}')
    yield "只衡量指定合成題。完成評分不表示通過品質門檻。"


def render(data):
    safe = json.dumps(data, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    script = Path(__file__).with_name("calibration_view.js").read_text(encoding="utf-8")
    style = """
    .split{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(340px,100%),1fr));gap:20px}
    .card.up{background:#ddf5ed;color:#005844}.card.down{background:#ffede0;color:#80330a}
    .card strong{font-size:24px}#outcomes td,#bins td,#bins th{min-width:58px}
    #outcomes th{min-width:60px}#outcomes td:first-child{min-width:105px}
    #inspect{scroll-margin-top:8px}#inspect:focus{outline:2px solid #157867}
    #records td:nth-child(2){min-width:200px;text-align:left}
    .bar span{background:#127e71}#bindings{max-height:420px;overflow:auto}
    .flex>*{min-width:0}#cards{grid-template-columns:repeat(auto-fit,minmax(min(152px,100%),1fr))}
    """
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI 風險探索能力校準</title><style>{CSS}{STYLE}{style}</style></head><body><main>
<header><div class="flex"><small>QA　／　RISK DISCOVERY</small><span id="origin"></span></div>
<h1>AI 風險探索能力校準</h1><p id="summary"></p></header>
<section><div class="flex"><h2>同一份預算，找到了什麼？</h2>
<label>查看組別與輪次 <select id="group"></select></label></div>
<p id="model" class="muted"></p><div id="cards" class="cards"></div>
<p id="paired"></p><p id="repeats"></p>
<p class="muted">「新」限事前未列管且原案漏掉的行為。複核還需同案風險描述、指定欄位及差異相符。流失按全部保留題計。</p></section>
<section class="split"><div><h2>原案與改寫案</h2>
<div class="scroll"><table id="outcomes" aria-label="保留題與公開題對照"></table></div>
<p id="labels"></p></div><div><h2>信心與實際命中率</h2>
<div class="scroll"><table id="bins" aria-label="機率校準分組"></table></div>
<p id="forecast" class="muted"></p></div></section>
<section><h2>逐筆追溯</h2><nav>
<label>檢視 <select id="view"><option value="targets">保留行為</option><option value="claims">風險主張</option>
<option value="attempts">交卷紀錄</option></select></label>
<label>分類 <select id="filter"></select></label><label>搜尋 <input type="search" id="search" placeholder="案號、欄位或風險"></label>
<button id="clear">清除篩選</button><output id="shown"></output></nav>
<div class="scroll"><table id="records" aria-label="行為與檢出證據"></table></div>
<div id="inspect" tabindex="-1" aria-live="polite">點選首欄可檢視輸入、預期與差異。</div></section>
<section><h2>解讀限制</h2><p>這份報告含評分資料，請勿再發給受測者。只比較指定合成情境。未觸發保留題仍可能是合理風險。沒有複核或分母時保留 UNKNOWN。沒有執行產品或核准放行。</p>
<p id="reviewer"></p><details><summary>評分依據、各產品與各類別明細</summary><pre id="bindings"></pre></details></section>
</main><script type="application/json" id="data">{safe}</script><script>{script}</script></body></html>"""
