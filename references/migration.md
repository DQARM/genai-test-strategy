# 舊專案升級與相容性

僅在專案工具過舊、資料缺新政策或接手舊訪談預算時讀本文件。日常操作依 [workflow.md](workflow.md)，功能沿革見 [CHANGELOG.md](../CHANGELOG.md)。

## 離線版本診斷

工具 1.14.0 起支援 `doctor`。以下命令從專案根目錄執行。目錄參數請換成實際路徑，可保留引號。

```sh
python3 qa/tools/qa_project.py doctor .
python3 qa/tools/qa_project.py doctor . --json --install-dir "/path/to/genai-test-strategy" --review-dir "/path/to/genai-test-review"
```

如果舊專案尚無 doctor，可直接用新版工具檢查。這不會改變舊專案的工具副本。

```sh
python3 "/path/to/genai-test-strategy/scripts/qa_project.py" doctor "/path/to/existing project" --json
```

- `--install-dir` 接受本機安裝或版本參考目錄，內含 README.md 和 scripts/qa_project.py。省略時，從含 SKILL.md 的套件 scripts 目錄執行才以該套件為來源。單獨的專案副本無從辨識外部安裝位置，會回報 UNKNOWN。
- `--review-dir` 可指定獨立審查安裝目錄。省略時先找設計套件下的 skills/genai-test-review，若設計目錄名為 genai-test-strategy 也會找同層的 genai-test-review。缺乏明確版本就列為 UNKNOWN。安裝路徑與來源種類會列在 JSON 的 source。
- 比較的是磁碟上的兩個工具版號。MATCH 表示版號相同。BEHIND 表示專案副本較舊，可依下節評估更新。AHEAD 表示專案副本較新，請先核對來源，避免降級。UNKNOWN 表示某方缺少可辨識版號。手冊及審查版本各自編號，不直接和工具比較。
- 例如用 1.14.0 套件檢查曾由 1.10.0 初始化、之後只更新到 1.13.2 的專案，會看到下列節錄。

```json
{
  "versions": {
    "manual": "1.27.0",
    "installed_tool": "1.14.0",
    "project_tool": "1.13.2",
    "running_tool": "1.14.0",
    "initialized_with": "1.10.0",
    "review": "1.8.1"
  },
  "project_vs_install": "BEHIND"
}
```

