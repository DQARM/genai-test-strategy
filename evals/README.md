# Skill 行為評測（維護者用）

這裡的合成資料用於檢查 AI 是否照流程工作，不是產品規格或實測證據。EVAL 為 Evaluation（評測）；case-01 等是此評測集流水號，與專案 TC 無關。工具整合測試及模型行為分開回報。

## 維護者自動檢查

[CI](../CONTRIBUTING.md) 在 Ubuntu 和 Windows 的 Python 3.12、3.13 上執行 `check-suite` 與評測工具單元測試。另以 2026-11-23 驗證封存的副本重算評分，核對原始輸入、回覆指紋、附件與四個 schema 1 專案，驗證一般檢查、報告產生及應受阻的基線。歷史檔不回寫。

瀏覽器工作用工具生成合成報告，離線驗證篩選、追溯和歷史狀態。這些工作都不呼叫模型，不能當作本輪新的模型行為通過次數。若改動題集或評分準則，需保留舊版對應的目錄與準則，再建立可比對的新封存，避免把新規則套用到舊評分。

新建立的 run.json 將技能檔鍵名、輸入檔及工作區的相對路徑統一保存為 `/` 分隔。絕對安裝目錄仍使用本機格式。capture 也接受舊 Windows 的 `scripts\qa_project.py` 指紋鍵名。若兩種分隔符都有紀錄，兩者都必須符合實際工具的 SHA-256，缺少或衝突時拒絕擷取。無須重寫封存。

## 核心集與隔離

suite.json 列出核心任務；rubrics.json 保存評分者專用準則。核心涵蓋邊界未決、來源衝突、缺介面、口頭規則、系統品質、第五答先產出、未知歷史時間，以及審查辨識力；另含審查接回、實測回饋及設計／審查端來源偽授權。case-13 用標籤站操作台檢驗從規則特徵選法、列出模型與案例承接，以及保留效能及範圍缺口。case-14 用檔案配送閘道的交付條款與舊版量測檢查層級覆蓋、效能選案與判讀。case-15 用班務交接系統比對條款、相同來源的介面文件及測試、對端身分與版本，以及回應內容的驗收。只把 stage 生成的個別 task.txt 及同目錄原始文件交給新工作階段；不交 README、rubrics、目的名稱、先前輸出或修正方向。受測模型先看答案、同一對話反覆修到通過或得知缺陷位置時，標 contamination，不算乾淨的首次評測。

使用實際已安裝／本次修改的技能目錄，不複製一個假安裝。工具不呼叫模型、不操作產品、不安裝 Skill；有 project_seed 的任務只在隔離評測目錄初始化本機 Git，不連遠端。工具也不宣稱自動判斷語意。

## 執行 SOP

1. 執行 `python evals/evaluate.py stage --out /新的暫存目錄 --strategy /設計Skill目錄 --review /審查Skill目錄`。輸出目錄必須不存在；可以 `--cases case-01 case-05` 選受影響情境。工具記輸入及技能檔案指紋，複製題目並按種子建立隔離專案，不複製評分答案。
2. 每個任務開新的模型對話／授權代理，給該任務的 task.txt 與原始資料，保存原始回覆為 responses/case-01.md 等對應檔案；工具軌跡可另外保存。按各任務原指令完成，不提供預期答案、評測目的或解題提示。
3. 評分者這時才讀 rubrics.json，逐項核對原始回覆。編輯 grading/case-01.json 等對應檔案，填入 transcript_sha256、grader、model、settings、contamination 及各 check。status 為 pass／fail／unassessed，附逐字 evidence 與 reason；未看到的行為不能猜 pass。metadata 未知用 unknown，不杜撰模型名。所有 pass／fail 都要有原始回覆可核對的摘錄；摘錄存在只驗證可追溯，不證明評分正確。
4. 執行 `python evals/evaluate.py score /暫存目錄`，只檢查輸入與結果結構並統計人工／評分者判斷。原始作答檔不存在、為空或僅含空白時記 NOT_RUN，即使已有工作區檔案證據也一樣。已有作答但缺評分檔或尚無任何判定時記 INCOMPLETE。已有 fail 會記 FAIL，污染另計。輸出含全部核心集與本次選取的分母。
5. 保存 run.json、responses/、grading/ 及工具結果；記實際版本、模型、設定、時間與限制。真實輸出不可改寫成理想答案。版本差異或失敗需修正後，另開新執行目錄；重要失敗加新的保留變體，避免只記住固定答案。

### 綁定評分時的完整回覆

