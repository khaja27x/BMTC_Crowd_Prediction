"""Focused verification suite for Phase 4, Step 4C-5 Stage 2: Round 1B Pre-Pruning."""

from contextlib import contextmanager
import os
import sqlite3
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.topology import _load_topology_cache
from backend.two_transfer import (
    _compute_viable_r1_occurrences,
    build_backward_reach,
    search_two_transfer_routes,
)
from scratch.test_two_transfer_step4c2 import create_synthetic_db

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


def build_loop_pruning_db() -> sqlite3.Connection:
    conn = create_synthetic_db()
    cur = conn.cursor()
    # Add DEAD_STOP (no P2 connection to X2) and loop patterns:
    # P1_DEAD: O(1) -> DEAD_STOP(2) -> DEAD_STOP2(3) (zero viable X1!)
    # P1_LOOP: X1(1) -> O(2) -> DEAD_STOP(3) -> X1(4) -> DEAD_STOP2(5)
    # P2_LOOP: X1(1) -> X2(2) -> X1(3) (visits X1 before AND after X2!)
    cur.executemany(
        "INSERT INTO stops VALUES (?, ?, ?, ?)",
        [
            ("DEAD1", "Dead Stop 1", 12.91, 77.51),
            ("DEAD2", "Dead Stop 2", 12.915, 77.515),
        ],
    )
    cur.executemany(
        "INSERT INTO routes VALUES (?, ?, ?)",
        [
            ("R1D", "101D", "O-DEAD"),
            ("R1L", "101L", "Loop1"),
            ("R2L", "202L", "Loop2"),
        ],
    )
    cur.executemany(
        "INSERT INTO trip_patterns VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("P1_DEAD", "R1D", 0, "O", "DEAD2", 3),
            ("P1_LOOP", "R1L", 0, "X1", "DEAD2", 5),
            ("P2_LOOP", "R2L", 0, "X1", "X1", 3),
        ],
    )
    cur.executemany(
        "INSERT INTO pattern_stops VALUES (?, ?, ?)",
        [
            ("P1_DEAD", "O", 1),
            ("P1_DEAD", "DEAD1", 2),
            ("P1_DEAD", "DEAD2", 3),
            ("P1_LOOP", "X1", 1),     # before O(2) - invalid!
            ("P1_LOOP", "O", 2),
            ("P1_LOOP", "DEAD1", 3),  # nonviable intermediate
            ("P1_LOOP", "X1", 4),     # after O(2) - viable!
            ("P1_LOOP", "DEAD2", 5),  # nonviable tail
            ("P2_LOOP", "X1", 1),     # before X2(2) - viable!
            ("P2_LOOP", "X2", 2),
            ("P2_LOOP", "X1", 3),     # after X2(2) - nonviable!
        ],
    )
    cur.executemany(
        "INSERT INTO trips VALUES (?, ?, ?, ?, NULL, ?, ?)",
        [
            ("T1_DEAD", "R1D", "S_DAILY",   0, "DEAD2", "P1_DEAD"),
            ("T1_LOOP", "R1L", "S_MON_TUE", 0, "DEAD2", "P1_LOOP"),
            ("T2_LOOP", "R2L", "S_TUE_WED", 0, "X1",    "P2_LOOP"),
            ("T3_BADW", "R3",  "S_TUE_FRI", 0, "D",     "P3"),  # wait=2m (<5m)
            ("T3_OK",   "R3",  "S_TUE_FRI", 0, "D",     "P3"),  # wait=10m (valid, Tue)
            ("T3_MAXW", "R3",  "S_TUE_FRI", 0, "D",     "P3"),  # wait=50m (>45m)
            ("T3_BADD", "R3",  "S_MON_WED", 0, "D",     "P3"),  # no common day with T1+T2
        ],
    )
    cur.executemany(
        "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("T1_DEAD", "O",     1, 28800, 28800, "08:00:00", "08:00:00"),
            ("T1_DEAD", "DEAD1", 2, 29100, 29100, "08:05:00", "08:05:00"),
            ("T1_DEAD", "DEAD2", 3, 29400, 29400, "08:10:00", "08:10:00"),
            ("T1_LOOP", "X1",    1, 28500, 28500, "07:55:00", "07:55:00"),  # before O
            ("T1_LOOP", "O",     2, 28800, 28800, "08:00:00", "08:00:00"),
            ("T1_LOOP", "DEAD1", 3, 29100, 29100, "08:05:00", "08:05:00"),
            ("T1_LOOP", "X1",    4, 29400, 29400, "08:10:00", "08:10:00"),
            ("T1_LOOP", "DEAD2", 5, 29700, 29700, "08:15:00", "08:15:00"),
            ("T2_LOOP", "X1",    1, 30000, 30000, "08:20:00", "08:20:00"),  # wait1=10m
            ("T2_LOOP", "X2",    2, 30600, 30600, "08:30:00", "08:30:00"),
            ("T2_LOOP", "X1",    3, 31200, 31200, "08:40:00", "08:40:00"),
            ("T3_BADW", "X2",    2, 30720, 30720, "08:32:00", "08:32:00"),  # wait2=2m < 5m
            ("T3_BADW", "D",     3, 31020, 31020, "08:37:00", "08:37:00"),
            ("T3_OK",   "X2",    2, 31200, 31200, "08:40:00", "08:40:00"),  # wait2=10m
            ("T3_OK",   "D",     3, 31800, 31800, "08:50:00", "08:50:00"),
            ("T3_MAXW", "X2",    2, 33600, 33600, "09:20:00", "09:20:00"),  # wait2=50m > 45m
            ("T3_MAXW", "D",     3, 34200, 34200, "09:30:00", "09:30:00"),
            ("T3_BADD", "X2",    2, 31320, 31320, "08:42:00", "08:42:00"),  # bad day mask
            ("T3_BADD", "D",     3, 31920, 31920, "08:52:00", "08:52:00"),
        ],
    )
    conn.commit()
    return conn