診斷不會下載程式、執行待比對的副本、寫入檔案或自動升級。請另用 `check` 查核內容。欄位及結束碼見 [診斷輸出](records.md#診斷輸出)。

## 升級專案工具

技能內 scripts/qa_project.py 與專案內 qa/tools/qa_project.py 是兩份檔案。重跑 init 會沿用現有內容，**不會升級工具或遷移資料**。審查端沿用指定版本，升級由設計端處理。

1. 在正確根目錄讀 session、Git 狀態與適用指引，保留原編號、來源及工作內容。比較兩份工具的 `--version`、`--help` 與差異；以實際檔案為準，不從手冊版本猜工具版本。
2. 依 local-versioning.md 保存升級前 checkpoint；保留他人的 staged 內容。記下原工具版本與檢查結果，另備份必要未追蹤／被忽略的證據。
3. 明確以技能內的新工具替換專案工具副本，記新舊版本與改動範圍。僅升級工具不覆寫 registry、cases、原始資料或歷史快照，也不重新初始化專案。
4. 執行新版 `--version`、`--help`、check、render，確認報告及本輪要用的命令。按下表處理真實資料缺口；未知保留，不補造往日閱讀、回答、評分或核可。
5. 保存升級結果及限制。設計內容有變就對新 digest 重審／核可；原基線與 RUN 留在原版。現有產品決策直接沿用，僅新增取捨需要確認。

工具使用 schema 1，已有基線、核可、審查與執行快照保持可讀且不回寫。舊欄位仍可草稿檢查與 render；進入新基線前補足本輪政策所需資料。

## 資料相容性

工具 1.14.0 沿用 schema 1 和 1.13.2 的基線及評分檢查。升級本身不改歷史檔。針對準備建立的新基線，先用 `check` 讀提示，再用 `check --gate baseline` 定位阻塞。

- 核對問題的階段和範圍、同版自查待辦、核可原文與時區。自動化案例依實際情況補相依項目、執行狀態和證據。手動案例不必補這些欄位。
- 原 APP 未記指紋時仍可用真實原文建立新基線。既有基線若缺指紋，報告保留未知。歷史 RUN 可讀取，首次接續登錄時保留原有步驟。若既有事件不足以重建結果，保留原檔並核對原始證據，勿補造變更。
- 維護者評分另見 [行為評測](../evals/README.md)，重算舊成績前先保留封存檔。

自工具 1.13.1 起，建立新基線時按每個已選案例核對四輪審查。舊審查缺少已檢案例清單時，保留其歷史紀錄並針對缺少的範圍補審。舊 ready 案例若有空資料列，依實際輸入或免附資料理由補正，或將尚缺資料的案例轉回草稿。可以直接閱讀既有報告與凍結快照。

逐條契約比對與案例對端需求皆可依本輪工作選填；新建或改動設計後按新版本審查。純重新產生報告不回填舊資料。歷史執行缺少對端證據時保留原判定及未記載的限制，不從目前設備清單、案例標題或今日環境推算當次使用的設備。

| 遇到的舊資料 | 續作方式／新基線條件 | 欄位與檢查的完整定義 |
|---|---|---|
| 缺 `method_policy` 與 `design_choices` | 舊版資料可依原有政策檢查／建立基線。報告把缺少的分類與方法選用依據列為未登錄。導入時在目前工作版本新增 `project.method_policy: "design-choices-v1"` 與本輪實際選用紀錄，再執行 check、render，交接新版本；不從案例標題猜分類或回填歷史。 | [records.md](records.md#registry)、[test-design.md](test-design.md#記錄與檢查) |
| 既有 DES 未填 `levels` 或量測方法未填 `measurement_profile` | 兩者皆選填。原有模型、案例層級與歷史基線可直接讀取。覆蓋矩陣將未指定的計畫層級保留為未知，舊 `integration` 保留「整合未細分」。同一案例的既有層級與斷言仍可用來檢視已設計的驗證。只有取得本輪計畫或效能選案依據時才補資料。 | [records.md](records.md#registry)、[report.md](report.md) |
| 缺 coverage_items、charters 或設計政策 | 補本輪方法、保留／暫緩覆蓋項目及案例斷言；採 coverage-items-v1，依真實取捨重審 | [test-design.md](test-design.md) |
| 缺需求風險評估／risk_policy | 補本輪需求關聯、分級理由、評估狀態及依據，採 requirement-risk-v1；不從 priority／impact 推成已確認 severity；未選需求可未評估 | [risk-assessment.md](risk-assessment.md) |
| 缺 interactions | 保留歷史缺原文的限制；新問答用 record-qa；有舊摘要不等於有逐字稿 | [interview-records.md](interview-records.md) |
| 缺 readings／source_citations | 按本輪需求實際補讀、追加定位引用，採 source-reading-v1；note／舊摘要／confirmed 標記不能自動轉成閱讀證據 | [source-reading.md](source-reading.md) |
| 缺新版問題／跨領域風險選填欄位 | 舊資料仍可檢查；採用 origin 才按其契約補依據與影響。原來缺關聯的孤立風險不自動豁免 | [spec-review.md](spec-review.md)、[risk-assessment.md](risk-assessment.md) |
| 未使用 execution-profile／selections | 需要排程才新增；保持原 artifacts() 對既有設計欄位的計算範圍 | [execution-selection.md](execution-selection.md) |
| 舊審查包沒有 handoff 或閱讀欄位 | 可人工交接原版本並列限制；舊包保留，新版設計用 prepare-review 建新包。指定歷史包不擅自換版 | [review.md](review.md)、[records.md](records.md) |

純 render 是生成視圖，不會修改設計 digest；新增問答、閱讀、引用、編號字典或決策等 registry／依據內容則會。文件整理與工具升級本身不替人核可，也不要求整個專案重做訪談。

## 舊訪談預算

只轉換可確認為舊預設的三題／十題設定；使用者明訂或來源不明的上限保留。沿用累計題數、原焦點、決策、最新停止／續問選擇；已收尾不因升級重開。

- 舊預設仍進行且未到第一個統整邊界時，可補至五題；例如累計三題再問最多兩題。
- 已到五題邊界而無明確續問選擇時，先統整等待。例如記錄已問 5／10 題，不直接問第六題。
- 超過邊界又無法重建批次時，保留累計，現在統整及選擇一次，不補發多次摘要。
- 人明說「再問最多五題」可作本批依據；泛稱續作不代表重啟訪談。誤計初始化依原問題校正並說明；不明時間／題數／額度保持未知。

轉換後依 [目前的統整與續問規則](workflow.md#統整與續問) 工作，不把舊預設留作新的上限。

## Windows 驗證與舊測試資料

若舊測試在建立「規格 #1?.md」時中斷，是檔名含 Windows 保留字元，尚未測到 HTML 連結。現行共用測試使用合法的中文、空白、#、% 與 & 檔名；? 變體只在非 Windows 執行。這是測試資料修正，不更改產品規則。

在技能目錄執行 `py -3 -m unittest discover -s scripts -p "test_qa_project.py" -v`。Symlinks unavailable 或其他 skipped 依實際原因記錄，不當通過；Linux 成功不代表已完成 Windows 驗證。保留升級前版本及可重現錯誤，按實際環境修復再驗證。

## 使用 1.15.0 的放行準備度

保留 schema 1，無須改寫既有紀錄。可從新版目錄呼叫 `python3 scripts/qa_project.py release-readiness "/path/to/project" --baseline BL-001 --sut-version B9 --environment bench-A`。歷史基線缺核可指紋、舊執行缺完整事件或必要對端時，保留歷史資料並列為待核對。先取得適用的原件、核可及實測，勿回填猜測值。[判定與限制](release-readiness.md)列出各種狀態及示例。

## 使用 1.16.0 的同源分析

不必先換掉專案工具或補資料。可以從新版儲存庫執行 `python3 scripts/qa_project.py same-source "/path/to/project" --json`。若只想看先前基線，加上 `--baseline BL-001`。舊 schema 1 可沿用已登記的來源及契約衍生關係，缺失部分保留 UNKNOWN。新顯示的提示不改放行門檻。要登記[來源履歷與角色](same-source.md)時只在現行設計依變更流程處理，重新審查及建立新基線，保留歷史原件、審查和執行紀錄。