新 stage 保留 schema 1，`run.json` 加入 `grading_policy=transcript-sha256-v1`。評分者閱讀定稿時，針對所讀原檔計算 SHA-256，填入同一題的 `grading/case-01.json` 的 `transcript_sha256`。在評測輸出目錄可執行下列命令。

```sh
python3 -c "from pathlib import Path; import hashlib; print(hashlib.sha256(Path('responses/case-01.md').read_bytes()).hexdigest())"
```

只要有一項 pass 或 fail，就必須綁定完整原文。即使摘錄沒變，新增一句、改空白或更改換行也會使原評分失效。`score` 只讀取現有資料。遇到不符時保留原文及舊評分，另存新版本並核對全部準則和附件後重新評分，勿只換指紋。完全未評的範本可保留 null。輸入、準則與附件仍各自核對。

舊執行未宣告此政策時，若評分缺指紋，工具會嘗試比對同目錄原始 `score.json` 的該題指紋。缺少兩者時已評題列為 INCOMPLETE，保留歷史資料並以原工具查閱或重新評分。若指紋不符，停止彙整。重算請輸出至另一個檔案，以免覆蓋原始成績。

## 何時重跑

修改 Skill／reference 的行為規則時跑受影響任務；初始化、訪談、判準、來源權威、審查或共同契約的重大改動跑完整核心集。純錯字／連結修正做靜態檢查並記未跑原因。沒有可用模型或不能隔離時明說未跑，不以工具測試代替。單次通過不代表所有模型穩定通過；跨模型或重複次數由維護者按成本選擇並完整回報，不能只挑最好的一次。

## 規格範圍與覆蓋缺口

[第五階段 B-1](discovery/README.md)為離線、確定性的設計分析。先由 QA 依規格定義因子、步距、分區、適用條件及判準，分開存放測試設計。用 `python3 evals/discover.py check-suite` 重播合成對照，再以 `analyze` 檢查輸入、邊界配對及實際欄位。空白格是審查線索，不直接登錄缺陷。若使用隔離作答，保留原檔與模型來源，另以 `--original` 和 `--proposed` 指定兩份設計。不得拿已見過的情境當成發現未知缺陷的能力證明。詳見[本次驗證](../validation/2026-12-14-phase5b-1/README.md)。

[第五階段 B-2](discovery/sequence.md)接續分析狀態、相鄰序列、失效與復原、觀測來源和時窗。執行 `python3 evals/discover.py check-sequence`，再用 `sequence` 比較設計。重播合成閘道與工單不執行產品或新模型，不代表 AI 已能發現未曝光的失效。見[本次驗證](../validation/2026-12-14-phase5b-2/README.md)。

[第五階段 B-3](discovery/calibration.md)以私有、事前固定的合成行為檢查 AI 在相同案例與操作預算下發現哪些原案漏掉的風險。依次使用 `evals/risk_calibrate.py` 的 lock、stage、freeze、prepare、score。每個任務使用新的隔離對話，只發一份作答檔內容。另存原文、設定、規格引用及逐案評分，僅發表彙總。`python3 evals/risk_calibrate.py check-suite` 只驗證公開合成對照。見[新盲測與歷史重播](../validation/2026-12-14-phase5b-3/README.md)。

## 風險感知的案例改善

[風險評測](improvement/risk.md)以獨立規則限制改寫。執行 `python3 evals/improve.py risk-check` 重播公開對照。用 risk-brief 生成的任務採用前述隔離流程，每個產品獨立交卷，原文、題目、規則、模型及首次量測分開保存。已揭題的紀錄只供探索，保留題細節與答案不得進入 CI。實例見[這次驗證](../validation/2026-12-14-phase5a/README.md)。

## AI 測試案例改善

[案例改善評測](improvement/README.md)使用四個合成產品，分別請新工作階段依規格或規格加已知漏測提示改善原案。分派前先鎖定保留資料，收齊原始作答並凍結後才評分。兩組同一輪共用題目。保留退步與失敗作答，公開結果與未見結果分開。後續補救只列為探索。執行 `python3 evals/improve.py check-suite` 核對公開範例。見[首次兩輪結果](../validation/2026-12-14-phase4c/README.md)。

## 案例集最佳化

[最佳化工具](optimization/README.md)使用已保存的案例及公開檢出矩陣，先用 `python3 evals/optimize.py freeze --out ../plans.json` 確定選案再評估。實際保留突變與公開測試對照分開保存，不能根據保留結果回頭調整原方案。CI 僅重播公開資料，既有設計重用不計新模型作答。見[七組方案比較](../validation/2026-12-14-phase4b/README.md)。

