# 維護與驗證

日常修改推送至 dev，向 main 提出 PR。完整協作方式見 [AGENTS.md](AGENTS.md)。以下依賴只供維護者使用。專案工具仍僅依賴 Python 標準函式庫及 Git。

## 自動檢查

[QA regression](.github/workflows/quality.yml) 在 PR 的目標為 main，以及 push 至 main 時執行。工作流程僅要求 contents 讀取權限，簽出時不保留憑證。四個組合獨立執行，其中一組失敗不會取消其他組。瀏覽器另有一個工作。

| 檢查 | 環境 | 通過條件 |
|---|---|---|
| 正式回歸 | Ubuntu、Windows，各跑 Python 3.12 與 3.13 | 分別探索 scripts、evals、maintenance 下的 `test_*.py`。各套都找到測試並執行成功 |
| 題集與相容性 | 同上 | check-suite 通過。重算封存評分，核對 4 個 schema 1 專案的副本、設計指紋與原有阻塞 |
| 語法與檔案 | 同上 | Python 3.10 語法解析及當前版本編譯成功，必要檔案非空，兩份安裝描述中的圖示可讀 |
| 文件 | 同上 | 本機連結與圖片能定位，路徑大小寫正確，Markdown 和 HTML 錨點存在 |
| 瀏覽器 | Ubuntu、Python 3.12、Playwright Chromium | 用合成專案在離線環境以 file URL 開啟報告，檢查互動、歷史、狀態與異常，無未處理的 JavaScript 錯誤或對外網頁請求 |

測試數由 unittest 實際探索。缺少套件、錯誤、失敗及空測試集會使工作失敗。若測試受環境限制而略過，該套顯示 NOT_RUN 及略過數，工作仍回傳非零。每個工作保留摘要與詳細紀錄 14 天。若安裝階段即中斷，請查看 Actions 步驟紀錄。

## 本機重跑

以儲存庫根目錄為工作目錄，在獨立 Python 環境執行。建議把輸出目錄放在儲存庫外，每次選用新目錄。

```sh
python -m pip install -r maintenance/requirements.txt
python maintenance/run_checks.py --output ../qa-results
```

瀏覽器測試另行安裝。Linux 可在安裝 Chromium 時加上 `--with-deps` 安裝系統相依套件。這些命令不會修改個人安裝副本。

```sh
python -m pip install -r maintenance/browser-requirements.txt
python -m playwright install --only-shell chromium
python maintenance/run_checks.py --browser --output ../browser-results
```

瀏覽器測試先在 127.0.0.1 的臨時連接埠確認固定的對照文字可讀，再切換為離線。開啟報告前及開啟證據後，另一個分頁的未快取請求都必須因斷線失敗。報告由檔案直接開啟，不能發送 HTTP 或 HTTPS 請求。`navigator.onLine` 僅記錄供診斷。對照服務不提供檔案，測試結束即關閉。

輸出目錄內有 summary.md、results.json 和各項 log。進入對應工作查看首個失敗的測試與原始訊息，修正後重跑同組與全套。PR 應列出實際測過的版本、未執行項目和限制。

## 檢查邊界

- 文件採 CommonMark 解析並支援表格、圖片、參考式連結與 HTML 的 href、src。檢查根目錄、references、scripts、skills、evals、maintenance 及 validation 各批次 README。排除封存內的原始回覆、工作區和程式碼範例。只解析連結，不執行 Markdown 指令，不連線查外站。一般標題、重名標題和自訂 HTML ID 可核對，特殊表情或標點的錨點仍可能與 GitHub 有差異。
- 語法解析不代表完成 Python 3.10 的執行環境測試。篩選與連結以瀏覽器實際操作，未做逐像素版面比對。
- 歷史重算使用封存回覆與原判定，沒有重新呼叫模型或操作產品。變更行為規則時另依 [行為評測](evals/README.md) 執行。工具診斷與升級見 [移轉說明](references/migration.md)。

## 放行準備度回歸

[放行評估](references/release-readiness.md)沿用上述兩項維護命令及 CI 矩陣。單獨重跑可用 `python -m unittest discover -s scripts -p test_release.py -v`。檢查凍結範圍、唯讀性、不適用的舊證據、失敗與重測處置及逐項追溯。瀏覽器工作在原報告之外另開合成交付、空資料、損壞紀錄、受阻、可送審與重測頁面，核對計數、跳轉、篩選與離線限制。測試均不得連接產品。行為驗證另依 [評測流程](evals/README.md)。

## 同源分析回歸

執行 `python -m unittest discover -s scripts -p test_same_source.py -v`，再執行前述完整矩陣與瀏覽器命令。[同源分析](references/same-source.md)需同時檢查錯誤漏報與誤報。至少比對共同上游、已核實的同內容、明示假設、不同原件與資訊不足，保留既有放行和覆蓋結果。瀏覽器在獨立頁和放行頁比對各狀態、展開內容、篩選重設、頁內連結、特殊字元及離線限制。修改共同契約另依[行為評測](evals/README.md)執行，勿更新舊評測答案或封存。

## AI 審查能力校準

執行 `python -m unittest discover -s evals -p test_calibrate.py -v` 和 `python evals/calibrate.py check-suite`。矩陣自動執行兩項檢查。評分工具的回歸包含全部報錯、全部放過、固定判錯、污染、未作答、原文變更與跨模型標籤等對照。瀏覽器工作另驗證未執行、單輪及兩輪校準頁的 JSON 數字、篩選、清除、引文及特殊字元。

