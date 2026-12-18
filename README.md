# How Close Is SIEVE to Clairvoyance?
**Re-evaluating Lazy-Promotion Cache Eviction Under Object-Count and Variable Byte-Capacity Constraints**

This repository contains the complete experimental harness, deterministic trace loader, unit/invariant test suite, vector figure generator, LaTeX source (`paper/main.tex`), AI usage reflection (`AI_REFLECTION.md`), and a custom Agent Skill (`.cursor/skills/audit-thesis-artifacts/`) for **HW3: AI-Assisted Mini-Thesis**.

---

## 1. Research Problem & Core Claim

- **Claim**: On real skewed production key-value cache workloads (`twitter/cache-trace`), the single-queue lazy-promotion algorithm **SIEVE** (USENIX NSDI 2024) consistently narrows the object miss-ratio gap between **LRU** (Baseline) and the offline clairvoyant oracle **Belady's MIN** across working-set budgets from 1% to 20% under uniform object-count constraints while avoiding LFU's stale-frequency cache pollution. When cache capacity is constrained by **heterogeneous object byte sizes**, SIEVE attains the lowest object miss ratio in 19 of 20 `(cluster, capacity)` settings and the lowest byte miss ratio in 18 of 20, with documented small-budget reversals on multi-tenant traffic (`cluster052`) at 1% and 2% byte capacity.
- **Dataset**: Four open-source eviction-benchmark clusters from Twitter production Twemcache logs ([`twitter/cache-trace`](https://github.com/twitter/cache-trace), USENIX OSDI 2020, CC-BY 4.0), pinned to immutable commit `24347f630eca15f157a5f0e5925170c7a58815a6` (`cluster017`, `cluster024`, `cluster045`, `cluster052`; 1,000,000 raw requests per cluster = **4,000,000 logged requests**).
- **Baselines & Comparators**: Online `FIFO`, `LRU`, `CLOCK` (Second-Chance), `LFU`, and `SIEVE` evaluated against offline clairvoyant `BELADY_MIN`.
- **Random Seed**: Fixed globally at `seed = 42` in `configs/experiment_config.json` and `run_experiment.py` (all trace downloads, parsing, and eviction policies are 100% deterministic).

---

## 2. Repository Structure

```text
.
├── configs/
│   └── experiment_config.json          # Pinned commit SHA, clusters, capacities, seed=42
├── data/
│   └── twitter_traces/
│       ├── manifest.json               # Exact download URLs & SHA-256 digests
│       └── trace_summary.json          # Raw workload & anomaly statistics
├── src/
│   ├── trace_loader.py                 # Commit-pinned downloader & raw CSV inspector
│   ├── cache_sim.py                    # Array-backed FIFO, LRU, CLOCK, LFU, SIEVE, BELADY_MIN
│   └── plot_figures.py                 # Vector PDF & PNG figure renderer
├── tests/
│   ├── test_cache_sim.py               # Simulator invariants & Belady optimality tests
│   └── test_audit_skill.py             # Agent Skill verification tests
├── results/
│   └── metrics.json                    # Complete digitized outputs across 240 simulation runs
├── paper/
│   ├── main.tex                        # Single-column arXiv preprint LaTeX manuscript
│   ├── references.bib                  # Verified BibTeX bibliography
│   ├── draft_zero.md                   # Pre-experiment hypothesis & outline log
│   ├── figures/                        # Generated vector .pdf and preview .png plots
│   └── overleaf_upload.zip             # Ready-to-upload Overleaf bundle
├── .cursor/skills/
│   └── audit-thesis-artifacts/         # (+10% Bonus) Agent Skill for table/BibTeX/tone auditing
│       ├── SKILL.md
│       └── scripts/audit_paper.py
├── run_experiment.py                   # Single-command end-to-end reproduction script
├── AI_REFLECTION.md                    # Mandatory AI usage reflection
├── ai-log.md                           # Chronological AI collaboration & decision log
└── requirements.txt                    # Exact pinned Python package versions
```

---

## 3. Data Preprocessing & Raw Production Anomalies Preserved

Rather than smoothing away raw production logging quirks, `src/trace_loader.py` and `src/cache_sim.py` explicitly record and handle three real artifacts in `twitter/cache-trace`:
1. **Zero-byte read records (`value_size = 0`) on production misses**: In Twemcache, cache-miss `get` lines log `value_size = 0` before backend retrieval (`56.46%` of reads in `cluster045`, `2.42%` in `cluster052`). Our loader assigns each unique key the largest positive `key_size + value_size` observed for that key anywhere in the trace (its canonical byte size), and retains `max(1, key_size)` for keys that never appear with a positive value.
2. **Explicit `delete` invalidations**: `cluster052` logs `8,338` `delete` commands (`8,026` keys appear solely in `delete` rows). Following standard closed-system on-demand replay, `delete` rows are counted and excluded so all online policies and offline `BELADY_MIN` execute on the exact same `991,662`-request stream.
3. **Multi-worker timestamp jitter**: Slight timestamp inversions (`9` to `95` rows) from concurrent logging threads are documented in `trace_summary.json` while preserving arrival order.

---

## 4. One-Command Reproduction (For Graders & Strangers)

### Prerequisites
- Python **3.11+** (tested on Python 3.11.4, Windows / Linux / macOS; CPU-only, no GPU or cloud credentials required).

### Step-by-Step Setup & Execution

```bash
# 1. Create and activate virtual environment
python -m venv .venv
# On Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# On Linux / macOS:
# source .venv/bin/activate

# 2. Install pinned dependencies
python -m pip install -r requirements.txt

# 3. Run unit & mathematical invariant tests (< 1 second)
python -m pytest -v

# 4. Reproduce all trace downloads, 240 simulation runs, metrics.json, and figures (~5 minutes)
python run_experiment.py

# 5. Run the automated 6-point thesis & LaTeX table audit (+10% Bonus Agent Skill)
python .cursor/skills/audit-thesis-artifacts/scripts/audit_paper.py --pack-overleaf
```

*Note: On the first run, `python run_experiment.py` automatically downloads the four commit-pinned CSV traces (~165 MB total) from `https://raw.githubusercontent.com/twitter/cache-trace/24347f630eca15f157a5f0e5925170c7a58815a6/samples/2020Mar/` into `data/twitter_traces/` and verifies their sizes and SHA-256 digests.*

---

## 5. Compiling the Paper (`paper/main.tex` -> `main.pdf`)

- **Via Overleaf**: Upload `paper/overleaf_upload.zip` via **New Project → Upload Project** on Overleaf and click **Recompile** (`pdfLaTeX`).
- **Via Local TeX Live / MiKTeX**:
  ```bash
  cd paper
  pdflatex main.tex && bibtex main && pdflatex main.tex && pdflatex main.tex
  ```
