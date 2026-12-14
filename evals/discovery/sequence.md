# 狀態轉移、失效與可觀測性分析

[條件矩陣](README.md)檢查某個輸入組合是否有完整斷言。本頁再追問，先後順序改變、操作失敗或需要復原時，是否從正確初態開始，並且知道每一步該在哪裡、何時、用什麼判準確認結果。

這是離線的測試設計分析。只讀取明確提供的模型與案例，不操作設備、不執行故障注入、不讀寫正式 QA 專案。報告中的狀態、量測時間和結果都是規格或計畫。沒有實測證據，不能宣稱產品成功或失敗。

## 先看兩個合成範例

在儲存庫根目錄用 Python 3.10 以上執行，只需要標準函式庫。輸出請給新檔名。

```sh
python3 evals/discover.py check-sequence
python3 evals/discover.py sequence --html ../gateway.html --out ../gateway.json
python3 evals/discover.py sequence evals/discovery/dispatch-sequence.json --html ../dispatch.html
python3 evals/discover.py sequence evals/discovery/dispatch-sequence.json --length 4 --json
```

第一行核對公開正反例。其餘三行的預期結束碼依序為 3、0、3。第三行只檢查到相鄰兩步，第四行把三步及四步序列也納入，會發現更長的重試缺口。

**[閘道名單](gateway-sequence.json)**　切換原案與提案，在「失效後復原」找 CUT 和 DROP。前者在寫入時失電，提案只走到重新供電，沒有驗證啟動完成後名單是否殘留。後者走到重連，但 IPv6 的觀測計畫為 9,900 ± 200 ms，超出此例允許的 0 到 10,000 ms。按步驟看判準、計畫與來源。這個缺口不代表網路真的逾時。

- 「狀態 × 事件」中，writing 時再次 add、active 時 power_loss 都沒寫規則，請先釐清。明列排除的格子可查依據。排除只代表這次不評估。
- 「同回覆異狀態」顯示同一來源的 200 回覆可能代表 writing 或 active。PERSIST 案在重啟後以管理介面代替對端，並漏掉 IPv6 觀測。即使狀態名稱正確，仍無法判定轉移設計完整。
- 各項卡片可跳到明細，支援搜尋、變化篩選與分頁。點定位代碼可查看最短前置路徑與案號，點案號則標出相應步驟。逐案列出異常，同一項目有其他完整案例也不會隱藏紀錄。

**[工單重送](dispatch-sequence.json)**　原案涵蓋全部四個轉移，卻漏了重送後再次逾時。原案分開測到 AGAIN 和 DELAY 仍不足。提案在同一案連續觸發兩次逾時與重送，並依合成規格核對接收端只有一張工單。相鄰轉移覆蓋由 4/5 增為 5/5。

## 自備模型

複製一份上述 JSON，先由 QA 依[獨立來源](../../references/same-source.md)、[測試設計方法](../../references/test-design.md)和[失效機制](../../references/failure-modes.md)確認模型及範圍，再比對案例。請將會影響結果的歷史或動態條件編入狀態。例如「已暫存」和「已提交」需要不同的斷電預期。以下為最小可執行模型。

```json
{
  "format": "sequence-model-v1",
  "product": "panel", "scope": "指示燈", "basis": "合成規格 L1",
  "contexts": ["auto"], "initial": "idle", "states": ["idle"], "events": ["tick"],
  "state_source": "lamp", "sources": {"lamp": {"kind": "state", "group": "display"}},
  "transitions": [
    {"id": "T", "from": "idle", "event": "tick", "to": "idle", "kind": "normal", "basis": "L1 維持待命"}
  ],
  "original": [],
  "proposed": [
    {"id": "TC-01", "context": "auto", "setup": {"source": "lamp", "value": "idle"},
     "steps": [
       {"event": "tick", "checks": {"state": {"source": "lamp", "value": "idle"}}},
       {"event": "tick", "checks": {"state": {"source": "lamp", "value": "idle"}}}
     ]}
  ]
}
```

```sh
python3 evals/discover.py sequence ../spec.json --original ../before.json --proposed ../after.json --length 3 --html ../review.html --out ../result.json
```

兩份外部檔可分開使用，每份只含 `product` 和 `cases`。產品識別要與模型相同，案例格式同原案或提案陣列。只替代本次分析的對應設計。保留原始答卷與雜湊，請勿把已見過的範例當作盲測。

