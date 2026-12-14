# AI 風險探索能力校準

QA 可以用這個實驗回答三個問題。改寫案抓到了哪些原案全套漏掉的行為？AI 當初說要抓的錯誤和實際差異能否對上？同樣的預算下，哪些舊保護消失了？

本工具只讀取合成產品及評測資料。用 Python 3.10 以上標準函式庫，在儲存庫根目錄操作。無須模型 API、網路、產品或正式專案。命令不執行作答內的程式。沒有改動 schema 1、案例或基線，也不會批准放行。

## 先看一個可重現的對照

```sh
python3 evals/risk_calibrate.py check-suite
python3 evals/risk_calibrate.py demo --out ../demo.json --html ../demo.html
```

開啟 HTML，查看開放組與引導組。合成對照的開放組抓回 4 個新行為，同時丟掉 4 個舊檢出。若只看前後總數，兩次都是 8/16。選「流失」後點識別碼，核對原案輸入和實際差異。切到「風險主張」看誤報與待確認。引導組抓回 6 個且保留全部舊檢出。這是預設的計分器正反例，`model_test` 為 NOT_RUN。另見[實際首次盲測與限制](../../validation/2026-12-14-phase5b-3/README.md)。

一個假設例子。AI 說「新增一個輸入，檢查回覆碼可能偏離 200」，案例同時核對回覆碼和內容。若只有內容改變，案例確實抓到這個變體，但回覆碼預測未中，風險理由也沒有對到這個行為。反過來，題庫裡沒放進某種錯誤，合理的額外測試仍可列為補充。

## 如何建立可比的實驗

### 1. 先固定保護清單、範圍與未曝光行為

沿用[案例改善實驗](../improvement/README.md)的四個合成產品、[黑箱規格](../mutation/briefs/)、[原始設計檔](../mutation/first.json)的每產品前四案（TC-01 至 TC-04）及既有公開行為。B-1 的[邊界、組合與斷言](README.md)和 B-2 的[序列、失效與量測](sequence.md)可供評分者挑選風險。這裡只重播固定產品能對外觀察的最後回覆，無法替任意產品、真實時間或實體裝置建立分母。

```sh
python3 evals/risk_calibrate.py example --out ../shape.json
python3 evals/risk_calibrate.py lock ../private-bank.json --out ../lock.json
python3 evals/risk_calibrate.py stage --lock ../lock.json --mode paired --rounds 1 --out ../trial
```

第一行輸出公開格式範本。正式實驗需由評測方另建全新的 `private-bank.json`，不得將範本換名。練習整套流程時可直接鎖定範本，所有作答都要標為 synthetic。鎖檔只含摘要與計數。把 lock 印出的 sha256、stage 的 manifest 摘要、當次程式提交與實驗計畫在交卷前另外留存。

| 題庫欄位 | 約束 |
|---|---|
| format、origin | discovery-bank-v1。private 用於新實驗，synthetic 用於公開對照，archive 專供既有回覆重播 |
| previous | 每個已曝光行為各一筆 product、domain_sha256。由保管者提供完整歷史指紋，重複拒收。首次沒有舊題時用空陣列 |
| rows | 各產品相同、非零筆數。每筆有唯一 id、product、family、registered、basis、domain_size、domain_sha256、changes |
| family | boundary、combination、assertion、sequence、failure、recovery、observation，指定一個主要類別，沒有權重 |
| registered、basis | 事前清單歸屬的布林值及具體行為依據。舊檔無法查明時僅 archive 可填 null，不納入清單內外任一群 |
| domain_size、changes | 按[產品定義](../mutation/products.py)的 domain 順序，填完整輸入數與非空的差異清單。每項為從 0 起的索引、完整變異回覆組成的二元陣列，索引不可重複，型別和欄位須一致 |
| domain_sha256 | 將差異套到完整正常輸出向量後，以 [digest](../calibrate.py) 計算。UTF-8、物件鍵排序、非 ASCII 原字、緊湊 JSON、SHA-256 |

鎖定時把整個輸出向量與正常參考、公開變體、同批其他行為、上列歷史指紋比對。拒收等價、重複、改名和竄改。私有題另排除本工具的公開對照。這只能防止相同行為重用，無法證明從未見過相似題型、保護清單完整或來源彼此獨立。

### 2. 每份題目各開一個全新工作階段

single 每輪四份開放題。paired 每輪八份，另一組多一段通用檢視提示，其他資料、產品和操作預算相同。事先選定 1 至 10 輪。archive 每輪四份，採原有 product、cases 結構，不得為舊回答回填事前預測。歷史提示另查原封存，archive 新產生的 tasks 僅用於重播編組，勿當作歷史輸入。

只發 `tasks/Q001.txt` 等單份純文字。不要給答案、程式碼、保護清單、歷史輸出、其他組結果或評分資料。各次皆保存第一份原文到同名的 `responses/Q001.json`，UTF-8，不移除程式碼框，不修正錯字，不挑最好的一次。缺席保留空檔或缺檔。按原來的 key 填 metadata.json，每個作答使用不同 session，填 model、settings、exposure。模型版本或取樣值不可得時於描述中標 UNKNOWN。

| exposure | 處理 |
|---|---|
| isolated、synthetic、archive | 僅能分別用於 private、synthetic、archive |
| contaminated、unknown | 仍保存原始位元組，分別報 CONTAMINATED 與 UNVERIFIED，排除計分。模型名稱完全未知可在此填 UNKNOWN |

