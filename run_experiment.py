"""One-command reproducible experiment runner for Twitter Cache Eviction Study.

Usage:
    python run_experiment.py
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Any

import numpy as np

from src.cache_sim import load_trace_stream, simulate
from src.plot_figures import generate_all_figures
from src.trace_loader import ensure_traces_downloaded, inspect_trace_summary

ROOT = Path(__file__).resolve().parent


def main() -> None:
    t0 = time.perf_counter()
    cfg_path = ROOT / "configs" / "experiment_config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    # Fix all random seeds explicitly per reproducibility protocol (even though replay is deterministic)
    seed = int(cfg["seed"])
    random.seed(seed)
    np.random.seed(seed)

    clusters: list[str] = cfg["clusters"]
    fractions: list[float] = cfg["working_set_cache_fractions"]
    algorithms: list[str] = cfg["algorithms"]

    print(f"[1/4] Ensuring Twitter production traces exist (seed={seed})...")
    trace_paths = ensure_traces_downloaded(clusters, ROOT / "data" / "twitter_traces")

    all_results: dict[str, Any] = {
        "config": cfg,
        "seed": seed,
        "clusters": {},
    }

    print("[2/4] Replaying traces across Object-Count and Byte-Capacity modes...")
    for cluster in clusters:
        c_start = time.perf_counter()
        csv_path = trace_paths[cluster]
        raw_summary = inspect_trace_summary(csv_path)
        stream = load_trace_stream(csv_path)

        cluster_out: dict[str, Any] = {
            "trace_stats": {
                **raw_summary,
                "active_requests_excl_delete": len(stream.obj_ids),
                "skipped_deletes": stream.skipped_deletes,
                "backfilled_zero_val_reads": stream.backfilled_zero_val_reads,
                "canonical_footprint_bytes": stream.footprint_bytes,
                "canonical_footprint_mb": round(stream.footprint_bytes / (1024 * 1024), 2),
            },
            "object_mode": {},
            "byte_mode": {},
        }

        for frac in fractions:
            frac_key = str(frac)
            obj_cap = max(1, int(round(stream.num_unique * frac)))
            byte_cap = max(1, int(round(stream.footprint_bytes * frac)))

            obj_res_map: dict[str, Any] = {}
            byte_res_map: dict[str, Any] = {}

            for algo in algorithms:
                r_obj = simulate(stream, algo, capacity=obj_cap, byte_mode=False)
                obj_res_map[algo] = {
                    "capacity_objects": obj_cap,
                    "object_misses": r_obj.object_misses,
                    "object_miss_ratio": round(r_obj.object_miss_ratio, 6),
                    "byte_miss_ratio": round(r_obj.byte_miss_ratio, 6),
                }

                r_byte = simulate(stream, algo, capacity=byte_cap, byte_mode=True)
                byte_res_map[algo] = {
                    "capacity_bytes": byte_cap,
                    "object_misses": r_byte.object_misses,
                    "object_miss_ratio": round(r_byte.object_miss_ratio, 6),
                    "byte_misses": r_byte.byte_misses,
                    "byte_miss_ratio": round(r_byte.byte_miss_ratio, 6),
                }

            # Enforce Belady's optimality invariant on every single real cluster & fraction in Object-Count Mode!
            belady_misses = obj_res_map["BELADY_MIN"]["object_misses"]
            for algo in algorithms:
                if algo != "BELADY_MIN":
                    assert belady_misses <= obj_res_map[algo]["object_misses"], (
                        f"Belady invariant violated on {cluster} frac={frac} vs {algo}!"
                    )

            cluster_out["object_mode"][frac_key] = obj_res_map
            cluster_out["byte_mode"][frac_key] = byte_res_map

        elapsed_c = time.perf_counter() - c_start
        print(
            f"  - {cluster}: {len(stream.obj_ids):,} reqs, {stream.num_unique:,} unique keys "
            f"completed in {elapsed_c:.1f}s"
        )
        all_results["clusters"][cluster] = cluster_out

    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = results_dir / "metrics.json"
    print(f"[3/4] Saving digitized results to {metrics_path}...")
    metrics_path.write_text(json.dumps(all_results, indent=2), encoding="utf-8")

    fig_dir = ROOT / "paper" / "figures"
    print(f"[4/4] Rendering vector PDF & PNG figures to {fig_dir}...")
    figs = generate_all_figures(metrics_path, fig_dir)
    total_sec = time.perf_counter() - t0
    print(f"Done in {total_sec:.1f}s! Generated {len(figs)} figure files.")


if __name__ == "__main__":
    main()
