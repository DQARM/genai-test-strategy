# 風險感知的測試案例改善

AI 改寫前由 QA 指定必須保留的需求、驗收條件、重大風險、邊界、設備及歷史缺陷。工具比較原案與提案，另外求出補回必要驗證的最低預算。只核對設計，不能保證所有風險已登錄。每筆最低要求都要滿足，目標總數增加無法抵銷既有必要條件的流失。

在儲存庫根目錄用 Python 3.10 以上執行。只需標準函式庫。輸出均需指定新檔案。沒有連線模型、呼叫產品、修改正式案例、接受風險或核准放行。這項評測與 [qa_project.py 的放行評估](../../references/release-readiness.md)分開。

要先找出尚未明列的情境，可用[規格覆蓋矩陣](../discovery/README.md)檢查可行組合、交界與斷言。發現的候選由 QA 核對適用性及依據後，才納入此處的 targets。兩種工具各有用途，未自動互相轉為強制門檻。

## 先看一次提案

```sh
python3 evals/improve.py risk-check
python3 evals/improve.py risk --html ../review.html --out ../review.json
python3 evals/improve.py risk --max-cases 5 --json --html ../repair.html
```

未指定檔案時使用[合成閘道](examples/gateway.json)。原案要五案，提案只留三案。它少了上限前一筆、覆寫缺陷的關鍵斷言和指定實機互通。模擬器能支持一般重連行為，但不能替代指定對端。含準備設備共需五案、14 分鐘。四案預算會回報 BUDGET_SHORTFALL，五案則為 REPAIR_AVAILABLE。兩次皆回傳 3，因原提案仍有缺口。若用同一份資料將 proposed 換成已核對的候選清單並給足預算，才會回傳 0。

離線開啟 HTML，可選「改寫後流失」或依類型篩選，點案號看實際輸入、預期、設備與前置。先查原本僅一案支持的目標，再看建議中未採用的輸入是否仍有必要。另存新的審查稿，保留原始答卷與基線。

## 一般專案用獨立核對表

以範例另建 UTF-8 JSON，執行 `python3 evals/improve.py risk ../my-review.json --json`。只使用 QA 審閱過的資料。外部宣告標為 DECLARED。請勿讓提出改寫的模型同時更改保護政策、估時與適用性。匯入資料需去識別化，報告含輸入與設備資訊，依權限保存。

| 欄位 | 具體規則 |
|---|---|
| format、scope | risk-review-v1 及驗證範圍。可列產品版本及已核定決策參照 |
| targets | 非空清單。每項有唯一 id、kind、basis、rules。basis 記需求、決策或歷史紀錄依據。minimum 為選填正整數，預設一案。只列已確認的必要目標，沒有推定風險權重 |
| kind | requirement、acceptance、risk、boundary、condition、device 或 defect。高風險可由專案明定需多案支持。用不同目標表達必須同時保留的兩個邊界 |
| rules | 一個目標可接受多個替代規則。每條包含 input 和 expect，均為非空物件，所有指定欄位必須在同案吻合。多規則命中仍只算一案。依最上層欄位匹配，巢狀內容與陣列順序、數值型別精確比對 |
| device | 設備目標的規則必填。其他規則可指定。mode 為 real、simulated、mock 或 stub，model、firmware 及 peer 必須逐一相同。不同目標若容許不同替代設備，需明列各條規則 |
| defect | 每條規則另列 failure，記至少一個與 expect 不同的過去錯誤欄位，且欄位需存在於 expect。該規則的輸入和設備須完整吻合。一般狀態碼無法代替缺陷關鍵欄位 |
| cases | 所有可審查選項，包含原案、改寫與可用替代。各有唯一 id、input、expect，可有 device、note、估計 minutes、布林 required、available、前置 requires 案號清單。未設 required、available 分別為 false、true。案例不得自填 covers |
| original、proposed | 各自完整案號清單。沿用同一設計時共用同一 ID，修訂後另編 ID。相同輸入、設備與預期不得複製。相同輸入及設備的不同斷言修訂不可同時選入。資料、環境或順序需要區分時應完整寫進 input |
| max_cases、minutes | 可省略上限。案數為非負整數。分鐘為正數，最多三位小數，最大十億。命令列 --max-cases 與 --minutes 對這次試算優先，原檔不變。時間按串行估算，換線和準備成本須明列 |

對應至既有專案時，依[風險評估](../../references/risk-assessment.md)和[記錄契約](../../references/records.md)，先查 scope 的核定範圍、high_risk_ids、AC、斷言、既有缺陷與 required_dependencies。將確認後的條件轉為獨立規則，保留原始 ID 或在 basis 註明來源。工具沒有從標題猜目標或自動匯入產品。不同的斷言若對相同條件給出衝突值，該候選不採用。缺少預期欄位不得抵充該條規則。未填設備無法支持要求設備的規則。未知或空白的必要值應先釐清。前置案例只保證安排順序，不足以表達狀態依賴時，將完整序列放在同案。

