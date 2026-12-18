"""Unit and property tests locking core invariants of the cache simulator."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from src.cache_sim import load_trace_stream, make_synthetic_stream, simulate


def test_hand_verified_lru_vs_belady_sequence() -> None:
    """Verify exact misses on A, B, C, B, A with capacity 2.

    - Sequence: [1, 2, 3, 2, 1], C=2
    - Requests 0,1 (1,2): both miss -> cache {1,2} (2 misses)
    - Request 2 (3): miss!
      - LRU evicts 1 (oldest); cache {2,3}. Next: 2 (hit), 1 (miss) -> total 4 misses.
      - BELADY_MIN sees next(1)=4, next(2)=3 -> evicts 1? Wait: next(1)=4 > next(2)=3,
        so Belady evicts 1 -> cache {2,3}, 2 (hit), 1 (miss) = 4 misses!
    - Now test [1, 2, 3, 1, 2] with C=2:
      - At req 2 (3): LRU evicts 1 -> {2,3}; then req 3 (1) misses & evicts 2 -> {3,1};
        then req 4 (2) misses! Total LRU misses = 5.
      - BELADY_MIN at req 2 (3): next(1)=3, next(2)=4 -> evicts 2! Cache {1,3};
        req 3 (1) HIT! req 4 (2) misses -> total BELADY_MIN misses = 4!
    """
    stream = make_synthetic_stream([1, 2, 3, 1, 2])
    lru = simulate(stream, "LRU", capacity=2, byte_mode=False)
    belady = simulate(stream, "BELADY_MIN", capacity=2, byte_mode=False)
    assert lru.object_misses == 5
    assert belady.object_misses == 4


def test_sieve_quick_demotion_vs_clock_and_lru() -> None:
    """Verify SIEVE's moving hand protects a hot item from a burst of one-hit scans.

    Cache C=2:
    - [1, 2, 1] -> 1 is hot (visited=1), 2 is unvisited (visited=0). Queue head->tail: [2, 1].
    - Now scan [3, 4]:
      - SIEVE on 3: hand starts at tail (1, visited=1) -> clears 1.visited=0, moves prev to 2 (visited=0) -> evicts 2!
        hand becomes prev[2] = None. Inserts 3 at head -> Queue [3, 1].
      - Next request 1: HIT! (1 is still in cache -> 1.visited=1!).
      - Next scan 4: hand is None -> starts at tail (1, visited=1) -> clears 1.visited=0, moves prev to 3 (visited=0) -> evicts 3!
        Inserts 4 at head -> Queue [4, 1].
      - Next request 1: HIT again!
    """
    seq = [1, 2, 1, 3, 1, 4, 1]
    stream = make_synthetic_stream(seq)
    sieve = simulate(stream, "SIEVE", capacity=2, byte_mode=False)
    # Misses only on first appearance of 1, 2, 3, 4 -> 4 misses total; all three repeats of 1 HIT!
    assert sieve.object_misses == 4


def test_belady_optimality_invariant_across_all_online_algos() -> None:
    """Belady's Theorem invariant: under unit object sizes, BELADY_MIN never has more misses
    than ANY online demand-paging algorithm (FIFO, LRU, CLOCK, LFU, SIEVE).
    """
    rng = np.random.default_rng(42)
    # Zipf-like skewed synthetic stream + scan bursts
    zipf_keys = rng.zipf(a=1.3, size=3000).tolist()
    stream = make_synthetic_stream(zipf_keys)

    for cap in [1, 5, 15, 50, 150]:
        belady = simulate(stream, "BELADY_MIN", capacity=cap, byte_mode=False)
        for algo in ["FIFO", "LRU", "CLOCK", "LFU", "SIEVE"]:
            online = simulate(stream, algo, capacity=cap, byte_mode=False)
            assert belady.object_misses <= online.object_misses, (
                f"Invariant violated at cap={cap}: BELADY={belady.object_misses} > {algo}={online.object_misses}"
            )


def test_byte_capacity_evicts_multiple_small_items_and_rejects_oversized() -> None:
    """Verify byte-level accounting when a large object evicts multiple small objects
    and when an oversized object (> capacity) is safely bypassed without corrupting cache.
    """
    sizes = {1: 40, 2: 40, 3: 80, 4: 200}
    # Capacity = 100 bytes:
    # 1 (40B, miss) -> {1} (40B)
    # 2 (40B, miss) -> {2,1} (80B)
    # 3 (80B, miss) -> must evict BOTH 1 and 2 to fit 80B! -> {3} (80B)
    # 3 (80B, hit!)
    # 4 (200B > 100B, miss & bypassed! 3 must remain in cache!)
    # 3 (80B, hit!)
    stream = make_synthetic_stream([1, 2, 3, 3, 4, 3], sizes=sizes)
    for algo in ["FIFO", "LRU", "CLOCK", "LFU", "SIEVE", "BELADY_MIN"]:
        res = simulate(stream, algo, capacity=100, byte_mode=True)
        assert res.object_misses == 4, f"{algo} expected 4 misses, got {res.object_misses}"
        assert res.byte_misses == 40 + 40 + 80 + 200


def test_csv_loader_backfills_zero_val_size_and_skips_delete(tmp_path: Path) -> None:
    """Verify Twitter CSV anomaly handling: zero value_size on miss is backfilled from add,
    and delete operations are counted and excluded from the closed-system stream.
    """
    csv_file = tmp_path / "mini_cluster.csv"
    csv_file.write_text(
        "0,keyA,10,0,1,get,0\n"
        "1,keyA,10,90,1,add,600\n"
        "2,keyB,12,0,2,get,0\n"
        "3,keyA,10,90,1,delete,0\n"
        "4,keyA,10,90,1,get,0\n",
        encoding="utf-8",
    )
    stream = load_trace_stream(csv_file)
    assert stream.skipped_deletes == 1
    assert stream.backfilled_zero_val_reads == 1
    assert len(stream.obj_ids) == 4
    # keyA canonical size = 10 + 90 = 100; keyB (never had v_size > 0) = 12 + 0 = 12
    assert stream.req_Byte_sizes[0] == 100
    assert stream.req_Byte_sizes[2] == 12
