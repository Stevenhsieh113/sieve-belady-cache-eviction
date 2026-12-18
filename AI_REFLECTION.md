# AI 使用反思（AI Usage Reflection）

本文件說明在本微型論文（HW3: *How Close Is SIEVE to Clairvoyance?*）的研究、程式實作、數據檢核與論文撰寫過程中，人類作者與 AI 助手如何分工、AI 在哪些環節顯著加速流程，以及 AI 在哪些地方表現不足並需仰賴人類判斷與工程護欄把關。

---

## 一、人類主導品味與選題決策（Vision ≫ Ideas > Execution）

在研究初期，AI 快速提出了數個看似「馬上能跑完」的候選題目，但經過我本人檢視後主動淘汰了兩輪不合適的方向：
1. **淘汰「自造雲端日誌做規則分類評測」**：最初 AI 建議延續 HW2 的無伺服器日誌解析器，自造一份帶標籤的日誌集來跟關鍵字搜尋比較。但我判斷若資料集與標籤都是照同一套規則產生，高準確率只是「循環論證（tautology）」，不具備真實研究價值。
2. **淘汰「`32×32` 低解析度 CIFAKE 影像二分類」**：第二輪嘗試下載公開的 CIFAKE（基於 CIFAR-10 的 `32×32` 小圖）後，我實際打開預覽圖檢視，認為 `32×32` 像素過度模糊、偏向機器學習初學者的入門玩具資料集，難以支撐有深度的技術論證。
3. **最終拍板真實生產系統追蹤紀錄（Twitter Production Cache Traces）**：最終選擇 Twitter 公開於 USENIX OSDI 2020 的真實記憶體快取請求紀錄（4 個叢集共 400 萬筆請求），重評估 USENIX NSDI 2024 的 **SIEVE** 淘汰演算法相對於 **LRU / CLOCK / LFU** 與離線理論下限 **Belady's MIN** 的表現，並進一步延伸測試原論文主實驗未涵蓋的「可變位元組容量（Byte-capacity）」限制。這證明了 AI 雖然能大量產出點子，但「什麼問題值得做、資料集夠不夠格」仍必須由人類把關。

---

## 二、AI 具體幫上忙與加速研究的環節

1. **公開資料集探勘與無縫重現管線建置**：
   - AI 協助快速核對 `twitter/cache-trace` 官方倉庫推薦用於淘汰演算法評估的叢集清單（`cluster017`、`cluster024`、`cluster045`、`cluster052`），並將下載網址鎖定在固定 GitHub commit SHA（`24347f63`）搭配 SHA-256 校驗碼，讓陌生人不需申請任何雲端帳號即可一鍵重現。
2. **高效能模擬器骨架與雙模式實作（Model + Harness 分離）**：
   - 400 萬筆請求乘上 5 種容量、2 種計量模式與 6 種演算法共需執行 2.4 億次快取操作。AI 協助將字串 Key 映射為連續整數 ID（`0..U-1`），並以預先配置的陣列實作雙向鏈結串列（Intrusive Array Doubly-Linked List），在純 Python 環境下不依賴外部黑盒 C++ 執行檔，約 5 分鐘內即確定性地跑完全部 240 組模擬。
3. **圖表排版與單欄 arXiv LaTeX 格式化**：
   - AI 協助將 `results/metrics.json` 的數據轉換為向量圖（`.pdf`）與 LaTeX `booktabs` 表格，省去大量手工對齊表格與調整 Matplotlib 座標軸的時間。

---

## 三、AI 表現不足之處與我們建立的防雷機制

在協作過程中，我們具體觀察到三處「不能直接相信 AI 生成結果」的弱點，並以工程手段修正：

1. **原始資料異常容易被預設假設忽略（`value_size = 0` 與 `delete` 紀錄）**：
   - 若直接叫 AI 寫一個讀取 CSV 第 3、4 欄相加當作物件大小的模擬器，程式不會報錯，但結果會失真。經腳本與人工實際檢查原始 CSV 前幾十行後，我們發現 `cluster045` 有高達 **56.46%** 的 `get` 請求記錄 `value_size = 0`（因為生產環境 Twemcache 在未命中當下不知道 Value 長度，直到後續 `add` 才寫入真實長度）。此外，`cluster052` 含有 8,338 筆 `delete` 操作（其中 8,026 個 Key 只出現在 `delete` 列）。
   - **對策**：在 `src/cache_sim.py` 明確實作兩階段正值大小回填（Backfill），並以單元測試 `test_csv_loader_backfills_zero_val_size_and_skips_delete` 鎖住行為。
2. **論文表格欄位與腳本統計口徑的細微落差（由自製 Agent Skill 實際抓出）**：
   - 在撰寫 `paper/main.tex` 的 Table 1 時，內文採用了排除純 `delete` 後的活躍唯一鍵數（`247,307`），但原始摘要欄位記的是含 `delete` 的總鍵數（`255,333`）；此外初版 LaTeX 內文不小心混入了兩處 Markdown 反引號（`` `(cluster, capacity)` ``）。
   - **對策**：我們建立的加分項 Agent Skill（`.cursor/skills/audit-thesis-artifacts/`）在執行自動化稽核時立刻攔截到這個口徑差異與語法瑕疵，促使我們在論文中明確交代「原始 255,333 個鍵扣除 8,026 個純刪除鍵後為 247,307 個活躍鍵」，並確保 Table 2 共 **72 個數值儲存格**與 `results/metrics.json` 達到小數點後四位 100% 吻合。
3. **避免 AI「報喜不報憂」平滑掉邊界反例**：
   - AI 在撰寫摘要與結論時，常傾向使用過度正面的語氣概括主方法優勢。然而檢視 `results/metrics.json` 時，我們發現在位元組容量模式下，`cluster052` 在最小容量（1%，約 575 KB）時 **SIEVE 的未命中率其實微幅高於 LRU（`0.5209` vs `0.5192` OMR；`0.4732` vs `0.4623` BMR）**。
   - **對策**：我們不僅透過語氣檢查器禁止 `dramatically`、`significantly` 等誇飾副詞，更主動在論文摘要、實驗與結論中完整呈現這個 1% 容量的反例，並從原始 Key 命名空間（`54-byte` 小計數器與 `2 KB` 大物件混雜，導致不看大小的 SIEVE 留住一個大物件就擠出三十幾個小物件）給出具體機制解釋。

---

## 四、總結：可驗證性與學術所有權（Ownership）

透過在每一次模擬強制執行 `assert belady_misses <= online_misses`（Belady 最佳性定理不變量）、撰寫 `pytest` 邊界測試，以及建立 `audit-thesis-artifacts` 自動稽核技能，本研究將 AI 的角色嚴格限制在「加速實作與排版的小腦（Harness Builder）」，而問題定義、原始資料異常判讀、反例保留與最終學術論點皆由作者本人掌控並可逐一辯護。