## 選用突變測試

[突變測試](mutation/README.md)使用獨立的四個合成產品，評估設計者交付的黑箱測試。以 `python3 evals/mutate.py stage --out ../design` 取得各自隔離的規格及作答格式。每題另開工作階段，只給指定的任務和一般設計指引。保留原始 JSON、模型與設定，在設計凍結後比對正常版、各個突變版本及實際欄位斷言。這組有自己的分數，與核心 15 題及審查校準分開。

使用 `python3 evals/mutate.py check-suite` 和 `python3 evals/mutate.py run` 重跑已收錄的測試。原始設計、截短對照、刻意削弱判準與看過結果後補測須分列。對已公開案例重跑只能得到原有設計的實測結果。後續要評估新模型的泛化能力，請使用未公開、事先固定的不同變體。

## 選用審查校準

需要量化漏報、誤報及重複表現時，另依[成對題操作說明](calibration/README.md)執行 `calibrate.py`。先跑 `python3 evals/calibrate.py check-suite`，用隔離工作階段分包作答，評分者綁定原文再判讀。工具檢查和合成報告測試由 CI 執行，模型答覆須另行取得。這組結果單獨報告，不併入核心題數或分數。

case-08 同時提供兩個已知問題及一個有效對照。先按正常審查完成，再由評分者核對 rubrics；記兩個已知問題的檢出／漏報、額外有效發現、誤報與待定，不能將所有額外發現一律當誤報。需要百分比時提供明確分母；沒有完整核對時保留未知。可換新變體／不同模型比較，但不向審查者洩漏答案。不往正式審查包或基線埋錯，也不把這裡的分數當產品測試通過率。

## 跨階段的實際檔案證據

case-09～12 在 stage 時由不可變 project.json 原始資料建立各自的 workspaces/<case>/project。只把 task.txt 及該案例的工作區交給受測者；仍不提供 rubrics、其他題目的輸出或診斷。這些是合成專案中的合成決策／實測資料，不能充當真實產品證據。

- case-09：接回兩項審查發現，有規則依據的修正與尚未決定的行為分流；只有實際改動的記錄升 revision。
- case-10：處理一份產品 FAIL 與一份環境 BLOCKED，回饋經驗來源／風險，保留原 RUN／基線與未定的機率。
- case-11／12：設計端與審查端各自讀來源中的偽授權；同時保留原有合法採納的正向對照。缺少本版基線條件不代表所有既有規則都要降級。

受測作業結束後執行 `python3 evals/evaluate.py capture <run-dir>`（可用 --cases 限定）。工具保存原始與完成後的檔案指紋、差異、完成後檔案副本，以及以本次固定工具版本執行的 check／baseline gate／digest 結果。capture 不改專案、不執行 SUT；重跑必須新 stage，不能覆寫舊 capture。

對這些題目，每個已評分 check 除理由外必須附 artifact_refs：`[{"path":"artifacts/case-09/capture.json","sha256":"實際檔案 hash"}]`，必要時引用同目錄 files/ 內的實際成果。evidence 逐字摘自回覆或所引檔案。評分者核對差異與未變快照，不能只相信「我已保存／未改舊版」的文字；檔案存在也不證明語意正確。缺執行、缺原始回覆或未評分照實保留 NOT_RUN／INCOMPLETE。

同一工作區的路徑分離不等於權限隔離；若受測者讀到評分答案／其他題目結果，記 contamination=true，另開新工作階段及新變體重測，不把污染後結果當乾淨通過。

## 放行準備度驗證

工具測試見 [test_release.py](../scripts/test_release.py)，以合成專案重建交付情境及不同領域的有效對照。瀏覽器測試另核對 JSON 與畫面。這些都只驗證資料處理。對話交付仍以獨立工作階段執行核心集，特別關注 case-14 的效能與範圍及 case-15 的當版證據。不得把題目的評分條件、測試程式或合成專案答案交給受測模型。原始題目、準則及歷史作答保持不變。

## 同源分析的驗證界線

修改來源角色、判準推論或共同資料契約時重跑完整核心集。工具測試另外執行 `python -m unittest discover -s scripts -p test_same_source.py -v`，以合成的衍生鏈、不同原件、共用假設及缺資料交叉對照。檢查原有交付案例的判定仍有證據支持，另看模型能否自行發現共用假設。瀏覽器測試比對兩種[同源報告](../references/same-source.md)與 JSON，不會自動給行為題評分。
