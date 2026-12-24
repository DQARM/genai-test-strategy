# 進階操作｜保存、審查與執行

[回首頁](README.md) · [案例設計手冊](MANUAL.md) · [命令列速查](#命令列速查) · [疑難排解](#遇到問題時) · [維護者評測](#維護者行為評測與回饋)

只要案例草稿時，留在對話即可。需要跨次接續、交接或保存實測證據時再使用專案目錄。

## 保存與續作

讓 AI 能讀寫目標資料夾，確認該環境有 Git 與 Python 3.10 以上版本。可用已驗證的 Python 3.12 或 3.13。文件在其他電腦時，請提供附件或可讀的掛載位置。規格來源與專案根目錄可分開。

| 情境 | 可以直接這樣說 |
|---|---|
| 對話轉專案 | 「請把本輪資料保存到指定的新資料夾，只用本機 Git，沿用已答內容和編號。」 |
| 既有專案 | 「請使用 genai-test-strategy 接續這個專案，先讀進度，列出尚未確認的規則和下一步。」 |
| 規格變更 | 「請讀新版與原版的差異，列受影響的風險與案例。保留舊基線，更新本版設計後再審。」 |

已初始化的目錄直接續作。遠端已有內容先取得工作副本。外部來源保留原檔，把本輪所需副本、位置與版本收進專案。每題保存原始問答和進度，收尾再集中檢查、產生報告與保存版本。需要逐題提交或同步時可明確指定。

查閱[續作與變更規則](references/workflow.md#版本進度與變更)、[用量限制](references/workflow.md#用量)及[舊專案診斷](references/migration.md#離線版本診斷)。

### 專案檔案對照

| 檔案 | 用途 |
|---|---|
| qa/registry.json、qa/cases/ | 結構化主資料與完整案例 |
| qa/strategy.md、qa/plan.md | 測試策略與本輪安排 |
| qa/session.md | 目前進度、續問選擇、待辦及下一步 |
| qa/spec.md、qa/test-cases.md、qa/traceability.md | 規格、案例及追溯的生成視圖 |
| qa/source-reading.md、qa/interview.md、qa/questions.md | 閱讀依據、原始問答、規格問題單 |
| qa/risks.md、qa/test-design.md、qa/id-glossary.md | 風險、方法／覆蓋及編號說明 |
| qa/decisions/、qa/reviews/、qa/approvals/ | 決策、審查與核可 |
| qa/review-packs/、qa/baselines/ | 審查交接包與案例基線 |
| qa/runs/、qa/evidence/ | 實測紀錄與證據 |
| qa/execution-profile.json、qa/selections/ | 選填執行安排與選取建議 |

修改主資料後用 `render` 重建報告。分享離線 HTML 時，一併確認讀者能存取必要附件和原始證據，並檢查分享範圍。[報告說明](references/report.md)和[編號字典](references/identifiers.md)可供核對。

## 審查與基線

已有案例文件可以直接交給 [genai-test-review](skills/genai-test-review/README.md)。保存成專案並交付案例時，設計端通常會準備並驗證審查包，回報實際的 `HANDOFF.md`。只有對話草稿、尚無案例或明確要求暫不打包時，會列出限制。

1. 同工作區開新對話，提供 `HANDOFF.md` 的內容。跨平台可說「請建立可攜審查包，連同原始依據、特殊審查重點、四輪準則與回傳格式打包，驗證後提供 ZIP」。對外分享前先核對包內來源與授權。
2. 審查時從包內 `PROMPT.md` 開始，按 `REVIEW_GUIDE.md` 檢查規格追溯、可執行與可判定性、已選範圍覆蓋、一致性。每個發現都要列出差異、證據和建議。依 `REVIEW_TEMPLATE.json` 回傳。換模型但仍用同一對話，仍屬同一工作階段。
3. 接回結果時核對版本與編號。由設計端依已確認的處置修正，保留舊審查，對新版本重新審查。指定歷史包缺失時保留受阻狀態，不能自行換版。

一般交接包需要原專案。可攜包包含來源副本，接手者可依清單讀取。`verified-with-gaps` 表示仍有缺口。包的完整性驗證無法取代內容審查。詳見[交接流程](references/review.md)。

**要凍結正式案例版本時**，核對已選範圍與判準來源，處理阻塞，完成同一設計版本的四輪獨立審查。自查發現也要處置。依[核可規則](references/review.md#核可基線)保留人員核可原文、含時區時間、設計識別值與確切案例清單。使用新編號建立基線並保存版本，保留舊標籤。若核可時也更改規則，先修正再送審。

## 安排與執行手動測試

```text
請依本次變更及 smoke 標籤建議回歸清單，列出命中原因、優先序、估計時間與未覆蓋風險。
保留受阻項目，未知工時請標明。
```

可在 `qa/execution-profile.json` 設定標籤、優先序及時間。`select-cases` 合併變更與標籤命中的項目，保留原範圍。執行前用 `check-selection` 核對版本，再檢查未登錄的依賴。詳見[執行安排](references/execution-selection.md)。

1. 確認實際受測版本、環境、授權及前置。產品可用韌體版本或安裝包指紋辨識，測試專案的 Git 版本無法替代產品版本。
2. `start-run` 建立未執行的快照。由人或工具操作產品，逐步比較實際觀察與預期，保存原始證據。
3. 用 `record-run` 登錄實際時間、觀察、狀態、執行人與證據。時間未知時保留未完成，明確 `finish` 後才彙整。用 `check-run` 核對，再判讀證據。[實測登錄與更正](references/records.md#執行記錄)有輸入範例。

| 結果 | 使用條件 |
|---|---|
| NOT_RUN | 尚未執行 |
| PASS／FAIL | 前提及觀測有效，實測符合／不符合已確認 Expected |
| BLOCKED | 環境、權限、前置等阻止完成 |
| INCONCLUSIVE | 已有觀察，但判準／證據不足以可靠判定 |

## 同源分析與放行

**測試會不會跟著實作一起錯？** 模擬器、測試和預期若都來自同一份介面文件，可能一起漏掉同一個例外。用[同源分析](references/same-source.md)找共同假設，再用已確認的客戶條款設計能區分對錯的案例。舊案缺乏來源紀錄時保留未知。可查看[合成範例](validation/2026-12-14-phase3b/README.md)。

```sh
python3 qa/tools/qa_project.py same-source .
python3 qa/tools/qa_project.py same-source . --baseline BL-001 --json --html "來源核對.html"
```

**準備放行會議時**，在已核可專案根目錄，用[放行準備度評估](references/release-readiness.md)對照基線、受測版本和環境。以下用 B9 與 bench-A 示範。第一行唯讀，第二行另存新檔，遇同名檔會停止。

```sh
python3 qa/tools/qa_project.py release-readiness . --baseline BL-001 --sut-version B9 --environment bench-A
python3 qa/tools/qa_project.py release-readiness . --baseline BL-001 --sut-version B9 --environment bench-A --json --html "B9 放行摘要.html"
```

核對已驗及未測範圍、缺失證據、阻塞、缺陷、剩餘風險及重測歷程。`READY_FOR_REVIEW` 表示可送人工審查。最後由授權人員決定是否放行。

## 版控、同步與備份

- **本機保存**　`checkpoint` 會記錄測試資料、專案標記和已登錄的依據。額外檔案可用 `--include` 指定。已有暫存變更時先處理，避免混入本次提交。
- **遠端同步**　選擇伺服器後再確認帳號、分支、授權及上傳範圍。在官方登入介面完成驗證。工具本身不設定遠端或推送，由 AI 另行同步並讀回確認。失敗時可繼續本機工作。[遠端操作](references/git-server.md)
- **備份與復原**　備份工作檔案、Git 歷史及原始證據。Git bundle 僅含已提交的歷史，另存未提交和已忽略的檔案，例如 `qa/evidence/raw/`。復原前先輸出差異並確認範圍，保留舊基線標籤。[本機版控](references/local-versioning.md)

## 命令列速查

通常由 AI 操作。以下在實際專案根目錄執行。Windows 用 `py -3`，Linux／macOS 可用 `python3`。路徑含空白要加引號，示例 ID／路徑須換成實際值。

首次初始化使用安裝目錄的工具。以下以 Windows 為例。

```powershell
py -3 "C:\Skills\genai-test-strategy\scripts\qa_project.py" init "D:\Projects\Product-A" --name "Product-A"
```

進入專案後，改用專案內的工具。

```powershell
Set-Location "D:\Projects\Product-A"
py -3 qa/tools/qa_project.py --version
py -3 qa/tools/qa_project.py --help
py -3 qa/tools/qa_project.py doctor . --install-dir "C:\Skills\genai-test-strategy"
py -3 qa/tools/qa_project.py inventory .
py -3 qa/tools/qa_project.py check .
py -3 qa/tools/qa_project.py render .
py -3 qa/tools/qa_project.py checkpoint . -m "保存本輪規格與案例"
```

| 命令 | 用途（詳細格式請查子命令 `--help`） |
|---|---|
| same-source | 逐條追溯現行設計或基線的同源關係、共用假設與待補資料，可另存離線網頁 |
| release-readiness | 依基線、受測版本和環境核對放行證據，可輸出文字、JSON 與獨立離線網頁 |
| doctor | 唯讀核對工具、手冊、Python、Git、作業系統、schema 與必要檔案，支援 `--json` |
| record-reading／show-source | 追加實讀定位／更正，或讀閱讀索引。不代替讀原檔 |
| record-qa／show-qa | 保存原始問答，或選讀原文。不自動確認產品規則或計數 |
| export-questions | 匯出問題單。不自行回答 |
| select-cases／check-selection | 提出執行建議／核對保存建議的版本 |
| digest | 列出整份設計內容識別值 |
| record-run | 用 `--id` 與 `--input` 追加觀察或更正理由，明確 `finish` 才彙總結果 |
| prepare-review | 配號或重用已驗證交接包。`--portable` 另產生來源副本與 ZIP |
| resolve-review | 唯讀尋找適用包，缺包時說明直接審專案的限制 |
| check-review-pack | 驗證包指紋。`--project` 另核對目前專案完整設計 |
| review-pack | 明確指定新 ID 建包。保留既有包 |
| baseline | 核對條件及真實 approval，凍結案例版本 |
| start-run／check-run | 建立未執行快照／核對結果與證據結構 |

範例中的 REQ（Requirement，需求）、QA（Question and Answer，問答）、APP（Approval，核可）、BL（Baseline，基線）、TC（Test Case，案例）與 RUN（Run，執行紀錄）後接流水號。請依[編號字典](references/identifiers.md)換成專案實際值。

```powershell
py -3 qa/tools/qa_project.py show-qa . --id QA-001
py -3 qa/tools/qa_project.py export-questions .
py -3 qa/tools/qa_project.py select-cases . --changed REQ-001 --tag smoke --budget-minutes 60
py -3 qa/tools/qa_project.py digest .
py -3 qa/tools/qa_project.py prepare-review . --portable
py -3 qa/tools/qa_project.py resolve-review .
```

prepare-review 會回報實際包、ZIP 及 HANDOFF 位置，不必猜包名。解壓後可用 `py -3 verify_pack.py check-review-pack .`。reference 包另加 `--project "可讀專案根目錄"`。

建立基線前，需完成目前版本的四輪獨立審查，並取得真實核可紀錄。執行範例須先核對環境、授權、基線與阻塞。

```powershell
py -3 qa/tools/qa_project.py check . --gate baseline
py -3 qa/tools/qa_project.py baseline . --id BL-001 --approval qa/approvals/APP-001.json
py -3 qa/tools/qa_project.py checkpoint . -m "核可案例基線" --tag qa-baseline-BL-001
py -3 qa/tools/qa_project.py start-run . --id RUN-001 --case TC-001 --sut-version "實際 build 或產物 hash" --environment "實際環境與工具版本"
```

登錄後用 `check-run . --id RUN-001`，核對檔名與內部編號、受測版本、環境、步驟更正歷程及證據。尚在登錄的觀察不算完成。重跑用新 ID，避免覆寫快照。

使用 Git 查詢版本與差異。

```powershell
git status --short
git log --oneline --decorate -10
git diff -- qa
git ls-files
```

輸入 JSON 範例與欄位分別見 [問答](references/interview-records.md)、[閱讀](references/source-reading.md)、[執行選取](references/execution-selection.md)及[資料契約](references/records.md)。

## 遇到問題時

| 現象 | 下一步 |
|---|---|
| 路徑不可讀、找不到 Git／Python | 在 AI 實際執行環境確認存取與依賴。可先做對話草稿 |
| Not initialized／根目錄不符 | 找正確 Git 工作目錄。新專案才 init，不把 --standalone 當通用解法 |
| 已有非空 qa/ | 先辨識現有用途與資料，保留內容再安排遷移 |
| Existing staged changes preserved | 看 git diff --cached，先處理原有暫存範圍。不混入本次提交 |
| source missing or changed | 找回來源或讀新版差異，更新真正的引用與影響。不能只改 hash |
| blocked／unconfirmed AC | 查看對應問題，補規則、介面、環境或觀測方法後再更新狀態 |
| Missing current independent review rounds | 確認完整已選範圍與目前 digest 已有真實四輪獨立審查 |
| Approval is stale／核可後 digest 改變 | 核對設計是否變動、純核可是否誤寫進設計。變動後對新版本重審 |
| evidence hash mismatch／PASS 被拒絕 | 核對實際步驟、時間、證據與判定，必要時重新執行 |
| 包、基線、RUN 或標籤已存在 | 保留舊版。用新名稱，prepare-review 可安全選擇重用／新建 |
| No changes to checkpoint | 檢查是否確實無變動，或檔案尚未登錄／納入保存範圍 |
| 更新 Skill 後仍沒有新命令 | 專案工具是副本。依[升級指南](references/migration.md)保存、比較、明確升級，重跑 init 不會更新 |
| Windows 建立舊測試檔名失敗 | 依[升級指南](references/migration.md)的 Windows 說明更新測試資料並在實際環境驗證 |
| Windows 審查交接測試因反斜線比對失敗 | 1.10.1 起已修正，請用目前維護版所附測試在原環境重跑。HANDOFF.md 的路徑以 JSON 字串表示，測試會解碼後核對完整路徑與檔案存在，無須手改交接包 |

## 維護者行為評測與回饋

以下為維護者使用的合成範例。在儲存庫根目錄執行，輸出位置請選新檔。一般產品專案無須執行。重播已保存的資料、取得模型新作答和實測產品應分開記錄。

| 要查什麼 | 操作與驗證 |
|---|---|
| [邊界與覆蓋缺口](evals/discovery/README.md) | `python3 evals/discover.py analyze --html ../matrix.html` 比對 105 和 106 分鐘的費率與段數。[示範](validation/2026-12-14-phase5b-1/README.md)刻意保留缺口，回傳 3。 |
| [狀態轉移與復原](evals/discovery/sequence.md) | `python3 evals/discover.py sequence --html ../gateway.html` 核對斷電後復原路徑與觀測時窗。[示範](validation/2026-12-14-phase5b-2/README.md)有待審項，回傳 3。 |
| [風險探索能力校準](evals/discovery/calibration.md) | `python3 evals/risk_calibrate.py demo --html ../discovery.html` 同時查看新增檢出與原有保護流失。[盲測紀錄](validation/2026-12-14-phase5b-3/README.md) |
| [最低驗證預算](evals/improvement/risk.md) | `python3 evals/improve.py risk --html ../risk.html` 的四案預算不足，回傳 3。加 `--max-cases 5` 另選檔名重試。[對照結果](validation/2026-12-14-phase5a/README.md) |
| [AI 改寫案例](evals/improvement/README.md) | `python3 evals/improve.py demo --suggest --html ../improvement.html` 比較改寫前後漏測的斷言。[實驗限制](validation/2026-12-14-phase4c/README.md) |
| [選案最佳化](evals/optimization/README.md) | `python3 evals/optimize.py plan --max-cases 16 --conditions --html ../plan.html` 試算固定預算下的保留範圍。[驗證結果](validation/2026-12-14-phase4b/README.md) |
| [突變測試](evals/mutation/README.md) | `python3 evals/mutate.py run --limit 4 --html ../mutation.html` 篩選 SURVIVED 追查漏測。[選案對照](validation/2026-12-14-phase4a/README.md) |
| [審查能力校準](evals/calibration/README.md) | 隔離成對題的兩份作答，比較誤報、漏報及一致性。[判讀範例](validation/2026-12-14-phase3c/README.md) |

向 main 提出 PR 或更新 main 時會執行[自動檢查](.github/workflows/quality.yml)。詳見[維護指南](CONTRIBUTING.md)、[模型行為評測](evals/README.md)及[實測缺陷回饋](references/feedback.md)。修改流程規則時依影響範圍重跑行為情境，重大變動跑完整核心集。未執行的項目標記 `NOT_RUN`。