修改審查行為時另按[核心評測](evals/README.md)和[校準指引](evals/calibration/README.md)保存原始答覆、版本、設定、隔離狀態和評分理由。CI 不取得模型憑證、不執行 AI 評分，亦不以模型分數決定產品放行。


## 突變測試

在儲存庫根目錄執行 `python -m unittest discover -s evals -p test_mutate.py -v`、`python evals/mutate.py check-suite` 及前述完整矩陣。依[突變測試指引](evals/mutation/README.md)核對正常版、有限輸入域、等價、漏測、錯誤預期與逐案觀察。CI 以兩批已保存的 JSON 執行本機函式，沒有 AI 連線或外部產品操作。瀏覽器另查截短、只驗狀態碼、補測、錯誤預期及未作答五個畫面，對照 JSON 的欄位差異、未知值與篩選結果。

新增合成產品時先固定規格、正常版、另一種規格計算法和可完整列舉的輸入域。用獨立變更及可重跑的反例驗證檢出，保留有效對照，禁止從外來案例載入程式或指令。版本變更請另存新批次，保留舊資料。即使有漏測也須完整回報，不得刪除漏測項目提高分數。

## 案例集最佳化

執行 `python -m unittest discover -s evals -p test_optimize.py -v` 及 `python evals/optimize.py check-suite`，再跑完整矩陣和瀏覽器驗證。CI 只需[公開資料](evals/optimization/README.md)。以小型窮舉解交叉檢查最佳性，核對無解、未估時、覆蓋與備援、舊選案匯入、預算試算、保留突變資料契約及污染防護。正式保留題和逐題結果不得出現在儲存庫、CI 附件或模型題包。先保存選案與指紋，再透過 assess 檢查另存的觀察。公開報告分列原有缺口和選案造成的流失。

## AI 測試案例改善

執行 `python -m unittest discover -s evals -p test_improve.py -v` 和 `python evals/improve.py check-suite`，再跑完整矩陣與瀏覽器驗證。CI 只重播合成對照，應同時看到公開檢出增加與保留檢出流失。瀏覽器頁面要涵蓋已評分、未開保留題、缺卷與污染，比對數值、篩選、定位及輸入轉義。

依[實驗流程](evals/improvement/README.md)另做模型作答。先記錄保留行為、先前排除清單與任務指紋，後封存每題首次原始回覆。個別答案、保留行為、逐題明細及揭題後的替換建議只在儲存庫外保存。公開紀錄使用彙整與雜湊。曾根據保留題改善的案例須改用新一批題目驗證。

## 風險感知的案例改善

執行 `python -m unittest discover -s evals -p test_risk_improve.py -v` 和 `python evals/improve.py risk-check`，再跑完整矩陣與瀏覽器驗證。以獨立列舉核對小型問題的案數與時間組合。檢查同案輸入、斷言與設備，缺失、未估時、規則衝突及搜尋上限均不可假裝有解。離線頁應核對預算不足、可修補、原提案符合、缺估時和設備受阻五種情境。

新評測請依[風險評測流程](evals/improvement/risk.md)先固定必保條件，封存首次答卷與新題觀察後再做補救。實際回答、私有風險資料及已揭題報告不進入公開提交或 CI。維護優先序見[路線圖](ROADMAP.md)。

## 風險探索與覆蓋缺口

執行 `python -m unittest discover -s evals -p test_discover.py -v` 和 `python evals/discover.py check-suite`，再跑完整回歸及瀏覽器工作。[操作與判定方式](evals/discovery/README.md)包含示範刻意留下的缺口。CI 使用 check-suite 核對已知結果，正常重播回傳 0。請勿將分析時的 3 一律視為通過。

維護分區與可行條件時，以獨立列舉覆核完整組合和投影分母。至少保留相同總數但流失條件、成對完整但三因子缺漏、跨界背景不同、斷言分散於不同案例、未知與衝突、合法排除和資料異常的正反例。離線頁面依 JSON 核對比例、分頁、定位、排除、篩選、清除及字元轉義。不得將私有作答或未公開的留題送入 CI，未執行新的模型行為評測時請單獨註明。

## 狀態轉移與復原設計

執行 `python3 -m unittest discover -s evals -p test_sequence.py -v` 及 `python3 evals/discover.py check-sequence`，再跑完整回歸與瀏覽器工作。詳見[模型與命令](evals/discovery/sequence.md)。不得讓缺席轉移、未定拒絕、同源回覆或計時不明變成完整證據。用較小狀態圖逐一展開事件序列，核對連續路徑的分母。保留循環、相鄰、不同條件、復原中斷與跨界誤差的正反對照。瀏覽器須驗證離線矩陣、案例定位、來源提示、空範圍與頁面切換。

## AI 風險探索能力校準

執行 `python3 -m unittest discover -s evals -p test_risk_calibrate.py -v` 及 `python3 evals/risk_calibrate.py check-suite`，再跑完整回歸和離線瀏覽器工作。詳見[評測契約](evals/discovery/calibration.md)。CI 僅用公開對照，不呼叫模型。驗證改題、改卷、舊行為換名、重複計分、缺題與污染會被識別。以 JSON 核對儀表板、機率分組、原案流失、空資料、篩選、定位與輸出轉義。

影響受測提示或評分語意時，另行安排獲授權的全新隔離對話和獨立評分，先鎖定清單及未曝光題。未執行須標 NOT_RUN。記錄真實模型及未知設定、首次作答、可見資訊、識別摘要、實際檢出與逐案理由。公開提交只包含彙總及合成對照，私有原文、鍵值、變體和含明細的報告均勿送進 CI。
