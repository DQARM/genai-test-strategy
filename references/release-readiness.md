# 產品放行準備度評估

以核可的案例基線為範圍，核對指定受測產品（SUT）的版本與環境。這份報告用來安排補驗及人工審查。放行、例外及風險接受由獲授權人員決定。沒有專案檔案時，依提供的資料逐條列出承諾、當版可採信的觀察、缺口、下一步及已知責任人，無須先建檔。

## 在專案根目錄執行

以下以 BL-001、B9、bench-A 示範，請換成真實識別。一般使用者只需要 Python 3.10 以上和 Git。Windows 可將 python3 改為 py -3。

```sh
python3 qa/tools/qa_project.py release-readiness . --baseline BL-001 --sut-version B9 --environment bench-A
python3 qa/tools/qa_project.py release-readiness . --baseline BL-001 --sut-version B9 --environment bench-A --json
python3 qa/tools/qa_project.py release-readiness . --baseline BL-001 --sut-version B9 --environment bench-A --json --html "放行評估 B9.html"
```

預設只讀取本機資料、輸出文字。`--json` 將標準輸出切換成 JSON。`--html` 只在已存在的目錄新增一份指定的 .html 或 .htm，拒絕覆寫。兩個選項可並用。工具不連線、不操作產品、不執行案例內命令，也不建立核可或關閉問題。

## 判定順序與結束碼

下表由上至下決定整體狀態。所有能核對的發現仍各自保留。若無法先確立基線，停止推論並回報 UNKNOWN。呼叫端請依狀態解讀，非零結束碼也可能有完整報告。

| 狀態 | 結束碼 | 判定 |
|---|---:|---|
| NOT_READY | 3 | 有未解的範圍內 release 問題、未處置的有效 FAIL、當版已確認的契約落差，或該落差的處置仍待核對 |
| UNKNOWN | 5 | 無法確立核定範圍、版本、環境、必要資料或格式，含基線指紋不符 |
| INSUFFICIENT_EVIDENCE | 4 | 其餘必要證據缺口，例如未測、受阻、無法判定、現行設計變更、核可或原件無法核對 |
| READY_FOR_REVIEW | 0 | 已核對的範圍未發現上述阻塞或缺口，可提交人工審查。仍須人員確認資料真實性與是否放行 |
| 命令錯誤 | 2 | 參數錯誤、ID 格式無效、輸出路徑有誤或目標已存在。檢查標準錯誤輸出 |

例如所有必要案例有相符、已結束的 PASS，原始資料及核可均有效，且無其他缺口，得到 READY_FOR_REVIEW。若只有舊版實測，當版缺證據，得到 INSUFFICIENT_EVIDENCE。若同時有未處置的產品失敗，得到 NOT_READY，仍會列出舊資料的限制。工具沒有全域通過率、風險權重或證據有效天數門檻。

## 範圍與追溯

- 讀取 `qa/baselines/<ID>.json` 的 snapshot，核對案例核可、原文指紋及同版審查。四輪須由獨立工作階段或人員明列所涵蓋的案例。沒有基線、指紋不符或範圍無法解讀時，不自行改用最新設計。
- 以基線內 scope 的 selected_case_ids、selected_ac_ids、selected_risk_ids 建立去重分母。選案建議和執行清單不改變分母。需求沿已選條件、案例及風險追到父需求，也可在核定範圍加入選填 selected_requirement_ids 列出尚無驗收條件的承諾。缺少明列範圍時，未連到任何條件的有效需求會要求確認。未核定項目無法自動由自然語言推知。
- 高風險以選填 scope.high_risk_ids 或專案已確認的嚴重度字典中明列的 high 或「高」辨識。其他代碼保留原始嚴重度與優先序，不猜測 P1 或數值含義。自訂尺度請列出高風險 ID。未選但關聯的風險仍核對暫緩決策與剩餘風險。
- 未解 release 問題依 impact_ids 核對選定範圍及上游來源。省略、空陣列或 ALL 視為全範圍。只涉及明確無關紀錄者不擋本輪。未知 ID 需要釐清。核對基線及目前問題單的影響範圍，移除標記或縮小範圍無法取代附決策的處置。當版的契約落差須核對核定依據、適用版本、環境、有效觀測來源、引用及檔案指紋。
- 新實測可以在現有 start-run 命令加 `--baseline BL-001` 明確綁定相符設計。舊 RUN 沒有 baseline_id 時只認完整設計指紋、登錄檔及案例快照一致，binding 為 DESIGN_DIGEST，不能據此聲稱曾指定某個 ID。明列不同 ID 一律排除。產品版本、環境與必要對端的精確識別均須符合。不同版本不自動沿用，若要採納另需人工核可與影響分析，本工具不轉換此類結果。
- 調整現行範圍、策略、計畫、選定案例、判準或依據時，舊觀察保留，但不再計為現行的有效證據。應先查變更，再按影響重新審查、建立新基線與重測。原始資料與歷史版本保持原狀。

## 覆蓋率

分子、分母都按不同 ID 計算。百分比為分子除以分母再乘 100，顯示至小數後兩位。零分母的 percent 為 null，畫面顯示 UNKNOWN。未知範圍不代表沒有工作。

