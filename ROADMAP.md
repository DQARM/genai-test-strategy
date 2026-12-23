# 測試策略維護路線圖

2026-12-14 更新。依此次優先順序，接續風險感知的案例改善，已完成條件組合、狀態轉移與復原路徑的設計分析，並以未曝光的合成變體評測 AI 探索能力。原規劃的 Agent 行為、AI 評測穩定性、k6 與設備時序仍列為待辦。版本沿革以 [CHANGELOG](CHANGELOG.md) 為準，未排定的版本不預先占號。

## 本輪與後續

| 順序 | 主題 | 狀態與驗收重點 |
|---|---|---|
| 第五階段 A | [風險感知的案例改善](evals/improvement/risk.md) | [1.34.0 驗證](validation/2026-12-14-phase5a/README.md)。能查出必要條件流失，分開顯示最低案數、時間及無解。保留首次分數 |
| 第五階段 B-1 | [邊界、組合、斷言與覆蓋矩陣](evals/discovery/README.md) | [1.35.0 驗證](validation/2026-12-14-phase5b-1/README.md)。由 QA 的獨立模型展開可能情境，找出輸入與斷言各自缺口 |
| 第五階段 B-2 | [狀態轉移、失效與可觀測性](evals/discovery/sequence.md) | [1.36.0 驗證](validation/2026-12-14-phase5b-2/README.md)。依條件追蹤連續步驟，核對失效、復原與量測計畫，分開呈現待確認假說 |
| 第五階段 B-3 | [AI 風險探索能力校準](evals/discovery/calibration.md) | [1.37.0 驗證](validation/2026-12-14-phase5b-3/README.md)。同預算核對新增檢出、流失、誤報與事前信心，分開揭露複核和自動重播結果 |
| 待辦 | Agent 行為驗證 | 由經授權的合成任務驗證工具呼叫、參數與順序、確認點、恢復及副作用，對照可追蹤的執行紀錄 |
| 待辦 | AI 評測穩定性 | 既有同模型雙輪結果之外，隔離比較模型、版本、設定、提示及獨立評分者，交代不可比較的條件 |
| 待辦 | k6 效能測試 | 對照工作負載、閾值、丟棄迭代及負載來源限制，與需求、驗收條件及證據連結 |
| 待辦 | 設備時序與量測 | 記錄起訖點、時鐘基準、同步與誤差，在容差附近保留無法判定的結論 |
| 待辦 | 實際專案整合 | 將人工審查通過的設計帶回可追溯的修訂流程，保留原始基線與既有專案相容性 |

## 已合併的工作

- [#7](https://github.com/DQARM/genai-test-strategy/pull/7) 修正 11 項檢查缺口，[#8](https://github.com/DQARM/genai-test-strategy/pull/8) 建立跨平台 CI、版本診斷與瀏覽器測試。
- [#9](https://github.com/DQARM/genai-test-strategy/pull/9) 放行準備度、[#10](https://github.com/DQARM/genai-test-strategy/pull/10) 同源分析、[#11](https://github.com/DQARM/genai-test-strategy/pull/11) 審查能力校準。
- [#12](https://github.com/DQARM/genai-test-strategy/pull/12) 突變測試、[#13](https://github.com/DQARM/genai-test-strategy/pull/13) 案例集最佳化、[#14](https://github.com/DQARM/genai-test-strategy/pull/14) AI 改寫比較。
- [#15](https://github.com/DQARM/genai-test-strategy/pull/15) 風險感知的測試案例改善與最低預算。
- [#16](https://github.com/DQARM/genai-test-strategy/pull/16) 邊界、組合與斷言矩陣，[#17](https://github.com/DQARM/genai-test-strategy/pull/17) 狀態轉移、失效與可觀測性。