## 合成實驗與原始答卷

[費率](examples/fees.json)、[分流](examples/sorter.json)、[傳輸](examples/links.json)及[控制面板](examples/panel.json)使用 risk-lab-v1。規則來自這次合成實驗。分流規格中的 UNKNOWN 是合法標籤。其他專案不沿用此特例。以下每個命令均可獨立使用，改用自己的路徑。

```sh
python3 evals/improve.py risk-brief evals/improvement/examples/fees.json --out ../task.txt
python3 evals/improve.py risk evals/improvement/examples/fees.json --html ../public.html
python3 evals/improve.py risk evals/improvement/examples/fees.json --answer ../answer.json --json
python3 evals/improve.py risk evals/improvement/examples/fees.json --trial ../trial --frozen ../frozen.json --task Q001 --challenge ../new.json --exclude ../prior.json --out ../after.json
```

- risk-brief 僅提供合成規格、原始前四案與已指定政策，不給評分資料。每個產品另開隔離工作階段。先封存原案、任務與政策，再保存首次回答與模型設定。另用新題驗證。不要將已揭題的資料或個別交卷提交至公開分支。
- 未指定作答時重播[公開的另一批四案](../mutation/short.json)。--answer 使用一份含 product、cases 的原始回答，標為 unverified。每案需有 TC-數字、purpose、input、expect。驗證完整型別與正常版，拒絕錯誤預期、重複輸入、域外及空回答。預算過高則保留超支狀態。
- 重播[凍結實驗](README.md)請選與政策產品相符的有效任務編號。未提供 --challenge 和 --exclude 時只用公開突變。提供則必須兩者都有，核對原承諾、任務、來源和交卷雜湊後列 EXPLORATORY。改過的檔案或無效作答拒絕計分。額外政策可能晚於首次作答，不將回顧結果視為新盲測。
- 比較前後完整的公開突變檢出，將任一組抓到的行為聯集列作必要目標，再加入政策。若開啟保留題，已開題的前後檢出亦納入。兩組都漏掉的行為留在檢出率分母。另列的保護達標率只計必要目標。使用相同規格及最後回覆的全欄位斷言，不寫死產品答案。OLD、NEW、ALT 分別表示原始、改寫、由完整輸入域產生的候選，draft_slots 保留映射。
- 搜尋每個合法輸入，計算同案的保護條件及實際檢出。相同支援集合的額外候選只需保留所有最低案數中的最大值那麼多份，選較短者。這些產品沒有跨案前置。時間沿用[最佳化](../optimization/README.md)的合成估時。獨立意義或條件若需要保留，必須明列為目標。一般專案只在提供的案例池求解，無法推論外部方案。

## 預算與結束碼

先依前置關係排除不可用案例，再依拓撲順序比較選取及略過兩條路徑。累計每個目標的支援數至各自下限，保留仍影響後案的前置與修訂互斥關係。相同狀態及案數下優先時間較少者，再依少加入新案及穩定案號順序。最後保留案數和時間之間的有效取捨。搜尋上限沿用 300,000 次狀態展開。達上限不宣稱已證明最少案數。

- JSON 格式 risk-comparison-v1。original、proposed、recommendation 的 coverage 分母為必要目標，分子是達到各自最低支援數的目標數。targets 列原支援、改寫後支援、唯一原案、未沿用案與候選。REGRESSION 為原達標後失守，EXISTING_GAP 為兩邊皆未達標，RECOVERED 為補回，RETAINED 為保持達標。
- budget.frontier 列出同時可達成的案數、估時和具體組合。minimum_cases 和 minimum_minutes 各自求最低，兩者不一定能併用。extra_cases 固定時間上限求須增加的案數。extra_minutes 固定案數上限求須增加的分鐘。null 代表未設該上限、無法計算或單獨放寬仍不可行。未估時且有時間限制時不宣稱最低時間。
- 0 表示 PROTECTED，提案符合已聲明的必要條件與預算，保留提案。3 表示需要處置。REPAIR_AVAILABLE 提供預算內的最少案數見證，可能暫不採用其他提案，非最少修改次數。BUDGET_SHORTFALL、UNSUPPORTED、INCOMPATIBLE、UNKNOWN_DURATION、LIMIT_EXCEEDED 分別表示預算不足、支援不足、修訂互斥、估時未知、搜尋超限，均不給可採用清單。2 表示命令、契約、正常版或檔案錯誤。risk-check 和 risk-brief 成功為 0。
- 驗證結果與限制見[第五階段 A 紀錄](../../validation/2026-12-14-phase5a/README.md)。