| coverage 欄位 | 分子 | 分母 |
|---|---|---|
| requirements | 已有範圍內驗收條件且這些條件全部符合的需求 | 核定需求 |
| acceptance | 有對應案例、已審、每一個相關選定案例都有可採信的該項斷言結果，且無衝突條款的條件 | 選定 AC |
| risks | 有對應案例且這些案例及相關 AC 均符合的風險 | 選定風險 |
| design | 至少有一個選定案例步驟以 rule_refs 明列該條件及預期結果 | 選定 AC |
| created | 具備案例資料 | 選定案例 |
| reviewed | 具有同版四輪獨立審查 | 選定案例 |
| baselined | 凍結快照內存在且符合核可清單 | 選定案例 |
| execution | 有已結束、對端符合且確有 PASS、FAIL 或 INCONCLUSIVE 步驟的適用執行 | 選定案例 |
| valid_evidence | 至少有一筆當版、可核對的 PASS 或 FAIL，設計依據仍相符 | 選定案例 |

有效的 FAIL 是有價值的驗證證據，仍會阻擋放行。已有斷言不代表已有實測。多項需求可以共用一個條件，案例分母仍只算一次。案例未建立之前的全專案設計進度請看原始追溯表，此處顯示核定範圍。

## 證據、重測與人工處置

依 [執行紀錄](records.md#執行記錄) 核對檔名、快照、事件、步驟、實際時間、證據非空及 SHA-256。只有明確完成的 record-run-v1 可支持正式結果。設備型號與韌體放在 required_dependencies 的 target，Mock 或 Stub 由登錄者標 simulated。真機需求不得由模擬結果抵銷。沒有可追溯完成事件的舊紀錄只供查閱。

同一案例逐筆保留。適用的未處置失敗優先，其他結果依實際完成時間判讀，同時有不同結果列 INCONCLUSIVE。仍在登錄者另列缺口。沒有可用結果時顯示 NOT_RUN 並列原因，不證明從未有人嘗試。無法核對的舊版本紀錄只列為歷史限制。核可過的審查發現 accepted-risk 及有決策的暫緩風險列於剩餘風險，均不抵銷獨立的 FAIL 或 release 問題。

每一步以操作者實際登錄的判定為依據，原件仍需人工查核。傳輸和內容拆成不同步驟。狀態碼無法證明本文正確，無本文時內容步驟應登錄 INCONCLUSIVE。工具不作自然語言或檔案語意裁決。若一步共用多個 AC，需要逐一核對證據，不能僅靠同一筆 PASS 將所有 AC 判為符合。

選用 `--decisions qa/decisions/release.json` 讀取已有的人工判讀。此檔由人員另行提供，不寫回設計或 RUN。下列是格式示意，佔位文字須替換成實際值。

```json
{
  "baseline": "BL-001", "artifact_digest": "基線的完整設計指紋",
  "sut_version": "B9", "environment": "bench-A",
  "decisions": [
    {
      "kind": "resolved", "run_id": "RUN-001", "run_sha256": "失敗紀錄的檔案指紋",
      "retest_id": "RUN-002", "retest_sha256": "重測紀錄的檔案指紋",
      "by": "處置人", "at": "2026-12-14T10:00:00+08:00", "reason": "實際處置及驗證理由",
      "evidence_ref": "qa/decisions/retest.md", "evidence_sha256": "人工處置原文的檔案指紋"
    }
  ]
}
```

- resolved 要求相同案例、版本、環境與基線的有效 FAIL 及另一筆 PASS，重測開始晚於失敗完成，人工處置時間不得早於重測完成。報告保留原失敗與處置，沒有自動關閉缺陷。
- assertion 用於歸屬共用步驟的觀察。保留上述共同欄位與通過的 run_id、run_sha256，移除兩個 retest 欄位，改填步驟 n、單一 ac_id、該步驟的實際證據 path。每個適用 AC 一筆。處置須在執行完成後。錯誤引用或指紋不符列為缺口。
- 這些檢查無法驗證簽署者身分、權限、產品內容或輸入資料真實性。分享報告前確認可揭露範圍，報告內含觀察、路徑及人員資訊。

## JSON 與網頁

頂層 status、baseline、sut_version、environment、artifact_digest、assessed_at 表示評估結論與目標。execution 為每個選定案例單一狀態的計數。coverage 含 numerator、denominator、percent。trace 列需求、條件、風險、案例及其關聯，history 保存各 RUN 的原狀態、步驟、對端、適用限制及核對錯誤。issues 的 level 為 blocker、gap、unknown 或 info，列 reason、action、owner、ids、related、refs。高風險、未覆蓋項目、殘餘風險、條款、人工處置與建議另有清單。

HTML 與 JSON 由同一次評估產生。以瀏覽器直接開啟 HTML，選問題類型、輸入關鍵字或清除篩選。點選紀錄 ID 追到條件、風險、案例與歷史。篩選不會重新計算統計。原有 [案例閱讀頁](report.md) 保持獨立。

## 同源提示與放行判定

JSON 的 `same_source` 及網頁的[同源偏誤分析](same-source.md)沿用該基線，在指定版本和環境核對契約、對端及執行紀錄。文字摘要列計數與有共同來源或假設的警示。舊版、不適用、依賴不符或未完成的執行無法補足當版實測，仍保留在歷史。若同一步驟含多個斷言，不把步驟附件直接當作每項驗收的證明。分析沒有新增放行門檻，不抵銷產品失敗、既有契約矛盾或證據缺口。發現新問題須由有權人員依原流程處理。
