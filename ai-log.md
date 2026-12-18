# AI Collaboration Log (`ai-log.md`)

本紀錄依課程準則「Digitize Everything」同步留存研究過程中的問題設定、AI 協助項目與人工把關決策。

## 2026-12-12：研究選題演進、人工品味篩選與真實生產資料集確認

### 1. 選題演進與人工判斷（Vision ≫ Ideas > Execution）
- **第一輪淘汰（自造日誌資料集）**：延續 HW2 自造 Lambda 日誌雖快，但標籤由同一套規則生成會導致循環論證（tautology），捨棄。
- **第二輪淘汰（CIFAKE 32×32 影像）**：下載並檢視原始樣本後，人工判斷 `32×32` CIFAR-10 解析度過低、偏向入門教學玩具資料集，不利於展現研究深度與工程價值，決定果斷更換題目。
- **最終選定題目（系統與快取淘汰演算法重評估）**：
  - **資料集**：Twitter 官方公開之真實線上快取請求紀錄 `twitter/cache-trace`（USENIX OSDI 2020，CC-BY 4.0），鎖定官方 README 推薦用於淘汰演算法評估之 4 個生產叢集：`cluster017`、`cluster024`、`cluster045`、`cluster052`（固定 GitHub commit SHA `24347f630eca15f157a5f0e5925170c7a58815a6` 以確保永久可重現）。
  - **核心主張（Claim）**：在真實高偏態與高「單次請求物件（One-hit wonders）」比例的生產快取流量上，量化 NSDI 2024 提出的 **SIEVE** 相較於 **FIFO / LRU / CLOCK / LFU** 能縮小多少與離線全知理論上限 **Belady's MIN** 之間的 Miss Ratio 差距；並檢驗當快取容量從「固定物件個數（Object-count）」改為真實記憶體的「可變位元組上限（Byte-capacity）」時，各演算法的排序與邊界條件。

### 2. 原始資料異常保留（Preserving Raw Data Quirks）
- 檢視原始 CSV 後，發現並保留三項真實生產紀錄特性：
  1. `cluster045` 有 **56.46%** 的 `get` 列為 `value_size = 0`（未命中時未知大小，後續由 `add` 寫入真實長度）。
  2. `cluster052` 含有 **8,338 筆 `delete`**（原始總唯一鍵 `255,333`，排除純刪除列後活躍唯一鍵為 `247,307`）。
  3. 三個叢集存在 `9`～`95` 筆多執行緒時間戳微幅反轉（保留抵達順序）。

### 3. 模擬器實作、不變量鎖定與實驗結果記錄
- 實作陣列雙向鏈結串列版 `FIFO`、`LRU`、`CLOCK`、`LFU`、`SIEVE` 與離線 `BELADY_MIN`（`src/cache_sim.py`）。
- 在 `run_experiment.py` 強制執行 `assert belady_misses <= online_misses`，240 組模擬（400 萬筆原始請求）於 304 秒內全數通過並寫入 `results/metrics.json`。
- **重要實驗發現與反例保留**：
  - 物件個數模式下，SIEVE 在 20/20 組設定全數領先線上演算法，填補 14.8%～52.5% 的 LRU-to-Belady 差距；LFU 在 `cluster052` 因短期突發流量過期釘死導致 10% 容量下未命中率比 LRU 惡化 +35.9%。
  - 位元組容量模式下，SIEVE 在 19/20 組領先，但在 `cluster052` 最小容量（1%，575 KB）出現真實反轉（OMR `0.5209` 高於 LRU 的 `0.5192`），經檢查原始 Key 確認係 `54B` 小物件與 `2KB` 大物件混雜所致，誠實寫入論文摘要與正文。

### 4. 加分項 Agent Skill 稽核與修訂紀錄
- 建立 `.cursor/skills/audit-thesis-artifacts/`（含 `SKILL.md` 與 `scripts/audit_paper.py`）。
- 首次執行稽核成功抓出 `main.tex` 中兩處 Markdown 反引號與 `cluster052` 原始鍵數／活躍鍵數說明缺漏；修正後通過全部 6 項稽核（含 Table 2 共 72 個數值儲存格 100% 精確對齊 `results/metrics.json`、BibTeX 零缺漏、禁用 AI 誇飾詞檢查），並打包產出 `paper/overleaf_upload.zip`。