# Test 1: Occurrence-level pruning (dead-end pruned, viable kept, loop seqs respected)
try:
    conn = build_loop_pruning_db()
    r1b_sql_trips: list[str] = []
    r1b_between_bounds: list[tuple[int, int]] = []

    class AuditCursor:
        def __init__(self, inner):
            self._inner = inner

        def execute(self, sql, params=()):
            if "FROM stop_times" in sql and "BETWEEN ? AND ?" in sql:
                # params: [*trip_ids, min_seq, max_seq, limit]
                r1b_sql_trips.extend(params[:-3])
                r1b_between_bounds.append((params[-3], params[-2]))
            return self._inner.execute(sql, params)

        def fetchall(self):
            return self._inner.fetchall()

    class AuditConn:
        def __init__(self, inner):
            self._inner = inner

        def cursor(self):
            return AuditCursor(self._inner.cursor())

        def set_progress_handler(self, h, n):
            return self._inner.set_progress_handler(h, n)

    @contextmanager
    def sf():
        yield AuditConn(conn)

    topo = _load_topology_cache(sf)
    x2_to_p3 = build_backward_reach("O", "D", topo)
    dest_info = topo.stop_meta["D"]

    # Direct check on _compute_viable_r1_occurrences
    from backend.two_transfer import _TripBoardRow

    dummy_trips = [
        _TripBoardRow("P1_DEAD", 1, "T1_DEAD", "S_DAILY", None, 28800, "08:00:00"),
        _TripBoardRow("P1_LOOP", 2, "T1_LOOP", "S_MON_TUE", None, 28800, "08:00:00"),
    ]
    viable_map = _compute_viable_r1_occurrences(
        dummy_trips, "O", "D", x2_to_p3, dest_info.stop_lat, dest_info.stop_lon, topo
    )
    assert viable_map[("P1_DEAD", 1)] == frozenset(), f"P1_DEAD should have empty viable seqs: {viable_map}"
    assert viable_map[("P1_LOOP", 2)] == frozenset({4}), f"P1_LOOP should keep only seq 4: {viable_map}"
    record("Test 1: Dead-end pruned & loop occurrence seq 4 preserved", True, f"viable_map={viable_map}")
except Exception as e:
    record("Test 1: Dead-end pruned & loop occurrence seq 4 preserved", False, str(e))


# Test 2: SQL narrowing excludes dead trips & respects BETWEEN [4, 4]
try:
    res = search_two_transfer_routes(
        "O", "D", day=None, departure_after="07:30:00",
        min_transfer_minutes=5, max_transfer_minutes=45, limit=5,
        topology=topo, conn_factory=sf,
    )
    assert "T1_DEAD" not in r1b_sql_trips, "T1_DEAD was not excluded before Round 1B SQL!"
    assert "T1_LOOP" in r1b_sql_trips, "T1_LOOP missing from Round 1B SQL!"
    assert r1b_between_bounds == [(4, 4)], f"Expected BETWEEN (4, 4), got {r1b_between_bounds}"
    record("Test 2: Round 1B SQL excludes dead trip & narrows seq bounds", True, f"trips={r1b_sql_trips}, bounds={r1b_between_bounds}")
except Exception as e:
    record("Test 2: Round 1B SQL excludes dead trip & narrows seq bounds", False, str(e))


# Test 3: Transfer waits, service masks, boarding seq, & loop preservation in full search
try:
    assert res.returned_options_count == 1, f"Expected 1 valid journey, got {res.returned_options_count}"
    opt = res.options[0]
    assert (opt.leg1.trip_id, opt.leg2.trip_id, opt.leg3.trip_id) == ("T1_LOOP", "T2_LOOP", "T3_OK")
    assert opt.leg1.source_sequence == 2 and opt.leg1.destination_sequence == 4
    assert opt.leg2.source_sequence == 1 and opt.leg2.destination_sequence == 2
    assert opt.leg3.source_sequence == 2 and opt.leg3.destination_sequence == 3
    assert opt.first_transfer_wait_minutes == 10.0
    assert opt.second_transfer_wait_minutes == 10.0
    record("Test 3: Loop patterns, waits (<5m/>45m), & 3-leg service masks preserved", True, "T1_LOOP(2->4) -> T2_LOOP(1->2) -> T3_OK(2->3)")
except Exception as e:
    record("Test 3: Loop patterns, waits (<5m/>45m), & 3-leg service masks preserved", False, str(e))


# Test 4: Determinism on repeated runs
try:
    res2 = search_two_transfer_routes(
        "O", "D", day=None, departure_after="07:30:00",
        min_transfer_minutes=5, max_transfer_minutes=45, limit=5,
        topology=topo, conn_factory=sf,
    )
    assert res2 == res
    record("Test 4: Deterministic results across repeated runs", True, "Identical result objects")
except Exception as e:
    record("Test 4: Deterministic results across repeated runs", False, str(e))


print("\n" + "=" * 70)
print(f"STAGE 2 OCCURRENCE PRUNING TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
