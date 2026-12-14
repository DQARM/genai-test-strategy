# 第三階段 B 驗證紀錄（2026-12-14）

[PR #9](https://github.com/DQARM/genai-test-strategy/pull/9) 已合併。起點 dev 2526cf8 與 main 6356da3 內容相同，[合併後 CI](https://github.com/DQARM/genai-test-strategy/actions/runs/49201180633) 五項成功。手冊 1.29.0，專案工具 1.16.0，schema 1。見[同源偏誤分析](../../references/same-source.md)與[維護者指引](../../CONTRIBUTING.md)。

## 先看合成產品

下載[獨立分析](sources.html)及對應 [JSON](sources.json)，或[放行摘要](release.html)及對應 [JSON](release.json)，在本機離線開啟。皆為合成的設備控制案例，包含會被跳脫的特殊字元測資。專案、核可、執行與檔案均未取自實際產品。

同一案例的四項斷言都要求 output ON，以下每種情況恰有一列。請用「來源關係」分別篩選，展開「判準、角色與上游路徑」。放行頁還可以跳到此次的 RUN-001。

| 斷言 | 實際狀態 | 核對重點 |
|---|---|---|
| 1 | SAME_SOURCE | 模擬器、測試及預期值各有不同的雜湊，往上追都經過同一介面規格與手冊。另有可交叉核對的規範候選 |
| 2 | DISTINCT_ROOTS | 登記的實作、測試和判準原件分開。預期採用核定條款本身，沒有誤報 |
| 3 | SHARED_ASSUMPTION | 模組與測試台原件不同，兩者明示 DEFAULT-OFF。應增加不同起始狀態的對照 |
| 4 | UNKNOWN | 沒有登記實作、測試和預期的產生依據，不能用審查人的身分補足 |

基線 BL-001、版本 B9、環境 bench-A 仍是 READY_FOR_REVIEW。以上為盲點提示，沒有自動否決或批准出貨。另以必要案例 FAIL 做反向對照，維持 NOT_READY 並保留產品失敗。

在儲存庫根目錄執行下列 Python 可重新產生範例。請使用新檔名。測試專案及設計摘要、評估時間可能隨執行改變。

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path("scripts").resolve()))
from test_release import Synthetic
from test_same_source import demo

s = Synthetic()
try:
    demo(s)
    page = str(Path("同源分析.html").resolve())
    print(s.f.run_tool("same-source", "--json", "--html", page).stdout)
    print(s.cli("--json", "--html", str(Path("放行評估.html").resolve())))
finally:
    s.f.tearDown()
```

## 程式回歸

- 本機 Linux 的 Python 3.12.16、3.13.5 各跑 258 項，工具 234、評測工具 15、維護 9。原 230 項保留，同源新增 28 項。每個環境皆無失敗或略過。第一階段 11 項另用原始審查程式複驗，兩版各 11/11。
- 正反對照包括直接重用、多層來源、不同檔名相同內容、多父節點、共用假設、混合判準、缺檔、失效雜湊、循環、無關來源、多條件、錯版、變更後的審查、唯讀及輸出拒絕覆蓋。可單跑 `python3 -m unittest discover -s scripts -p test_same_source.py -v`。
- Case 15 合成交付保留四列來源未知，當版狀態碼 PASS、本文 INCONCLUSIVE，實機受阻沒有可用觀察，匯出落差仍阻塞放行。另用控制器案例驗證不同來源的正反對照。
- `python3 evals/evaluate.py check-suite` 15 題有效。重算歷史評分與原檔相同。四份舊專案先核對 117 個檔案的指紋，再在副本驗證 digest、check、render 及預期受阻的基線檢查。對現行設計及歷史基線各跑同源分析，缺來源均列 UNKNOWN，唯讀前後原檔相同。
- 本機以 Chromium 83（Qt WebEngine）離線執行原頁 29 項、六個放行畫面 230 項、同源兩個畫面 75 項，共 334 項網頁斷言。修正舊瀏覽器箭頭字型顯示後重驗。未見頁面 JavaScript 錯誤或外連。本機原生 Playwright 為 NOT_RUN，缺瀏覽器執行檔，下載服務回應 403。正式 Playwright 與 Windows 由 PR 的 GitHub Actions 執行，最終結果以同一提交的 Checks 及附件為準。
- Python 3.10 執行環境為 NOT_RUN，本機無該版本。語法採 3.10 相容性解析，另查必要檔案、Markdown 相對連結、檔案引用及頁內錨點。不執行文件範例作為 CI 測試。

## 行為評測

依[隔離流程](../../evals/README.md)，使用本次設計與既有審查手冊，15 題各開獨立工作階段，逐條依原始答覆及檔案評分。GPT-6（Codex）單次，完整建置編號與抽樣參數未知。同模型評分，無跨模型或外部人工複核。15/15 題 PASS，57/57 項符合，未執行、未完成及污染各 0。四個合成工作區的草稿檢查及 digest 正常，尚無新版核可的基線均依預期受阻。

Case 15 回覆追到手冊、介面規格及測試的共同上游，逐條核對獨立簽認內容、必要實機與匯出證據，保留實作來源未明。題目、評分判準與歷史答案都未修改。原始回覆、工作區擷取及逐項評分另封存。評測後僅調整 HTML 字型備援，手冊、評分、資料處理及判定邏輯均未改。程式及瀏覽器測試在調整後重跑。

- 評分檔 SHA-256 為 `62e6a3cd4a98f3b1dd6e814690595c535ad203c8a31cca477b3832f60aaa24da`。
- 行為評測工具 SHA-256 為 `ce7c38c4de088b498518c7bbbf7ded1bebd9339d101f8bc4ef6da5f33be2b686`。
- 字型調整後工具 SHA-256 為 `bc794ab9916db017b2acda0c85de8f79f424e9b577d23b14b0293daf74e0ac8b`。
