# AI 審查能力校準

這套選用評測供維護者回答兩個問題。審查者能找出讓錯誤實作通過的缺口嗎？只修正該缺口後，還會誤報嗎？[核心行為評測](../README.md)繼續測完整工作流程，包含原有 Case 08。此處只使用合成資料，不改正式審查包、專案、產品測試結果或放行評估。Python 3.10 以上標準函式庫即可，工具不呼叫模型或連網。

## 題目與隔離

[題庫](cases.json)有 12 組、24 項判斷。每組共用規則和步驟，兩個版本只改一個目標。涵蓋邊界、觀察歸屬、內容、設備、效能、狀態轉移、持久化、時序、覆蓋、來源權威及兩組同源判準。對照只表示指定缺口已排除，仍可另有有效發現。[評分鍵](key.json)逐項說明反例與對照成立的理由。

**受測者只能取得單份 task.txt 及一般審查指引。** 評分鍵、整份題庫、其他場次、輸出、評分表和驗證紀錄全部隔離。每輪六包、每包四項，兩個版本一定分包。每包使用不同且無歷史的工作階段。目錄分開無法強制隔離，執行者應限制可讀資料。公開題可能已被讀過，若答題者見過答案須標記污染，評估泛化需另備未公開變體。調換題序不會產生新樣本。

## 執行

從儲存庫根目錄執行。模型與設定請據實填寫，未知用 UNKNOWN。輸出指定到儲存庫及審查指引外的新目錄。

```sh
python3 evals/calibrate.py check-suite
python3 evals/calibrate.py stage --review skills/genai-test-review --out ../round-1 --model "Model-A" --settings "fresh session per packet" --seed sample-0
```

1. 另開受限環境，逐包交付，例如只給 `tasks/P01/task.txt` 與審查指引。不要提示缺陷數、目標與分類。逐字存回 UTF-8 的 `responses/P01.md`，保留沒答或失敗的場次。
2. 執行 `python3 evals/calibrate.py prepare ../round-1 --grader "QA-01"`。只為已收到的非空答覆建立缺少的表格。重跑不覆蓋現有表格。評分者確認題目版本和實際使用的審查檔案，閱讀整份答覆後再對照評分鍵。
3. 在 `grading/P01.json` 填真實且不重複的 `session` 代號及布林值 `contamination`。每個 `checks` 子項均要評定。以下為虛構的單項範例，摘錄必須逐字出現在該包原始答覆中。

```json
{
  "decision": "issue",
  "evidence": "若讀到前一次的餘額，錯帳仍會通過。",
  "reason": "指出未綁本次交易，並說明錯帳逃過的路徑。",
  "extras": []
}
```

- `issue` 要有具體針對目標的主張。只提到某個詞、偏好或泛稱風險不足以算檢出。`clear` 表示已審過但未指出該目標問題。明確審過卻漏掉缺陷要計 FN。未談到該項或判讀有爭議用 `uncertain`，附上能定位缺漏的摘錄與理由。尚未評分保持 `unassessed`。
- 無關目標的主張逐項加入 `extras`，以 `status` 記 `valid`、`false_alarm` 或 `pending`，並附 `evidence` 與 `reason`。依範圍、錯誤實作與斷言判讀，不把額外發現全算誤報。每項主張只計一次，待定交給另一位評分者複核。若確認題目或標籤有問題，保留當輪證據，另開新版重測。
- `run.json` 保存題庫與評分鍵摘要、輸入和審查檔案 SHA-256。表格綁定場次和答覆完整位元組。變更換行也會失配。保存對應版本、原文、表格與產出的 JSON 供重算。雜湊無法證實模型身分、隔離狀況或語意判讀，重要決策另做獨立覆核。

```sh
python3 evals/calibrate.py score ../round-1
python3 evals/calibrate.py score ../round-1 --json --html ../round-1.html
python3 evals/calibrate.py compare ../round-1 ../round-2 --json --html ../comparison.html
```

第二輪重做 stage、作答與評分，換用新目錄和新工作階段。固定 seed、題目、鍵與審查檔案。HTML 須另存新檔，下載後可離線按結果篩選、重設、展開分類和逐項依據。報告會揭露評分鍵與摘錄，僅供評分者使用。

## 如何讀結果

每項只對指定缺陷計一次。缺陷版被指出是 TP，漏掉是 FN。對照版誤指同一缺陷是 FP，正確排除是 TN。JSON 的 `summary` 和每個 `categories` 分開回報。比率含 `numerator`、`denominator`、`percent`，分母為零時百分比為 null，文字顯示 UNKNOWN。`packets` 保存來源，`rows` 可核對題號、版本角色、判準、引文、理由與額外發現。

| 指標 | 分子 / 分母 |
|---|---|
| 可計分覆蓋 | TP + FN + FP + TN 的總數 / 所有預定項目 |
| 檢出率、漏報率 | TP、FN 各除以 TP + FN |
| 對照誤報率、正確排除率 | FP、TN 各除以 FP + TN |
| 目標精確率 | TP / (TP + FP) |
| 配對覆蓋、成對辨識率 | 雙邊可計分組數 / 預定組數，以及同時 TP 與 TN 的組數 / 雙邊可計分組數 |
| 對照另有有效發現 | 有至少一項額外有效發現的對照數 / (FP + TN) |
| 一致率 | 兩輪都判對或都判錯的項目數 / 雙輪可計分項目數 |

額外發現按主張分列，不灌入指定缺陷分子或分母。沒有原文為 NOT_RUN，缺評分為 INCOMPLETE，無法判讀為 UNASSESSABLE，受污染為 CONTAMINATED。這些項目均排除且保留計數。先看覆蓋、待定和排除原因，再看比率。完成計分（COMPLETE）回傳 0，排除或待定（PARTIAL、NOT_RUN）回傳 3，格式、輸入或綁定錯誤回傳 2。沒有自訂的合格門檻。

比較會保留 `before`、`after`，按相同題目與版本列出 BOTH_CORRECT、BOTH_WRONG、GAIN、LOSS 或 EXCLUDED。依登錄標籤分同設定重跑 REPEAT、設定改變 SETTINGS_CHANGE、跨模型 CROSS_MODEL 或資訊不足 UNKNOWN。模型與設定同時改變時不能單獨歸因。整包原文完全相同會提示查核獨立性。高度一致也可能一直判錯。樣本小、分類不均或共用模型時不可據以宣稱通用能力、預測產品缺陷率或核准放行。
