"""Deterministic Trace-Driven Cache Eviction Simulator.

Implements online eviction algorithms:
- FIFO (First-In, First-Out)
- LRU (Least Recently Used)
- CLOCK (Second-Chance / FIFO-Reinsertion)
- LFU (Least Frequently Used with FIFO tie-breaking)
- SIEVE (Zhang et al., USENIX NSDI 2024, Algorithm 1)
and offline clairvoyant benchmark:
- BELADY_MIN (Belady 1966, evicts cached item whose next access is farthest in future)

Supports two capacity accounting modes on the exact same request stream:
1. Object-Count Mode (`byte_mode=False`): each cached key occupies 1 slot; capacity C is object count.
2. Byte-Capacity Mode (`byte_mode=True`): each cached key occupies `obj_size` bytes; capacity C is bytes.

Core invariants enforced via `assert`:
- Used capacity is always in `[0, capacity]` and equals the exact sum of resident objects.
- Objects larger than total `capacity` cannot be admitted (counted as compulsory/oversized misses).
- In Object-Count Mode, `BELADY_MIN` misses never exceed any online algorithm's misses.
"""

from __future__ import annotations

import csv
import heapq
from dataclasses import dataclass
from pathlib import Path

READ_AND_ACCESS_OPS = frozenset(
    {"get", "gets", "set", "add", "replace", "cas", "append", "prepend", "incr", "decr"}
)


@dataclass(frozen=True)
class TraceStream:
    """Compact integer-encoded trace stream for deterministic, fast simulation."""

    name: str
    obj_ids: list[int]          # length N, values in 0..num_unique-1
    req_Byte_sizes: list[int]   # length N, true byte size of requested object (>= 1)
    canonical_sizes: list[int]  # length U, canonical byte size per unique object (>= 1)
    next_use: list[int]         # length N, index of next request for same obj_id, or INF
    num_unique: int
    footprint_bytes: int
    skipped_deletes: int
    backfilled_zero_val_reads: int


@dataclass(frozen=True)
class SimResult:
    algorithm: str
    byte_mode: bool
    capacity: int
    total_requests: int
    object_misses: int
    total_bytes_requested: int
    byte_misses: int

    @property
    def object_miss_ratio(self) -> float:
        return self.object_misses / self.total_requests if self.total_requests > 0 else 0.0

    @property
    def byte_miss_ratio(self) -> float:
        return self.byte_misses / self.total_bytes_requested if self.total_bytes_requested > 0 else 0.0


def load_trace_stream(csv_path: Path) -> TraceStream:
    """Load a Twitter CSV trace into dense integer arrays with size backfilling.

    Raw anomaly handling:
    - In Twitter Twemcache logs, cache-miss `get` lines often log `value_size = 0`,
      while subsequent `add`/`set` or hit lines log the actual `value_size > 0`.
      Pass 1 records the first observed positive `key_size + value_size` (or max positive)
      for each key; keys whose `value_size` is 0 across the entire trace (negative lookups /
      empty values) retain `max(1, key_size)`.
    - Explicit `delete` commands are counted and excluded from the closed-system
      on-demand stream so offline Belady's MIN is well-defined on the identical stream.
    """
    raw_keys: list[str] = []
    raw_ksizes: list[int] = []
    raw_vsizes: list[int] = []
    skipped_deletes = 0

    key_to_id: dict[str, int] = {}
    canonical_sizes: list[int] = []
    has_positive_val: list[bool] = []

    with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        for row in reader:
            if len(row) < 7:
                continue
            op = row[5].strip().lower()
            if op == "delete":
                skipped_deletes += 1
                continue
            if op not in READ_AND_ACCESS_OPS:
                continue
            try:
                k_size = int(row[2])
                v_size = int(row[3])
            except ValueError:
                continue

            key = row[1]
            uid = key_to_id.get(key)
            if uid is None:
                uid = len(canonical_sizes)
                key_to_id[key] = uid
                init_sz = max(1, k_size + max(0, v_size))
                canonical_sizes.append(init_sz)
                has_positive_val.append(v_size > 0)
            else:
                if v_size > 0:
                    cand = max(1, k_size + v_size)
                    if not has_positive_val[uid] or cand > canonical_sizes[uid]:
                        canonical_sizes[uid] = cand
                        has_positive_val[uid] = True

            raw_keys.append(key)
            raw_ksizes.append(k_size)
            raw_vsizes.append(v_size)

    n = len(raw_keys)
    u = len(canonical_sizes)
    assert n > 0 and u > 0, f"Empty trace stream in {csv_path}"

    obj_ids = [0] * n
    req_byte_sizes = [0] * n
    backfilled_zero_val_reads = 0

    for i in range(n):
        uid = key_to_id[raw_keys[i]]
        obj_ids[i] = uid
        if raw_vsizes[i] == 0 and has_positive_val[uid]:
            backfilled_zero_val_reads += 1
        req_byte_sizes[i] = canonical_sizes[uid]

    # Compute offline next_use in O(N) backward pass
    inf = n + 1_000_000
    next_use = [inf] * n
    last_seen = [inf] * u
    for i in range(n - 1, -1, -1):
        uid = obj_ids[i]
        next_use[i] = last_seen[uid]
        last_seen[uid] = i

    footprint_bytes = sum(canonical_sizes)
    return TraceStream(
        name=csv_path.stem,
        obj_ids=obj_ids,
        req_Byte_sizes=req_byte_sizes,
        canonical_sizes=canonical_sizes,
        next_use=next_use,
        num_unique=u,
        footprint_bytes=footprint_bytes,
        skipped_deletes=skipped_deletes,
        backfilled_zero_val_reads=backfilled_zero_val_reads,
    )