| 欄位 | 用法 |
|---|---|
| format、product、scope、basis | 固定 sequence-model-v1、產品識別、適用範圍、已確認依據。與正式專案 schema 1 分開 |
| states、initial、events、contexts | 有限狀態、唯一初態、事件及固定條件清單。每案只用一個條件，例如機型或模式。多條件組合應列已確認可行的組別 |
| sources、state_source | 來源名稱對應 kind 與 group。kind 可為 state 狀態、ack 回覆、effect 外部效果、fault 失效觸發、measure 量測。group 代表共同來源。state_source 指向狀態來源 |
| transitions | 每筆有 id、from、event、to、kind、basis。選填 contexts 限制適用條件，省略表示全部。相同條件、起點和事件最多一條。normal、reject、failure、recovery 分別代表一般、明確拒絕、失效與復原。拒絕也要明訂結果。可用 impact 記錄可能影響 |
| exclude | 明列本輪不選的 id、from、event、basis 及選填 contexts。不得與轉移或其他排除重疊 |
| 轉移的 checks | 各訊號有 source、已確認的 value，可選 by_ms 與 independent_of 來源清單。省略 value 保留未知。state 自動取 state_source 和 to。失效要有 fault 來源確認觸發，模型漏寫會列規格缺口 |
| failure 的 restore | via 是指定的 recovery 轉移 ID，within 是失效後容許的步數，含該復原步，不含失效步。可成對指定 by_ms 和 clock，後者必須是 measure 來源。沒有規格時請勿猜秒數。缺 restore 或步數內無路徑都會列缺口 |
| original、proposed | 每案有唯一 id、context、setup 初態觀測計畫、非空 steps。每步有 event 和 checks。每個檢查明列 source、value，時窗另需 at_ms、uncertainty_ms。漏寫 setup 或 checks 算缺口。禁止用自填的覆蓋宣告取代步驟 |
| 復原步的 recovery_time | 指定 clock、at_ms、uncertainty_ms，從同案最近一次相符的失效事件起算，直到可確認復原。與步內訊號自各自事件起算的時間分開。前一案或其他失效的時間不可沿用 |

## 計算與判讀

分別在每個固定條件下從初態廣度優先搜尋。不可達狀態及其轉移另外列出，保留審查提醒。可達狀態遇到未定義亦未排除的事件，列 NO_RULE。若案例真的選到未定或排除的事件，從該步停止推導，後續保留為 UNRESOLVED，避免把不存在的轉移當成正確拒絕。補規格後再重新分析。

| 指標 | 每個條件下的分母 | 選到與完整的區別 |
|---|---|---|
| 狀態 | 含初態的所有可達狀態 | 選到初態或到達該狀態，完整需從初態逐步確認 |
| 單步轉移 | 從可達狀態出發的所有明訂轉移，包含拒絕 | 案例可沿模型走到該步，完整需前序和本步都核對 |
| 連續轉移 | 每條長度 2 到指定上限的可行有序轉移序列，含循環、重試與自轉移 | 必須在同一案、同一條件連續發生，完整需包含前置及中間步驟的檢查 |
| 失效觸發 | 每條可達 failure | 完整需要實際觸發條件的觀測設計，不能單靠事件名稱 |
| 失效後復原 | 每條可達 failure，含缺判準或無路徑者 | 指定步數內在同案接上 via 才算選到。完整另需全程檢查及規定的復原計時。新失效或其他復原會中斷舊追蹤 |
| 觀測點 | 每條可達轉移的 state 和各宣告訊號 | 有列該訊號算選到。完整需前序可信、該訊號的值與型別、來源、獨立性及時窗均符合。其他訊號的缺口仍影響整步 |

分子各為至少選到一次、至少完整核對一次的不重複目標數。多案不能拼接，多次出現不會加重權重，所有命中保留起訖步號。初態是第 0 步。前一步核對不足時後續只保留計畫路徑，逐案可分辨本步自身的缺漏。任一次復原未完、被中斷或計時有問題都保留待查，即使另一次完整。若規格允許多個失效重疊，需要另建組合狀態並人工解讀，現版不會同時追蹤多個復原目標。

- 時間使用非負整數毫秒。令計畫時間為 t，誤差上限為 u，只有整個 [t−u, t+u] 落在 [0, by_ms] 內才符合。下限已超出期限為 LATE，跨界為 UNCERTAIN_TIME，缺值為 NO_TIMING，時鐘不符為 WRONG_CLOCK。沒有規格時不設定預設有效期限。復原計時只影響復原及逐案評估，不抹掉已檢查的單步。
- independent_of 由規格明列。與指定來源同 group 時列 SHARED_SOURCE。另比較同條件、同來源、同訊號及相同回覆值是否指向多個終態，提示不能只看回覆。兩者都依賴已審閱的來源聲明，工具無法證明真實量測獨立性。
- JSON 為 sequence-result-v1。model、source 保存模型以及模型和兩組案例的正規化 JSON SHA-256。groups 各列有參考路徑 path、原案與提案的 hit、complete、refs 和 input_change、check_change。LOST、GAINED、OPEN、RETAINED 表示流失、新增、兩者皆缺、保留。定位碼僅適用本次模型順序與深度。cases 逐案列初態、步驟與每次復原，totals 為統計，spec_gaps、excluded、aliases 保留規格缺口、排除依據及相同回覆提示。
- 零分母百分比為 null，顯示 UNKNOWN。提案沒有可達轉移為 NO_SCOPE，有未完整目標、待查案例或規格缺口為 REVIEW，否則為 COVERED。只剩相同回覆提示不改變結論。結束碼 0 代表 COVERED 或對照檢查成功，3 代表 REVIEW 或 NO_SCOPE，2 代表資料、參數、輸出或規模錯誤。
- 每項清單最多 64 個條件、狀態或事件。條件 × 狀態 × 事件最多 4,096 格，深度 2–4，復原步數 1–32，全部目標上限 20,000。每組最多 5,000 案、10,000 步、50,000 個步內訊號，每案最多 256 步。超限拒絕分析，不默默截斷。模型外因素、併發交錯、未列的失效或更長路徑仍需另外探索。

報告包含原始案例，對外分享前請去識別化。詳見[驗證紀錄](../../validation/2026-12-14-phase5b-2/README.md)。
