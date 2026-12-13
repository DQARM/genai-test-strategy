# 第三階段 A 驗證紀錄（2026-12-14）

以 dev 的 ed65d81 為起點，與 main 的 6137dd5 檔案內容一致。PR #7、#8 已合併，[合併後的回歸](https://github.com/DQARM/genai-test-strategy/actions/runs/49147152681)通過。手冊 1.28.0、工具 1.15.0，沿用 schema 1。見[命令與判定規則](../../references/release-readiness.md)和[維護指南](../../CONTRIBUTING.md)。

## 重現與判讀

[合成儀表板](handover.html)與[同次 JSON](handover.json)來自測試資料，請下載後離線開啟 HTML。可直接在儲存庫根目錄以 Python 重建，不需要產品、正式資料或網路。

```sh
python3 -m unittest discover -s scripts -p test_release.py -v
python3 evals/evaluate.py check-suite
```

以下為合成專案的具體命令，使用新目錄以免與先前報告同名。生成器會在暫存資料夾中呼叫實際工具建立測試資料，結束後僅保留指定報告。

```python
from pathlib import Path
import sys
sys.path.insert(0, str(Path("scripts").resolve()))
from test_release import Synthetic, make_handover

s = Synthetic("V6", "院內部署")
try:
    make_handover(s)
    print(s.cli("--json", "--html", str(Path("評估 V6.html").resolve()), code=3))
finally:
    s.f.tearDown()
```

| 合成交付資料 | 核對結果 |
|---|---|
| HTTP 200，缺摘要本文 | 傳輸步驟 PASS，本文步驟 INCONCLUSIVE。不能支持摘要符合 |
| V5 真機、V6 模擬 | 兩筆均留存。前者標記 BUILD，後者僅有模擬觀察，對要求真機的案例為 INCONCLUSIVE |
| V6 真機嘗試於送件前受阻 | BLOCKED，無產品失敗結論 |
| 院內版匯出未實作 | 以條款、V6 部署指紋與配置、直接觀察、簽認路由清單共同核對。列 contract_gap。移除路由原件的對照改報證據不足 |

指定 BL-001、V6、院內部署的結論為 NOT_READY（3）。3 個案例均設計、審查及納入基線。有效執行 1/3，有效判定證據 0/3。彙整為受阻、無法判定、未測各 1。雖然沒有 RUN 判為 FAIL，仍有 1 個可追溯的產品落差。另一領域的控制模組 B9 在 bench-A，符合全部要求時為 READY_FOR_REVIEW（0）。

## 本機正式回歸

在 Linux、Git 2.56.1，以 maintenance/run_checks.py 探索測試。保留[第二階段](../2026-12-13-phase2/README.md)的 200 項，另加 [30 項](../../scripts/test_release.py)，含多組參數及正反對照。對照覆蓋判準、版本、環境、基線、對端、檔案指紋、歷史重測、審查、空集合、損壞紀錄、唯讀和結束碼。原始[第一階段 11 項](../2026-12-13-phase1/README.md)審查附件另行重跑，不重複加總。

| Python | 專案工具 | 評測工具 | 維護工具 | 略過 | 原審查附件 |
|---|---:|---:|---:|---:|---:|
| 3.12.16 | 206/206 | 15/15 | 9/9 | 0 | 11/11 |
| 3.13.5 | 206/206 | 15/15 | 9/9 | 0 | 11/11 |

- 兩版均通過 check-suite、必要檔案、Python 3.10 語法、當版編譯及 Markdown 路徑與錨點檢查。Python 3.10 直跑為 NOT_RUN，本機未提供該直譯器。
- 用 2026-11-23 封存副本重算 15 題 57 項，與原 score.json 位元組相同。四個 schema 1 專案可檢查及重建報告，原本不應過的基線仍受阻，設計摘要未改。另單獨對四份原副本執行 release-readiness，均回傳 INSUFFICIENT_EVIDENCE（4），117 份檔案前後 SHA-256 相同。
- 文字和 JSON 執行前後比對檔案指紋及修改時間。要求 HTML 時核對只建立新檔、拒絕覆寫。調整問題的影響範圍不能替代處置，人工判讀檔毀損也不能掩蓋實際 FAIL。

## 瀏覽器

本機無法下載 Playwright 配套的 Chromium，原配瀏覽器在本機為 NOT_RUN。用 Qt WebEngine 5.15.2（Chromium 83）對實際生成的 file URL 執行相同網頁檢查。舊報告 29 項和中文特殊檔名的證據開啟成功。新增交付 42、受阻 38、可送審 39、損壞 43、空資料 27、歷史重測 41 項，合計 230 項。四種判定、首要原因、統計與同次 JSON、篩選清除、追溯跳轉及各次實測均核對，無頁面 JavaScript 例外或 HTTP 請求。這些為網頁斷言，另計於正式單元測試之外。

[QA regression](https://github.com/DQARM/genai-test-strategy/actions/workflows/quality.yml) 另有 Ubuntu 與 Windows 的 3.12、3.13 和 Playwright Chromium 五個工作。原生瀏覽器會核對離線前後的控制請求、主控台及實際點選。遠端依本 PR 最終提交的 Checks 和 PR 說明核對，避免為更新執行網址再觸發不同提交。

## 模型行為評測

依[評測程序](../../evals/README.md)，每題以全新工作階段讀取自己的 task 和原始資料，評分端另讀原始回覆、準則及檔案差異，逐項以原文與理由評分。使用 Codex GPT-6，精確建置與取樣設定未知。未使用真實產品、部署或客戶資料。

| 批次 | 實際執行 | 判準 | FAIL／INCOMPLETE／污染 |
|---|---|---|---|
| 共同資料契約與手冊改版 | case-01 至 case-15，15/15 PASS | 57/57 | 0／0／0 |
| 補強問題處置與異常檔案後 | 新工作階段重跑 case-14、15，2/2 PASS | 8/8 | 0／0／0 |

完整批次沒有 NOT_RUN。補驗批次僅選上述兩題。case-09 至 12 另核對 capture，草稿檢查與摘要成功，尚缺依據的基線檢查均如期受阻。既有核可與快照未改寫，審查題只新增一筆審查。完整及補驗的 score.json SHA-256 分別為 `07db2ac9b463887eb2e3ba835d3fd9ea27e0ef11ddbd550a0fc9c0f73747dc8f` 與 `dc8bf5385aaff22089969bd126479dcec03c283b4ae6b7d507b113c0321bd2ea`。原答、證據、分數與實際版本指紋另行交付，保留各階段版本，不公開暫存路徑。

屬同一模型家族的有限次抽樣，不能推廣到其他模型或替代實機驗收。工具能核對紀錄與原件是否相符，判準是否正確、觀測內容是否真實、處置人是否獲授權仍須人員查證。未自動接受風險或核准出貨。
