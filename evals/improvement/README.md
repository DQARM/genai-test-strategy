# AI 測試案例改善（AI Test Case Improvement）

同樣的 16 個位置，將一個看似普通的輸入換成更容易發現錯誤的輸入，可能同時失去一個邊界。這個實驗讓維護者在接受改寫前，看清哪些錯誤開始抓得到、哪些舊錯誤又逃過了檢查，以及提供已知漏測提示的效果。見[首次實驗](../../validation/2026-12-14-phase4c/README.md)。

這是 [突變測試](../mutation/README.md) 的合成實驗。若只想從原案挑選子集，請用[案例集最佳化](../optimization/README.md)。工具沒有連線模型、操作產品或修改 QA 專案的功能。一般使用者無須安裝新套件。

已有 QA 指定的必保條件時，先看[風險感知的案例改善](risk.md)。它可以讀取原始凍結答卷、列出需要多少案與時間，以及同時保住原案和改寫案檢出的候選組合。這裡的 assess 和 --suggest 原有計分及單案試算均不變。

## 先試一次

在儲存庫根目錄以 Python 3.10 以上執行。輸出需選尚未存在的檔案。

```sh
python3 evals/improve.py check-suite
python3 evals/improve.py demo --suggest --out ../demo.json --html ../demo.html
```

合成範例用固定資料重現「公開進步、另測退步」。看報告的新增與退步，點產品連結或用「退步」篩選，展開原案及交卷的預期欄位。選「修補」查看一個等成本的替換建議。檢查會失去哪些輸入條件，另核對需求、風險與核可紀錄，再決定是否提出新修訂。此命令不會寫回案例。合成對照標示 synthetic，絕不計入實際模型表現。

## 怎麼做一次新的對照實驗

1. 評測者先準備四個既有規格的等量新變更及過去保留行為指紋。以正常實作與獨立參考計算交叉核對。工具只讀資料，不匯入外來程式或執行交卷內容。先執行 lock，將輸出的摘要另存至受控紀錄，再 stage。建議由未參與設計與作答的人保管保留題。
2. stage 在儲存庫外的新目錄建立亂序的 tasks、空的 responses、metadata.json 與 manifest.json。每輪每產品各一份 review 和 feedback。兩組都拿到產品規格、同一組原案與同樣的限制。只有 feedback 多一段公開突變漏測的行為說明。原案取自[原始設計](../mutation/first.json)各產品前四案，拒絕換題、少交、重複輸入與多算步數。
3. 每個任務使用獨立新工作階段，僅給對應的 Qnnn.txt，不給其他組作答、實作、評分資料、分派表、原始碼或先前保留結果。封存第一次原文到 responses/Qnnn.json。禁止挑答、補寫、修 JSON 或給提示重答。未作答保留缺檔。每份填 metadata.json 的 session（唯一代號）、model、settings（未知填 UNKNOWN）、exposure（isolated、unknown、contaminated 或公開對照專用 synthetic）。不得混用實際與合成作答。
4. freeze 只封存原始位元組摘要、出處與任務關聯，不需保留題。另保存整個任務目錄及凍結檔，記錄摘要。assess 重建任務、核對雜湊與預算，再計分。只跑公開評估可略去最後一行的兩個資料選項。兩者缺一會報錯。
5. 第一次結果固定後才能看保留題及另做修補。發布時只提供彙整分數、限制和識別摘要。JSON、HTML、任務、原始回答、保留檔及修補內容都可能洩題，勿提交或貼到公開 PR。更動輸入、工具版本或已揭題後的重測請分批保存。

```sh
python3 evals/improve.py lock --challenge ../new.json --exclude ../prior.json --out ../lock.json
python3 evals/improve.py stage --lock ../lock.json --rounds 2 --out ../trial
# 各自作答並記錄工作階段後
python3 evals/improve.py freeze ../trial --out ../frozen.json
python3 evals/improve.py assess ../trial ../frozen.json --json
python3 evals/improve.py assess ../trial ../frozen.json --challenge ../new.json --exclude ../prior.json --suggest --out ../measured.json --html ../measured.html
```

## 資料與限制