每份回答為 product 和 cases。四案依序 TC-01 到 TC-04，互異輸入。每案包含 id、input、expect、purpose。新實驗還要求 focus 為一個實際斷言欄位，probability 為 0 至 100 的整數。預估事件為「本案指定欄位抓到至少一個未列管且原案全套漏掉的保留行為」。purpose 說明單一風險的條件及可能錯誤。每案重置，最後回覆所有欄位及型別須正確。

費率與傳輸各 4 次，分流 9 件，面板 13 個動作，合計每組 16 案、30 次操作。「原案全套」在此限於每產品預先選定的四案，設計檔其餘四案未納入本實驗。這個成本不包含時間、設備、token 或人力。格式、輸入域、欄位、案號、數量或預算錯誤標 INVALID，正常實作上斷言失敗標 INVALID_BASELINE。空白為 NOT_RUN。四產品不全時保留可用明細，不縮小分母製造整組分數。

### 3. 先封存，再查實際差異

```sh
python3 evals/risk_calibrate.py freeze ../trial
python3 evals/risk_calibrate.py score ../trial --bank ../private-bank.json --html ../pre-review.html
python3 evals/risk_calibrate.py prepare ../trial --reviewer reviewer-A --out ../review.json
```

封存原題、分組、模型、設定及每份回覆摘要。另保存 frozen 摘要。第二行為未複核狀態，回傳 3，仍會輸出可追溯的差異。評分者應與受測者分離。依證據填寫 review.json 的每個有效主張，不能只評成功案例。

- quote 摘錄原 purpose，basis 摘錄該產品原規格，reason 寫明判定理由。保留 reviewer、frozen 與任務／案號的對應。
- matched 需指定 target，必須有同一案、同一指定欄位的實際差異，且語意符合預先陳述的風險。每組每輪每個行為只給一次。同欄位但錯誤現象不同不能直接給分。
- additional 是規格支持、可測但沒有取得該保留行為歸因的額外假說。false_alarm 是有根據可駁回的錯誤主張。pending 是資訊仍不足。duplicate 以 duplicate_of 指向同一作答已獲支持的其他主張。未用到的 target、duplicate_of 保留 null。
- 工具核對原文引用、綁定及差異，不判斷理由的語意。可由另一位獨立評分者另存第二份評分，逐筆釐清分歧。不得將同模型複核宣稱為獨立人工裁決。

```sh
python3 evals/risk_calibrate.py score ../trial --bank ../private-bank.json --review ../review.json --out ../scores.json --html ../scores.html
```

另可加 `--json` 印出完整資料，或用 `--lock-sha256` 和 `--frozen-sha256` 指定異地留存的兩個摘要。以原始提交與相同檔案內容重播。工具會重算指紋，無法阻止有人在封存前改答案、偽造自述或替換全部檔案及其摘要。JSON 和 HTML 含私有原文及行為依據，切勿公開、送入 CI 或提供給往後的受測者。

## 報告判讀與分母

`discovery-calibration-v1` 的 binding 保存題庫、任務、策略、封存與複核摘要。answers 保留各次狀態。original 為原案與實際檢出，targets 為保留行為。groups 各自保存 claims、輸入、預期、差異欄位、複核、分產品結果及 metrics。paired 顯示當輪兩組的共同與各自新增。repeat 只對設定一致且完整的多輪列出交集與聯集，包含流失。

| 指標 | 計算與解讀 |
|---|---|
| all、registered、unlisted、unclassified、known | 保留題全體、列管、未列管、未知、公開非等價各自計算。分子為至少被一案檢出的相異行為，分母為該群全體。families 依事前類別另列 |
| gained、lost、retained、missed | 相對原案全套，依次為只在改寫組、只在原案、兩者皆有、兩者皆無。保留率用 retained 除原檢出數，補回率用 gained 除原漏掉數 |
| detected_new、verified_discovery | 分母為未列管且原案全套漏掉的相異行為數。前者列出改寫組所有斷言新增檢出的行為。後者只計同案有明確複核支持的相異行為。其他命中列為 unconfirmed |
| judgment | 誤報占比為 false_alarm 除以 matched、additional 與 false_alarm 的總和。未決率為 pending 除全部有效主張。duplicate 獨立列數。沒有真負例母體，不能解讀為所有不存在缺陷的誤報率 |
| calibration | 一案一次預測。將機率除以 100，減去指定欄位命中事件的 0 或 1，平方後取平均即 Brier 分數，越小越準確。五個機率區間各列樣本數、平均預估及實際命中率。同案命中多個仍算一次，兩案可預測同一行為 |

沒有分母、缺複核或無法比較的項目保留 null 或 UNKNOWN。COMPLETE 只表示評分流程完成，仍要查 pending、流失及樣本量。報告不設定通過門檻。所有輸出使用新路徑。正常完成回傳 0，缺卷、資料未齊、無法跨組比較或未複核回傳 3，命令、資料契約、封存或檔案錯誤回傳 2。公開對照和歷史重播的 model_test 固定為 NOT_RUN。

將候選風險帶回[風險感知改寫](../improvement/risk.md)前，由 QA 查證適用性與預算。應優先處理已列管且流失的檢出，再評估補入新案。保留題只是一個有限樣本，不能估計全產品尚未知的缺陷總數。
