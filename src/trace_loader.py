"""Twitter Production Cache Trace Loader & Raw Anomaly Inspector.

Downloads commit-pinned CSV traces from `twitter/cache-trace` (OSDI '20, CC-BY 4.0)
into `HW3/data/twitter_traces/` and computes exact workload & anomaly statistics.
"""

from __future__ import annotations

import csv
import hashlib
import json
import urllib.request
from pathlib import Path
from typing import Any

PINNED_COMMIT = "24347f630eca15f157a5f0e5925170c7a58815a6"
BASE_URL = f"https://raw.githubusercontent.com/twitter/cache-trace/{PINNED_COMMIT}/samples/2020Mar"
DEFAULT_TRACE_DIR = Path(__file__).resolve().parent.parent / "data" / "twitter_traces"

READ_OPS = frozenset({"get", "gets"})
WRITE_OPS = frozenset({"set", "add", "replace", "cas", "append", "prepend", "incr", "decr"})
DELETE_OPS = frozenset({"delete"})


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_traces_downloaded(
    clusters: list[str],
    trace_dir: Path = DEFAULT_TRACE_DIR,
) -> dict[str, Path]:
    """Download commit-pinned Twitter CSV traces if missing and record SHA-256 manifest."""
    trace_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    manifest: dict[str, Any] = {
        "source_repo": "https://github.com/twitter/cache-trace",
        "pinned_commit": PINNED_COMMIT,
        "license": "CC-BY-4.0",
        "files": {},
    }

    for cluster in clusters:
        out_path = trace_dir / f"{cluster}.csv"
        url = f"{BASE_URL}/{cluster}"
        if not out_path.is_file() or out_path.stat().st_size == 0:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as resp, out_path.open("wb") as out:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)

        size_bytes = out_path.stat().st_size
        assert size_bytes > 1_000_000, f"Downloaded trace {out_path} unexpectedly small: {size_bytes}"
        paths[cluster] = out_path
        manifest["files"][f"{cluster}.csv"] = {
            "url": url,
            "size_bytes": size_bytes,
            "size_mb": round(size_bytes / (1024 * 1024), 2),
            "sha256": sha256_file(out_path),
        }

    manifest_path = trace_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return paths


def inspect_trace_summary(csv_path: Path) -> dict[str, Any]:
    """Scan a raw Twitter CSV trace and preserve anomalies (e.g., val_size==0 on misses)."""
    total_rows = 0
    malformed_rows = 0
    op_counts: dict[str, int] = {}
    key_freq: dict[str, int] = {}
    key_max_size: dict[str, int] = {}
    zero_val_reads = 0
    non_monotonic_ts = 0
    prev_ts: int | None = None
    first_ts: int | None = None
    last_ts: int | None = None

    with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if len(row) < 7:
                malformed_rows += 1
                continue
            try:
                ts = int(row[0])
                key = row[1]
                k_size = int(row[2])
                v_size = int(row[3])
                op = row[5].strip().lower()
            except ValueError:
                malformed_rows += 1
                continue

            total_rows += 1
            if first_ts is None:
                first_ts = ts
            if prev_ts is not None and ts < prev_ts:
                non_monotonic_ts += 1
            prev_ts = ts
            last_ts = ts

            op_counts[op] = op_counts.get(op, 0) + 1
            if op in READ_OPS and v_size == 0:
                zero_val_reads += 1

            key_freq[key] = key_freq.get(key, 0) + 1
            obj_bytes = max(1, k_size + max(0, v_size))
            if obj_bytes > key_max_size.get(key, 0):
                key_max_size[key] = obj_bytes

    unique_keys = len(key_freq)
    one_hit_keys = sum(1 for c in key_freq.values() if c == 1)
    footprint_bytes = sum(key_max_size.values())
    read_total = sum(op_counts.get(op, 0) for op in READ_OPS)

    return {
        "cluster": csv_path.stem,
        "total_requests": total_rows,
        "malformed_rows": malformed_rows,
        "unique_keys": unique_keys,
        "one_hit_wonder_ratio": round(one_hit_keys / unique_keys, 4) if unique_keys else 0.0,
        "footprint_mb": round(footprint_bytes / (1024 * 1024), 2),
        "time_span_sec": (last_ts - first_ts) if (first_ts is not None and last_ts is not None) else 0,
        "non_monotonic_timestamps": non_monotonic_ts,
        "zero_val_size_read_ratio": round(zero_val_reads / read_total, 4) if read_total else 0.0,
        "op_counts": op_counts,
    }