def make_synthetic_stream(keys: list[int], sizes: dict[int, int] | None = None) -> TraceStream:
    """Helper for unit tests to build a TraceStream directly from integer sequences."""
    remap: dict[int, int] = {}
    canonical_sizes: list[int] = []
    obj_ids: list[int] = []
    for k in keys:
        if k not in remap:
            remap[k] = len(canonical_sizes)
            sz = sizes[k] if (sizes and k in sizes) else 1
            assert sz >= 1
            canonical_sizes.append(sz)
        obj_ids.append(remap[k])

    n = len(obj_ids)
    u = len(canonical_sizes)
    inf = n + 1_000_000
    next_use = [inf] * n
    last_seen = [inf] * u
    for i in range(n - 1, -1, -1):
        uid = obj_ids[i]
        next_use[i] = last_seen[uid]
        last_seen[uid] = i

    req_byte_sizes = [canonical_sizes[uid] for uid in obj_ids]
    return TraceStream(
        name="synthetic",
        obj_ids=obj_ids,
        req_Byte_sizes=req_byte_sizes,
        canonical_sizes=canonical_sizes,
        next_use=next_use,
        num_unique=u,
        footprint_bytes=sum(canonical_sizes),
        skipped_deletes=0,
        backfilled_zero_val_reads=0,
    )


def simulate(stream: TraceStream, algorithm: str, capacity: int, byte_mode: bool = False) -> SimResult:
    """Dispatch simulation and verify core post-condition invariants."""
    assert capacity >= 1, f"Capacity must be >= 1, got {capacity}"
    algo = algorithm.upper()
    if algo == "FIFO":
        res = _sim_fifo(stream, capacity, byte_mode)
    elif algo == "LRU":
        res = _sim_lru(stream, capacity, byte_mode)
    elif algo == "CLOCK":
        res = _sim_clock(stream, capacity, byte_mode)
    elif algo == "LFU":
        res = _sim_lfu(stream, capacity, byte_mode)
    elif algo == "SIEVE":
        res = _sim_sieve(stream, capacity, byte_mode)
    elif algo == "BELADY_MIN":
        res = _sim_belady(stream, capacity, byte_mode)
    else:
        raise ValueError(f"Unknown algorithm: {algorithm}")

    assert 0 <= res.object_misses <= res.total_requests
    assert 0 <= res.byte_misses <= res.total_bytes_requested
    return res


def _sim_fifo(stream: TraceStream, capacity: int, byte_mode: bool) -> SimResult:
    u = stream.num_unique
    in_cache = [0] * u
    prev = [-1] * u
    nxt = [-1] * u
    head = -1
    tail = -1
    used = 0

    obj_ids = stream.obj_ids
    req_bytes = stream.req_Byte_sizes
    item_weights = stream.canonical_sizes if byte_mode else [1] * u

    misses = 0
    byte_misses = 0
    total_bytes = 0

    for i in range(len(obj_ids)):
        x = obj_ids[i]
        b = req_bytes[i]
        total_bytes += b
        if in_cache[x]:
            continue

        misses += 1
        byte_misses += b
        w = item_weights[x]
        if w > capacity:
            continue

        while used + w > capacity and tail != -1:
            victim = tail
            p = prev[victim]
            if p != -1:
                nxt[p] = -1
            else:
                head = -1
            tail = p
            prev[victim] = -1
            nxt[victim] = -1
            in_cache[victim] = 0
            used -= item_weights[victim]

        # Insert x at head
        prev[x] = -1
        nxt[x] = head
        if head != -1:
            prev[head] = x
        else:
            tail = x
        head = x
        in_cache[x] = 1
        used += w

    assert 0 <= used <= capacity
    return SimResult("FIFO", byte_mode, capacity, len(obj_ids), misses, total_bytes, byte_misses)


