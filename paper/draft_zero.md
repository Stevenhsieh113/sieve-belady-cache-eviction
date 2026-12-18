# Draft Zero (`draft_zero.md`) — Pre-Experiment Logic & Hypotheses

*(依 HW3 Minimum Viable Paper 規範：在檢視實驗最終數據前，先鎖定研究邏輯與三句話核心論述，絕不事後竄改門檻以迎合預期。)*

## Introduction 核心三句話
1. **領域為何重要**：記憶體內鍵值快取（In-memory Key-Value Cache，如 Memcached、Twemcache、Pelikan）是現代網際網路服務降低後端資料庫負載與尾端延遲的第一道防線，而淘汰演算法直接決定有限 DRAM 下的未命中率（Miss Ratio）。
2. **目前缺什麼**：近期研究（Zhang et al., NSDI 2024）指出極簡的單佇列游標演算法 **SIEVE** 在固定物件個數（Object-count）假設下優於 **LRU** 與 **CLOCK**；然而在公開的生產環境原始追蹤紀錄中，(a) 各線上演算法究竟填補了多少距離離線理論下限 **Belady's MIN** 的最佳化空間，以及 (b) 當快取限制從「統一物件個數」改為真實可變大小的「位元組容量（Byte-capacity）」、且面對極端掃描比例（如高達 94.6% 單次請求物件）與未命中 `value_size = 0` 紀錄異常時，SIEVE 的優勢是否依然成立，仍需透明可重現的獨立重評估。
3. **我們做什麼**：我們在 Twitter 官方公開的 4 個百萬筆生產快取叢集（共 400 萬筆請求）上，從零實作經不變量測試驗證的雙模式模擬器，系統性量化 `FIFO`、`LRU`、`CLOCK`、`LFU` 與 `SIEVE` 相對於離線全知基準 `Belady's MIN` 在物件個數與位元組容量雙模式下的表現與邊界條件。