- 保留檔是 `{"format":"improvement-challenge-v1","rows":[...]}`。每列 `id` 獨一且不同於公開突變，`product` 使用 fees、sorter、links、panel。`domain_size` 是[產品定義](../mutation/products.py)按 domain() 順序的完整筆數。`changes` 列出所有變動的 `[從零起算的索引, 完整回覆物件]`，其餘等同正常版。欄位與型別要一致。`domain_sha256` 為重建後完整回覆陣列的 SHA-256。沿用 [digest](../calibrate.py) 的 UTF-8 排序鍵 JSON 格式。可參考 [control](trial.py) 的純合成產生方式。
- 排除清單是 `[{"product":"fees","domain_sha256":"…"}]` 形式的 JSON 陣列，第一次且沒有歷史時為空陣列。會檢查正常等價、公開重複、同批重複及所列歷史重複，改名無法避開內容比對。程式無法自行得知遺漏的歷史資料、檢查設計者是否曾看過題目，或證明封存時間。摘要用於核對一致性，無法取代存取控制、外部時間紀錄或評測者誠信。
- 預設兩輪，可選 1 至 20 輪。每份回答只有 product 與 cases。沿用 TC-01 到 TC-04 順序，每案只有 id、purpose、input、expect，必須有理由、域內輸入及全部回覆欄位。四個產品各 4 案，操作數依序為 4、9、4、13。每案從初態開始，只看最後回覆。整數和布林分開核對。理由的語意品質需人工判讀。
- 任務變更、摘要不符、重複工作階段或保留資料對不上會停止。缺卷為 NOT_RUN，污染為 CONTAMINATED，隔離不明為 UNVERIFIED。壞資料或超預算為 INVALID_RESPONSE。只要正常版有一個預期不符，整份產品作答標 INVALID_BASELINE，保留錯誤欄位且不計分。相關組別的總數及配對為空，其他可用產品仍列出。結束碼 0 表示完成所要求的評估，未要求的保留題標 NOT_RUN。3 表示有未計分的作答，2 表示輸入、契約或檔案錯誤。
- 讀取原封存需使用當時的題目、產品、設計指引和工具。若複製時自動轉換換行，位元組摘要可能改變，請保留原始檔。所有結果都受有限域、觀察欄位、模型設定、實驗產品及題目選擇限制。

## 怎麼讀結果

`test-improvement-v1` 的 answers 保存每份作答狀態、原始摘要、案例、改動 diff、流失的輸入條件 lost_conditions 及新增與退步的斷言 evidence。known 和 holdout 各自有 results、paired、consistent。每組有 overall、by_product 和逐突變對應案例 detected。先核對正常版，至少一案的預期和突變版輸出有欄位差異才算檢出。相同突變在同組只計一次。

| 指標 | 如何計算 |
|---|---|
| score 檢出率 | 本組檢出數 / 該批不同且可區分的突變數。公開版排除 4 個等價變更 |
| gained、lost、net | 改寫後才抓到、原本抓到但改寫後漏掉、兩者數量之差 |
| preservation 保留率 | 前後都抓到 / 改寫前抓到 |
| recovery 補回率 | 改寫後才抓到 / 改寫前漏掉 |
| missed | 原案及本組都漏掉 |
| paired | 同輪兩組都抓到、各自獨有、都漏掉及提示組淨差 |
| consistent | 至少兩個完整輪次中，該組每輪都新增、每輪都失去或每輪都漏掉的項目交集 |

零分母百分比為 null。重複使用相同保留題不能當成更多獨立缺陷。合成題上的檢出率無法推算真實產品品質或決定放行。

## 修補建議如何產生

`--suggest` 才會在評分後產生 repair，標為 EXPLORATORY。限有效且有退步的產品，逐一試換一案。候選要與其他案例不同、操作數相等，並同時保住原案及交卷已檢出的所有變更。優先減少相對交卷消失的[輸入條件](../optimization/experiment.py)，再選額外檢出多者，同分依是否沿用舊輸入、案例順序、域內順序。列出可行數與首選，無解為 NO_SINGLE_SWAP。未提供保留檔時只依公開題試算。建議只保障列入的檢出集合，仍可能移除必要邊界、步驟或其他風險。請重新審查，另用未見題目驗證。
