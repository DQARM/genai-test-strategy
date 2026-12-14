# 測試案例集最佳化

[突變測試](../mutation/README.md)回答案例抓到了什麼。這裡從同一份檢出紀錄選取子集，列出保留、流失、原本沒有對應的目標，再用未參與選案的資料核對。只輸出建議，不刪案例、不寫入專案、不改基線、不執行真實產品，也不核准風險或放行。

## 直接使用

在儲存庫根目錄使用 Python 3.10 以上與標準函式庫。預設重播第四階段 A 的 32 案。只有指定 `--out` 或 `--html` 時才新增對應檔案，不覆寫既有檔案。

```sh
python3 evals/optimize.py plan
python3 evals/optimize.py plan --max-cases 16 --conditions --html ../plan.html
python3 evals/optimize.py plan --minutes 57 --keep fees/TC-01 --protect L04 --json
python3 evals/optimize.py plan --pool evals/optimization/example.json --minutes 14 --out ../proposal.json
```

- 無上限時，在可達覆蓋相同的方案中優先最少案例。有限額時，先保住覆蓋，再讓更多目標有第二案支援。加 `--compact` 可將精簡排在第二案前。`--max-cases` 與 `--minutes` 可合用，都是上限，沒有強制填滿的要求。
- `--keep` 指定必測案例，`--protect` 指定至少要由一案支援的目標，均可重複指定不同 ID。合成案例用產品名稱加原案號，如 `fees/TC-04`。無法滿足硬限制時不會偷偷放寬。
- `--conditions` 在已知突變之後考慮[實驗定義](experiment.py)的輸入類型，包含費率邊界與身分、末件與序列特性、最低速路號與並列、面板操作與順序。只比較原案例集出現的類型。類型被選到不能證明斷言正確。合成估時每案 2 分鐘，包裹每件及面板每步再加 1 分鐘，不套用於使用者專案。
- 以瀏覽器離線開啟 HTML。可搜尋案例與目標，查詢相同目標的案例、唯一支援及前置條件。勾選只重算目前子集，不重新求解。還原建議可回到原始結果。

## 讀取既有選案

以[原有選案命令](../../references/execution-selection.md)建立快照。以下從儲存庫執行，請換成實際路徑並使用新的 UTF-8 輸出檔名。

```sh
python3 scripts/qa_project.py select-cases ../my-project > ../selection.json
python3 evals/optimize.py plan --selection ../selection.json --minutes 60 --html ../review.html
```

`select-cases` 持續提供原始清單。這一步只用快照中的風險連結、選取範圍、狀態、阻塞項與估時，保留輸入指紋、警示、未映射及被排除的項目。若未指定時間則沿用快照預算。只選原設計範圍內的 ready 且無 blockers 的案例。沒有風險連結的合資格案例保留為必測，避免單靠連結缺失捨棄。只有未登記風險時無法比較。風險目標為所有候選連結與原清單未涵蓋風險的聯集，含不可選案例的連結。

匯出資料未提供完整優先序定義和案例前置圖，不猜 P1、P2 的次序。使用前先核對快照仍有效、處理警示及確認必測項目。需要表達風險層級、相依性或額外限制時請提供下列核定矩陣。匯出資料的連結無法證明實際缺陷檢出、AC 斷言或需求達成。

## 自訂矩陣

[可執行範例](example.json)採 `suite-pool-v1`。頂層只有 format、targets、cases，UTF-8 JSON。案例與目標 ID 在各自集合中唯一。每個覆蓋關聯都要有可追查依據。

| 欄位 | 說明 |
|---|---|
| targets[].id、kind | 宣告完整目標範圍，包含沒有案例者。種類為 risk、requirement、acceptance、condition、mutation |
| targets[].priority | 選填正整數，越小越優先。全填或全不填，後者同層計數，不使用風險權重 |
| targets[].minimum | 至少保留幾個不同案例，非負整數，預設 0。多案支援不能保證判準獨立 |
| cases[].id、covers | 案號及不重複的目標 ID 陣列。允許純前置案例使用空陣列 |
| cases[].required、available | 選填布林，預設非必測且可選。不可用的案例及依賴它的案例都不能選入 |
| cases[].requires、note | 選填前置案號陣列、純文字備註。拒絕循環及不存在的引用 |
| cases[].minutes | 選填單次估計分鐘，正數，最多 3 位小數，上限十億。省略或 null 表示未知 |

