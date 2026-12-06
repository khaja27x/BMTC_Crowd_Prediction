"""Focused verification test suite for Phase 4, Step 4C-1: Topology Cache."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import FrozenInstanceError
import os
import py_compile
import sqlite3
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.database import get_db_connection
from backend.topology import (
    PatternMeta,
    StopInfo,
    TopologyCache,
    _build_weekday_mask,
    _reset_topology_cache,
    get_topology_cache,
)

passed = 0
failed = 0


def record(name: str, ok: bool, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"[PASS] {name}: {detail}")
    else:
        failed += 1
        print(f"[FAIL] {name}: {detail}")


# Test 1: Bytecode compilation
try:
    py_compile.compile("backend/topology.py", doraise=True)
    record("Test 1: Compile backend/topology.py", True, "Compiled without errors")
except Exception as e:
    record("Test 1: Compile backend/topology.py", False, str(e))


# Test 2: No stop_times query executed during cache loading + real DB load
executed_sql: list[str] = []


class AuditingCursor:
    def __init__(self, inner):
        self._inner = inner

    def execute(self, sql, *args, **kwargs):
        executed_sql.append(sql)
        return self._inner.execute(sql, *args, **kwargs)

    def fetchall(self):
        return self._inner.fetchall()


class AuditingConn:
    def __init__(self, inner):
        self._inner = inner

    def cursor(self):
        return AuditingCursor(self._inner.cursor())


@contextmanager
def auditing_db_connection():
    with get_db_connection() as conn:
        yield AuditingConn(conn)


try:
    _reset_topology_cache()
    cache = get_topology_cache(conn_factory=auditing_db_connection)
    assert isinstance(cache, TopologyCache)
    assert len(executed_sql) == 4, f"Expected 4 queries, got {len(executed_sql)}"
    for sql in executed_sql:
        assert "stop_times" not in sql.lower(), f"stop_times referenced in SQL: {sql}"
    assert len(cache.stop_meta) == 10128, f"Expected 10128 stops, got {len(cache.stop_meta)}"
    assert len(cache.pattern_meta) == 8878, f"Expected 8878 patterns, got {len(cache.pattern_meta)}"
    assert len(cache.pattern_stops) == 8878, f"Expected 8878 pattern_stops, got {len(cache.pattern_stops)}"
    assert len(cache.stop_to_patterns) == 9936, f"Expected 9936 active stops, got {len(cache.stop_to_patterns)}"
    assert len(cache.service_masks) == 61, f"Expected 61 service masks, got {len(cache.service_masks)}"
    record(
        "Test 2: Real DB load & zero stop_times access",
        True,
        f"Loaded in {cache.load_duration_ms} ms; 4 SQL queries, 0 stop_times references",
    )
except Exception as e:
    record("Test 2: Real DB load & zero stop_times access", False, str(e))


# Test 3: Deterministic ordering
try:
    for pat_id, stops in cache.pattern_stops.items():
        seqs = [seq for _, seq in stops]
        assert seqs == sorted(seqs), f"Pattern {pat_id} sequences not sorted"
        assert len(seqs) == len(set(seqs)), f"Pattern {pat_id} has duplicate stop_sequence"

    for stop_id, entries in cache.stop_to_patterns.items():
        assert list(entries) == sorted(entries, key=lambda x: (x[0], x[1])), (
            f"stop_to_patterns[{stop_id}] not deterministically sorted"
        )
    record("Test 3: Deterministic ordering", True, "All 8,878 patterns and 9,936 stop entries sorted")
except Exception as e:
    record("Test 3: Deterministic ordering", False, str(e))


# Test 4: Repeated stop IDs in loop patterns preserved
try:
    repeated = []
    for pat_id, stops in cache.pattern_stops.items():
        seen_on_pat: dict[str, list[int]] = {}
        for stop_id, seq in stops:
            seen_on_pat.setdefault(stop_id, []).append(seq)
        for stop_id, seqs in seen_on_pat.items():
            if len(seqs) > 1:
                repeated.append((pat_id, stop_id, seqs))

    assert len(repeated) >= 1, "Expected at least 1 repeated (pattern_id, stop_id) in dataset"
    pat_id, stop_id, seqs = repeated[0]
    reverse_seqs = [s for p, s in cache.stop_to_patterns[stop_id] if p == pat_id]
    assert sorted(reverse_seqs) == sorted(seqs), f"Mismatch in loop sequences: {reverse_seqs} vs {seqs}"
    record(
        "Test 4: Repeated stop preservation in loop patterns",
        True,
        f"Found {len(repeated)} loop pair(s); sample ({pat_id}, {stop_id}) preserved seqs {seqs}",
    )
except Exception as e:
    record("Test 4: Repeated stop preservation in loop patterns", False, str(e))


# Test 5: Service-mask construction
try:
    sample_row = {
        "monday": 1,
        "tuesday": 0,
        "wednesday": 1,
        "thursday": 0,
        "friday": 0,
        "saturday": 0,
        "sunday": 1,
    }
    mask = _build_weekday_mask(sample_row)  # type: ignore[arg-type]
    assert mask == (1 | 4 | 64), f"Expected 69, got {mask}"
    assert all(0 <= m <= 127 for m in cache.service_masks.values()), "Mask out of 7-bit range"
    record("Test 5: Service-mask construction", True, f"Bitmask encoding verified (0..127); sample={mask}")
except Exception as e:
    record("Test 5: Service-mask construction", False, str(e))


# Test 6: Thread-safe single initialization & reuse
try:
    _reset_topology_cache()
    load_calls = 0

    @contextmanager
    def counting_conn():
        global load_calls
        load_calls += 1
        with get_db_connection() as conn:
            yield conn

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda _: get_topology_cache(conn_factory=counting_conn), range(32)))

    first_id = id(results[0])
    assert all(id(r) == first_id for r in results), "Threads received different cache instances!"
    assert load_calls == 1, f"Expected exactly 1 DB load across 32 concurrent calls, got {load_calls}"
    # Subsequent reuse without factory args
    reused = get_topology_cache()
    assert id(reused) == first_id, "Cache was rebuilt on subsequent call!"
    record(
        "Test 6: Thread-safe single initialization and reuse",
        True,
        f"32 concurrent calls across 16 threads triggered {load_calls} load; singleton id={first_id}",
    )
except Exception as e:
    record("Test 6: Thread-safe single initialization and reuse", False, str(e))


# Test 7: Immutability after initialization
try:
    c = get_topology_cache()
    attr_blocked = False
    try:
        c.load_duration_ms = 999.0  # type: ignore[misc]
    except FrozenInstanceError:
        attr_blocked = True
    assert attr_blocked, "TopologyCache attribute mutation was not blocked"

    map_blocked = False
    try:
        c.stop_to_patterns["NEW"] = ()  # type: ignore[index]
    except TypeError:
        map_blocked = True
    assert map_blocked, "MappingProxyType mutation was not blocked"

    sample_stop = next(iter(c.stop_meta.values()))
    stop_blocked = False
    try:
        sample_stop.stop_name = "MUTATED"  # type: ignore[misc]
    except FrozenInstanceError:
        stop_blocked = True
    assert stop_blocked, "StopInfo mutation was not blocked"

    sample_pat = next(iter(c.pattern_meta.values()))
    pat_blocked = False
    try:
        sample_pat.route_short_name = "MUTATED"  # type: ignore[misc]
    except FrozenInstanceError:
        pat_blocked = True
    assert pat_blocked, "PatternMeta mutation was not blocked"

    record("Test 7: Immutability enforcement", True, "Frozen dataclasses and MappingProxyType blocked all mutations")
except Exception as e:
    record("Test 7: Immutability enforcement", False, str(e))


# Test 8: Failure safety (no partial initialization on error)
try:
    _reset_topology_cache()

    @contextmanager
    def failing_conn():
        raise sqlite3.OperationalError("Simulated DB connection failure")
        yield  # pragma: no cover

    failed_cleanly = False
    try:
        get_topology_cache(conn_factory=failing_conn)
    except sqlite3.OperationalError:
        failed_cleanly = True
    assert failed_cleanly, "Simulated error was swallowed"

    # Subsequent valid call must succeed cleanly (cache was not stuck in partial state)
    recovered = get_topology_cache(conn_factory=get_db_connection)
    assert isinstance(recovered, TopologyCache) and len(recovered.stop_meta) == 10128
    record("Test 8: Failure atomicity & clean recovery", True, "Failed load left no partial cache; subsequent load succeeded")
except Exception as e:
    record("Test 8: Failure atomicity & clean recovery", False, str(e))


print("\n" + "=" * 70)
print(f"STEP 4C-1 TOPOLOGY CACHE TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
