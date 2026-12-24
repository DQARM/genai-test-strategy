# 測試策略維護路線圖

**自 2026-12-24 起暫停新功能開發。** 目前優先讓測試人員從一段需求走到可操作、可判定的案例。暫停期間繼續修正錯誤、維護舊專案相容性、執行回歸驗證與精簡文件。現有功能和歷史資料都保留。

## 本輪與後續

| 工作 | 範圍 | 驗收方式 |
|---|---|---|
| Phase 0　暫停擴充 | 將未啟動的新功能移至下方暫停清單，保留原有驗收重點。 | 清楚區分現有能力與暫停項目，不預排開發日期或版本號。 |
| Phase 1　縮短使用入口 | [首頁](README.md)示範一筆案例，[使用手冊](MANUAL.md)說明日常設計，[進階操作](ADVANCED.md)集中保存、審查、執行與維護。 | 從口頭需求即可開始。舊章節連結、手冊版本診斷和進階操作仍可用。 |
| Phase 2　精簡對話、輸出與交接 | 縮短訪談與策略摘要，有需要才展開分析或建立審查包。 | 一次一題、收到第五答才統整。可直接先產出，完整盤點、版本追溯與正式審查仍可用。 |
| Phase 3　[比較首筆可用案例](validation/2026-12-24-slimdown-phase3/README.md) | 同一份合成設備規格，兩種情境各做三組配對。 | 兩版都需一輪或兩輪。精簡版閱讀量中位數分別減少 36.5% 與 19.4%，五種指定錯誤均保留檢查。閱讀時間為估算。 |

這四階段不更動專案工具、資料格式、驗收依據或正式基線要求。新功能仍暫停。

**後續決定**　保留目前的精簡流程。若要驗證實際節省時間，需由 QA 實際計時，並查證面板短暫顯示錯誤狀態的判定方式。研究工具尚未拆分。

**何時恢復開發**　提出真實專案的漏測或重複工作，說明現有方法的限制與預期效益，再由專案負責人明確決定。完成文件精簡不會自動恢復開發。

## 暫停清單

| 暫停的新工作 | 恢復評估時要核對的事項 |
|---|---|
| Agent 行為驗證 | 由經授權的合成任務驗證工具呼叫、參數與順序、確認點、恢復及副作用，對照可追蹤的執行紀錄 |
| AI 評測穩定性 | 既有同模型雙輪結果之外，隔離比較模型、版本、設定、提示及獨立評分者，交代不可比較的條件 |
| k6 效能測試 | 對照工作負載、閾值、丟棄迭代及負載來源限制，與需求、驗收條件及證據連結 |
| 設備時序與量測 | 記錄起訖點、時鐘基準、同步與誤差，在容差附近保留無法判定的結論 |
| 實際專案整合 | 將人工審查通過的設計帶回可追溯的修訂流程，保留原始基線與既有專案相容性 |

既有的效能選案、設備時序分析及專案保存仍可使用。以現行工具試用一份規格也不需要新增整合功能。

## 既有研究與驗證

| 階段 | 主題 | 驗證紀錄 |
|---|---|---|
| 第五階段 A | [風險感知的案例改善](evals/improvement/risk.md) | [1.34.0 驗證](validation/2026-12-14-phase5a/README.md)。能查出必要條件流失，分開顯示最低案數、時間及無解。保留首次分數 |
| 第五階段 B-1 | [邊界、組合、斷言與覆蓋矩陣](evals/discovery/README.md) | [1.35.0 驗證](validation/2026-12-14-phase5b-1/README.md)。由 QA 的獨立模型展開可能情境，找出輸入與斷言各自缺口 |
| 第五階段 B-2 | [狀態轉移、失效與可觀測性](evals/discovery/sequence.md) | [1.36.0 驗證](validation/2026-12-14-phase5b-2/README.md)。依條件追蹤連續步驟，核對失效、復原與量測計畫，分開呈現待確認假說 |
| 第五階段 B-3 | [AI 風險探索能力校準](evals/discovery/calibration.md) | [1.37.0 驗證](validation/2026-12-14-phase5b-3/README.md)。同預算核對新增檢出、流失、誤報與事前信心，分開揭露複核和自動重播結果 |

## 已合併的工作

- [#7](https://github.com/DQARM/genai-test-strategy/pull/7) 修正 11 項檢查缺口，[#8](https://github.com/DQARM/genai-test-strategy/pull/8) 建立跨平台 CI、版本診斷與瀏覽器測試。
- [#9](https://github.com/DQARM/genai-test-strategy/pull/9) 放行準備度、[#10](https://github.com/DQARM/genai-test-strategy/pull/10) 同源分析、[#11](https://github.com/DQARM/genai-test-strategy/pull/11) 審查能力校準。
- [#12](https://github.com/DQARM/genai-test-strategy/pull/12) 突變測試、[#13](https://github.com/DQARM/genai-test-strategy/pull/13) 案例集最佳化、[#14](https://github.com/DQARM/genai-test-strategy/pull/14) AI 改寫比較。
- [#15](https://github.com/DQARM/genai-test-strategy/pull/15) 風險感知的測試案例改善與最低預算。
- [#16](https://github.com/DQARM/genai-test-strategy/pull/16) 邊界、組合與斷言矩陣，[#17](https://github.com/DQARM/genai-test-strategy/pull/17) 狀態轉移、失效與可觀測性。
- [#18](https://github.com/DQARM/genai-test-strategy/pull/18) AI 風險探索能力校準。

完整版本紀錄見[版本沿革](CHANGELOG.md)。