範例在 14 分鐘下保留 TC-01、TC-02、TC-03。RISK-01 由兩案支援，AC-02 是新增缺口，RISK-03 原本就沒有對應。13 分鐘無法保住必測案與風險的最低案數。18 分鐘則可加回 TC-05。估時為串行加總，設備切換、等待或共用準備需另行評估。

## 算法及判讀

1. 建立前置關係並依序判定可用性。計入必測案及其所有前置成本。只要可用案例有未知時間而又設時間上限，就停止推薦。
2. 以共用目標或前置依賴將案例分群。群內列舉可行子集，按案數及有啟用的時間保留最優狀態。各群不共享目標，可用動態規劃合併。列舉及合併工作量上限共 300,000，超限停止。大型密集關聯矩陣可能無法求解。
3. 先依宣告的優先層逐層最大化相異目標數。一般預算模式再依序最大化至少兩案支援的相異目標數，最後最少案例、最少預算耗用。精簡模式交換備援與成本的先後。沒有啟用時間預算時不按時間排序。相同分數選字典序較前的案號集合，輸出依前置拓撲排序。
4. 目標覆蓋為本輪至少一案支援的目標數除以宣告目標數。保留率分母只計原本有對應的目標。不同類型分列，聯集只計一次。分母零回傳 percent=null 和 UNKNOWN。不可選案例仍保留在原清單中。全體省略的共同影響必須一起看，不能只看逐案移除或相同目標清單。

`--json` 印出結構化資料。selected 為建議順序，original 為原池，targets 有 original、retained 和狀態。lost 為本輪流失，unmapped 為原無對應。cases 有 selected、reason、sole_targets、at_minimum、needed_by 及 same_coverage。相同目標不保證可替換。沒有可用建議時 selected 與 coverage 為 null。

| 結束碼 | 判讀 |
|---|---|
| 0 | OPTIMAL 僅對指定矩陣、限制與排序成立，仍可能有缺口。或凍結、評估、套件檢查完成 |
| 2 | 輸入、檔案、範圍、指紋或命令錯誤 |
| 3 | INFEASIBLE 條件衝突、UNKNOWN_DURATION 缺估時、NO_DATA 無可比資料、LIMIT_EXCEEDED 超過搜尋限制 |

## 選案後才評估

```sh
python3 evals/optimize.py freeze --out ../plans.json --html ../known.html
python3 evals/optimize.py assess ../plans.json ../heldout.json --out ../scores.json --html ../scores.html
```

第一步只讀公開設計、產品與已知突變，固定七個策略及其摘要。第二步需要另行準備的保留觀察，重算凍結內容並比對，不能挪用其他選案。題目與逐題答案不放公開儲存庫，維護者用[公開測試對照](../test_optimize.py)驗證讀取契約，沒有私有資料時只回報 NOT_RUN。

保留檔格式為 `held-out-observations-v1`，頂層 format、frozen_sha256、rows、sha256。每列有唯一 id、product、domain_size、domain_sha256 和 changes。依[產品定義](../mutation/products.py)的 domain() 順序，changes 用 `[從零開始的索引, 完整變更後回覆]` 列出每一項差異，其餘輸入沿用正常回覆。只接受相同欄位與型別的確定性變更。domain_sha256 綁定還原後的完整有序輸出陣列。兩份檔案的 sha256 各自排除本身的 sha256 欄位再用 [digest](../calibrate.py) 計算。摘要只能偵測資料差異，不能證明來源或保密性。

拒絕與正常版、任一已知突變或同批其他突變整域輸出相同的變體。逐案只比對原設計的 expect 欄位。holdout 為檢出數除以全部保留突變，retained 為仍檢出的原批命中數除以完整第一批命中數。不得刪除完整套件也抓不到的項目。讀過結果後再調整策略，須換另一批保留題評估。詳見[實驗紀錄](../../validation/2026-12-14-phase4b/README.md)。