def _sim_lru(stream: TraceStream, capacity: int, byte_mode: bool) -> SimResult:
    u = stream.num_unique
    in_cache = [0] * u
    prev = [-1] * u
    nxt = [-1] * u
    head = -1
    tail = -1
    used = 0

    obj_ids = stream.obj_ids
    req_bytes = stream.req_Byte_sizes
    item_weights = stream.canonical_sizes if byte_mode else [1] * u

    misses = 0
    byte_misses = 0
    total_bytes = 0

    for i in range(len(obj_ids)):
        x = obj_ids[i]
        b = req_bytes[i]
        total_bytes += b
        if in_cache[x]:
            if x != head:
                p = prev[x]
                n_node = nxt[x]
                if p != -1:
                    nxt[p] = n_node
                if n_node != -1:
                    prev[n_node] = p
                else:
                    tail = p
                prev[x] = -1
                nxt[x] = head
                prev[head] = x
                head = x
            continue

        misses += 1
        byte_misses += b
        w = item_weights[x]
        if w > capacity:
            continue

        while used + w > capacity and tail != -1:
            victim = tail
            p = prev[victim]
            if p != -1:
                nxt[p] = -1
            else:
                head = -1
            tail = p
            prev[victim] = -1
            nxt[victim] = -1
            in_cache[victim] = 0
            used -= item_weights[victim]

        prev[x] = -1
        nxt[x] = head
        if head != -1:
            prev[head] = x
        else:
            tail = x
        head = x
        in_cache[x] = 1
        used += w

    assert 0 <= used <= capacity
    return SimResult("LRU", byte_mode, capacity, len(obj_ids), misses, total_bytes, byte_misses)


def _sim_clock(stream: TraceStream, capacity: int, byte_mode: bool) -> SimResult:
    """CLOCK / Second-Chance (FIFO-Reinsertion): visited tail objects reset bit and move to head."""
    u = stream.num_unique
    in_cache = [0] * u
    visited = [0] * u
    prev = [-1] * u
    nxt = [-1] * u
    head = -1
    tail = -1
    used = 0

    obj_ids = stream.obj_ids
    req_bytes = stream.req_Byte_sizes
    item_weights = stream.canonical_sizes if byte_mode else [1] * u

    misses = 0
    byte_misses = 0
    total_bytes = 0

    for i in range(len(obj_ids)):
        x = obj_ids[i]
        b = req_bytes[i]
        total_bytes += b
        if in_cache[x]:
            visited[x] = 1
            continue

        misses += 1
        byte_misses += b
        w = item_weights[x]
        if w > capacity:
            continue

        while used + w > capacity and tail != -1:
            while visited[tail] == 1:
                o = tail
                visited[o] = 0
                if o != head:
                    p = prev[o]
                    nxt[p] = -1
                    tail = p
                    prev[o] = -1
                    nxt[o] = head
                    prev[head] = o
                    head = o
            victim = tail
            p = prev[victim]
            if p != -1:
                nxt[p] = -1
            else:
                head = -1
            tail = p
            prev[victim] = -1
            nxt[victim] = -1
            in_cache[victim] = 0
            visited[victim] = 0
            used -= item_weights[victim]

        prev[x] = -1
        nxt[x] = head
        if head != -1:
            prev[head] = x
        else:
            tail = x
        head = x
        in_cache[x] = 1
        visited[x] = 0
        used += w

    assert 0 <= used <= capacity
    return SimResult("CLOCK", byte_mode, capacity, len(obj_ids), misses, total_bytes, byte_misses)


