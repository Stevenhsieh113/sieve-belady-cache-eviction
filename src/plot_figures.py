"""Generate publication-quality vector PDF and PNG figures from `results/metrics.json`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import numpy as np

STYLE = {
    "FIFO": {"color": "#7f7f7f", "marker": "s", "ls": "--", "label": "FIFO"},
    "LRU": {"color": "#1f77b4", "marker": "o", "ls": "-", "label": "LRU (Baseline)"},
    "CLOCK": {"color": "#ff7f0e", "marker": "^", "ls": "-.", "label": "CLOCK"},
    "LFU": {"color": "#9467bd", "marker": "D", "ls": ":", "label": "LFU"},
    "SIEVE": {"color": "#d62728", "marker": "*", "ls": "-", "label": "SIEVE (NSDI'24)"},
    "BELADY_MIN": {"color": "#2ca02c", "marker": "v", "ls": "-", "label": "Belady MIN (Offline)"},
}


def generate_all_figures(metrics_path: Path, out_dir: Path) -> list[Path]:
    """Render MRC and optimality-gap plots in both .pdf (for LaTeX) and .png (for preview)."""
    data: dict[str, Any] = json.loads(metrics_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
        "legend.fontsize": 8.5,
        "axes.grid": True,
        "grid.alpha": 0.3,
    })

    clusters: list[str] = data["config"]["clusters"]
    fractions: list[float] = data["config"]["working_set_cache_fractions"]
    x_pct = [f * 100.0 for f in fractions]
    algos: list[str] = data["config"]["algorithms"]
    saved: list[Path] = []

    # Figure 1: Object-Count Mode Miss Ratio Curves (2x2 grid across 4 clusters)
    fig1, axes1 = plt.subplots(2, 2, figsize=(10.2, 7.2), dpi=180)
    for idx, cluster in enumerate(clusters):
        ax = axes1[idx // 2, idx % 2]
        c_res = data["clusters"][cluster]["object_mode"]
        ohw = data["clusters"][cluster]["trace_stats"]["one_hit_wonder_ratio"] * 100.0
        for algo in algos:
            ys = [c_res[str(f)][algo]["object_miss_ratio"] for f in fractions]
            st = STYLE[algo]
            lw = 2.1 if algo in {"SIEVE", "LRU", "BELADY_MIN"} else 1.4
            ms = 7 if algo == "SIEVE" else 5
            ax.plot(x_pct, ys, color=st["color"], marker=st["marker"], linestyle=st["ls"],
                    linewidth=lw, markersize=ms, label=st["label"])
        ax.set_title(f"{cluster} (One-hit keys: {ohw:.1f}%)")
        ax.set_xlabel("Cache Capacity (% of Unique Objects)")
        ax.set_ylabel("Object Miss Ratio")
        ax.set_xticks(x_pct)
        if idx == 0:
            ax.legend(loc="upper right", frameon=True)

    fig1.suptitle("Object-Count Capacity: Miss Ratio Curves Across Twitter Production Clusters", fontsize=12, y=0.99)
    fig1.tight_layout()
    for ext in ["pdf", "png"]:
        p = out_dir / f"fig1_object_mrc.{ext}"
        fig1.savefig(p, bbox_inches="tight")
        saved.append(p)
    plt.close(fig1)

    # Figure 2: Byte-Capacity Mode Object & Byte Miss Ratio at 10% Working Set + MRC
    fig2, axes2 = plt.subplots(2, 2, figsize=(10.2, 7.2), dpi=180)
    for idx, cluster in enumerate(clusters):
        ax = axes2[idx // 2, idx % 2]
        c_res = data["clusters"][cluster]["byte_mode"]
        # Use the canonical byte footprint that the byte-capacity budget is computed from.
        fp_mib = data["clusters"][cluster]["trace_stats"]["canonical_footprint_mb"]
        for algo in algos:
            ys = [c_res[str(f)][algo]["byte_miss_ratio"] for f in fractions]
            st = STYLE[algo]
            lw = 2.1 if algo in {"SIEVE", "LRU", "BELADY_MIN"} else 1.4
            ms = 7 if algo == "SIEVE" else 5
            ax.plot(x_pct, ys, color=st["color"], marker=st["marker"], linestyle=st["ls"],
                    linewidth=lw, markersize=ms, label=st["label"])
        ax.set_title(f"{cluster} (Footprint: {fp_mib:.1f} MiB)")
        ax.set_xlabel("Cache Capacity (% of Footprint Bytes)")
        ax.set_ylabel("Byte Miss Ratio")
        ax.set_xticks(x_pct)
        if idx == 0:
            ax.legend(loc="upper right", frameon=True)

    fig2.suptitle("Variable Byte-Capacity Mode: Byte Miss Ratio Curves", fontsize=12, y=0.99)
    fig2.tight_layout()
    for ext in ["pdf", "png"]:
        p = out_dir / f"fig2_byte_mrc.{ext}"
        fig2.savefig(p, bbox_inches="tight")
        saved.append(p)
    plt.close(fig2)

    # Figure 3: Fraction of LRU-to-Belady Gap Closed at 10% Capacity (Object Mode vs Byte Mode)
    online_compare = ["FIFO", "CLOCK", "LFU", "SIEVE"]
    fig3, axes3 = plt.subplots(1, 2, figsize=(10.4, 4.2), dpi=180)
    x = np.arange(len(clusters))
    width = 0.19

    for panel_idx, (mode_key, metric_key, panel_title) in enumerate([
        ("object_mode", "object_miss_ratio", "(a) Object-Count Mode @ 10% Capacity (OMR)"),
        ("byte_mode", "object_miss_ratio", "(b) Byte-Capacity Mode @ 10% Capacity (OMR)"),
    ]):
        ax = axes3[panel_idx]
        for j, algo in enumerate(online_compare):
            rel_vs_lru = []
            for cluster in clusters:
                entry = data["clusters"][cluster][mode_key]["0.1"]
                mr_lru = entry["LRU"][metric_key]
                mr_algo = entry[algo][metric_key]
                # Miss ratio reduction (%) relative to LRU baseline: (mr_LRU - mr_algo) / mr_LRU * 100
                reduction_pct = ((mr_lru - mr_algo) / mr_lru) * 100.0 if mr_lru > 0 else 0.0
                rel_vs_lru.append(reduction_pct)
            st = STYLE[algo]
            ax.bar(x + (j - 1.5) * width, rel_vs_lru, width=width, color=st["color"], label=st["label"], alpha=0.88)

        # Also plot Belady's theoretical max reduction as black horizontal markers
        belady_red = []
        for cluster in clusters:
            entry = data["clusters"][cluster][mode_key]["0.1"]
            mr_lru = entry["LRU"][metric_key]
            mr_bel = entry["BELADY_MIN"][metric_key]
            belady_red.append(((mr_lru - mr_bel) / mr_lru) * 100.0 if mr_lru > 0 else 0.0)
        ax.scatter(x, belady_red, color="#2ca02c", marker="v", s=55, zorder=5, label="Belady MIN Ceiling")

        ax.axhline(0.0, color="black", linewidth=0.9)
        ax.set_xticks(x)
        ax.set_xticklabels(clusters)
        ax.set_ylabel("Miss Ratio Reduction vs. LRU (%)")
        ax.set_title(panel_title)
        if panel_idx == 0:
            ax.legend(loc="best", frameon=True)

    fig3.tight_layout()
    for ext in ["pdf", "png"]:
        p = out_dir / f"fig3_lru_gap_reduction.{ext}"
        fig3.savefig(p, bbox_inches="tight")
        saved.append(p)
    plt.close(fig3)

    return saved