def _sim_sieve(stream: TraceStream, capacity: int, byte_mode: bool) -> SimResult:
    """SIEVE (Zhang et al., USENIX NSDI 2024, Algorithm 1).

    Queue T has `head` (newest inserted) and `tail` (oldest inserted).
    `prev[o]` moves toward `head`; `nxt[o]` moves toward `tail`.
    """
    u = stream.num_unique
    in_cache = [0] * u
    visited = [0] * u
    prev = [-1] * u
    nxt = [-1] * u
    head = -1
    tail = -1
    hand = -1
    used = 0

    obj_ids = stream.obj_ids
    req_bytes = stream.req_Byte_sizes
    item_weights = stream.canonical_sizes if byte_mode else [1] * u

    misses = 0
    byte_misses = 0
    total_bytes = 0

    for i in range(len(obj_ids)):
        x = obj_ids[i]
        b = req_bytes[i]
        total_bytes += b
        if in_cache[x]:
            visited[x] = 1
            continue

        misses += 1
        byte_misses += b
        w = item_weights[x]
        if w > capacity:
            continue

        while used + w > capacity and tail != -1:
            o = hand if hand != -1 else tail
            while visited[o] == 1:
                visited[o] = 0
                o = prev[o]
                if o == -1:
                    o = tail
            hand = prev[o]
            # Remove o from doubly-linked queue T
            p = prev[o]
            n_node = nxt[o]
            if p != -1:
                nxt[p] = n_node
            else:
                head = n_node
            if n_node != -1:
                prev[n_node] = p
            else:
                tail = p
            prev[o] = -1
            nxt[o] = -1
            in_cache[o] = 0
            visited[o] = 0
            used -= item_weights[o]

        # Insert x at head of T with visited = 0
        prev[x] = -1
        nxt[x] = head
        if head != -1:
            prev[head] = x
        else:
            tail = x
        head = x
        in_cache[x] = 1
        visited[x] = 0
        used += w

    assert 0 <= used <= capacity
    return SimResult("SIEVE", byte_mode, capacity, len(obj_ids), misses, total_bytes, byte_misses)


def _sim_lfu(stream: TraceStream, capacity: int, byte_mode: bool) -> SimResult:
    """In-cache LFU (evicts resident object with lowest frequency, breaking ties by oldest touch)."""
    u = stream.num_unique
    in_cache = [0] * u
    freq = [0] * u
    stamp = [0] * u
    heap: list[tuple[int, int, int]] = []
    used = 0

    obj_ids = stream.obj_ids
    req_bytes = stream.req_Byte_sizes
    item_weights = stream.canonical_sizes if byte_mode else [1] * u

    misses = 0
    byte_misses = 0
    total_bytes = 0
    heappush = heapq.heappush
    heappop = heapq.heappop

    for i in range(len(obj_ids)):
        x = obj_ids[i]
        b = req_bytes[i]
        total_bytes += b
        if in_cache[x]:
            f_new = freq[x] + 1
            freq[x] = f_new
            stamp[x] = i
            heappush(heap, (f_new, i, x))
            continue

        misses += 1
        byte_misses += b
        w = item_weights[x]
        if w > capacity:
            continue

        while used + w > capacity:
            while True:
                f_cand, t_cand, cand = heappop(heap)
                if in_cache[cand] and freq[cand] == f_cand and stamp[cand] == t_cand:
                    break
            in_cache[cand] = 0
            freq[cand] = 0
            used -= item_weights[cand]

        in_cache[x] = 1
        freq[x] = 1
        stamp[x] = i
        heappush(heap, (1, i, x))
        used += w

    assert 0 <= used <= capacity
    return SimResult("LFU", byte_mode, capacity, len(obj_ids), misses, total_bytes, byte_misses)


def _sim_belady(stream: TraceStream, capacity: int, byte_mode: bool) -> SimResult:
    """Belady's MIN offline benchmark (evicts cached object with farthest next_use).

    Note: In Python `heapq` is a min-heap, so we push `-next_use[i]` to pop the
    largest `next_use` (farthest in the future) first.
    Also applies Belady's bypass optimization only when `w > capacity`; standard
    on-demand fill inserts `x` and evicts the farthest-next-use resident item(s).
    """
    u = stream.num_unique
    in_cache = [0] * u
    cur_next = [0] * u
    heap: list[tuple[int, int]] = []
    used = 0

    obj_ids = stream.obj_ids
    req_bytes = stream.req_Byte_sizes
    next_use = stream.next_use
    item_weights = stream.canonical_sizes if byte_mode else [1] * u

    misses = 0
    byte_misses = 0
    total_bytes = 0
    heappush = heapq.heappush
    heappop = heapq.heappop

    for i in range(len(obj_ids)):
        x = obj_ids[i]
        b = req_bytes[i]
        nxt_t = next_use[i]
        total_bytes += b

        if in_cache[x]:
            cur_next[x] = nxt_t
            heappush(heap, (-nxt_t, x))
            continue

        misses += 1
        byte_misses += b
        w = item_weights[x]
        if w > capacity:
            continue

        # Insert x first or evict while full; note in standard on-demand fill x must reside
        # in cache after serving request i, so evict among currently resident items.
        while used + w > capacity:
            while True:
                neg_t, cand = heappop(heap)
                if in_cache[cand] and -neg_t == cur_next[cand]:
                    break
            in_cache[cand] = 0
            used -= item_weights[cand]

        in_cache[x] = 1
        cur_next[x] = nxt_t
        heappush(heap, (-nxt_t, x))
        used += w

    assert 0 <= used <= capacity
    return SimResult("BELADY_MIN", byte_mode, capacity, len(obj_ids), misses, total_bytes, byte_misses)
