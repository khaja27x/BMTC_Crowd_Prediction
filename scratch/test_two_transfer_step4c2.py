"""Focused verification test suite for Phase 4, Step 4C-2: Two-Transfer Engine Core."""

from contextlib import contextmanager
import os
import py_compile
import sqlite3
import sys
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.database import get_db_connection
from backend.topology import _load_topology_cache, get_topology_cache
from backend.two_transfer import (
    TwoTransferConfig,
    TwoTransferSearchResult,
    _Round1Label,
    _insert_label_pruned,
    build_backward_reach,
    search_two_transfer_routes,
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


def create_synthetic_db() -> sqlite3.Connection:
    """Create an in-memory GTFS SQLite database for deterministic edge-case testing."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE stops (
            stop_id TEXT PRIMARY KEY,
            stop_name TEXT NOT NULL,
            stop_lat REAL NOT NULL,
            stop_lon REAL NOT NULL
        );
        CREATE TABLE routes (
            route_id TEXT PRIMARY KEY,
            route_short_name TEXT NOT NULL,
            route_long_name TEXT
        );
        CREATE TABLE trip_patterns (
            pattern_id TEXT PRIMARY KEY,
            route_id TEXT NOT NULL,
            direction_id INTEGER NOT NULL,
            origin_stop_id TEXT NOT NULL,
            destination_stop_id TEXT NOT NULL,
            stop_count INTEGER NOT NULL
        );
        CREATE TABLE pattern_stops (
            pattern_id TEXT NOT NULL,
            stop_id TEXT NOT NULL,
            stop_sequence INTEGER NOT NULL,
            PRIMARY KEY (pattern_id, stop_sequence)
        );
        CREATE TABLE calendar (
            service_id TEXT PRIMARY KEY,
            monday INTEGER NOT NULL,
            tuesday INTEGER NOT NULL,
            wednesday INTEGER NOT NULL,
            thursday INTEGER NOT NULL,
            friday INTEGER NOT NULL,
            saturday INTEGER NOT NULL,
            sunday INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL
        );
        CREATE TABLE trips (
            trip_id TEXT PRIMARY KEY,
            route_id TEXT NOT NULL,
            service_id TEXT NOT NULL,
            direction_id INTEGER NOT NULL,
            shape_id TEXT,
            trip_headsign TEXT,
            pattern_id TEXT NOT NULL
        );
        CREATE TABLE stop_times (
            trip_id TEXT NOT NULL,
            stop_id TEXT NOT NULL,
            stop_sequence INTEGER NOT NULL,
            arrival_seconds INTEGER NOT NULL,
            departure_seconds INTEGER NOT NULL,
            arrival_time_text TEXT NOT NULL,
            departure_time_text TEXT NOT NULL,
            PRIMARY KEY (trip_id, stop_sequence)
        );
        """
    )

    # Stops: O -> X1 -> X2 -> D (plus loop stop D visited twice in P3_LOOP, and X1_ALT)
    cur.executemany(
        "INSERT INTO stops VALUES (?, ?, ?, ?)",
        [
            ("O", "Origin", 12.90, 77.50),
            ("X1", "Hub 1", 12.92, 77.55),
            ("X1B", "Hub 1B", 12.93, 77.56),
            ("X2", "Hub 2", 12.95, 77.60),
            ("D", "Destination", 12.98, 77.70),
        ],
    )
    cur.executemany(
        "INSERT INTO routes VALUES (?, ?, ?)",
        [
            ("R1", "101", "O-X1"),
            ("R2", "202", "X1-X2"),
            ("R3", "303", "X2-D"),
        ],
    )
    cur.executemany(
        "INSERT INTO trip_patterns VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("P1", "R1", 0, "O", "X1B", 3),
            ("P2", "R2", 0, "X1", "X2", 3),
            ("P3", "R3", 0, "X2", "D", 4),  # Loop pattern visiting D at seq 2 and seq 4!
        ],
    )
    cur.executemany(
        "INSERT INTO pattern_stops VALUES (?, ?, ?)",
        [
            ("P1", "O", 1),
            ("P1", "X1", 2),
            ("P1", "X1B", 3),
            ("P2", "X1", 1),
            ("P2", "X1B", 2),
            ("P2", "X2", 3),
            ("P3", "D", 1),   # D at seq 1 (first_seq) - cannot be reached as destination with x2 < dest
            ("P3", "X2", 2),
            ("P3", "D", 3),   # D at seq 3 (valid dest for X2 at seq 2)
        ],
    )
    cur.executemany(
        "INSERT INTO calendar VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("S_MON_TUE", 1, 1, 0, 0, 0, 0, 0, "20260101", "20261231"),
            ("S_TUE_WED", 0, 1, 1, 0, 0, 0, 0, "20260101", "20261231"),
            ("S_MON_WED", 1, 0, 1, 0, 0, 0, 0, "20260101", "20261231"),
            ("S_TUE_FRI", 0, 1, 0, 0, 1, 0, 0, "20260101", "20261231"),
            ("S_DAILY",   1, 1, 1, 1, 1, 1, 1, "20260101", "20261231"),
        ],
    )
    conn.commit()
    return conn


# Test 1: Compilation
try:
    py_compile.compile("backend/two_transfer.py", doraise=True)
    record("Test 1: Compile backend/two_transfer.py", True, "Compiled cleanly")
except Exception as e:
    record("Test 1: Compile backend/two_transfer.py", False, str(e))


# Test 2: Backward reachability & loop pattern sequence order
try:
    syn_conn = create_synthetic_db()

    @contextmanager
    def syn_factory():
        yield syn_conn

    syn_topo = _load_topology_cache(syn_factory)
    x2_to_p3 = build_backward_reach("O", "D", syn_topo)
    assert "X2" in x2_to_p3, "X2 missing from backward reach"
    # P3 has D at seq 1 and seq 3; X2 is at seq 2 -> only (P3, 2, 3) is valid (2 < 3, not 2 < 1)
    assert x2_to_p3["X2"] == [("P3", 2, 3)], f"Unexpected backward reach: {x2_to_p3['X2']}"
    assert "D" not in x2_to_p3 and "O" not in x2_to_p3
    record("Test 2: Backward reachability & loop pattern handling", True, f"x2_to_p3['X2']={x2_to_p3['X2']}")
except Exception as e:
    record("Test 2: Backward reachability & loop pattern handling", False, str(e))


# Test 3: Later label catches connection missed by earlier label + individual wait validation
try:
    syn_conn = create_synthetic_db()
    cur = syn_conn.cursor()
    # Trip1A arrives X1 at 08:00 (28800); Trip1B arrives X1 at 08:20 (30000)
    # Trip2 departs X1 at 09:00 (32400) -> Trip1A wait = 60m (>45m, rejected); Trip1B wait = 40m (<=45m, accepted!)
    # Trip2 arrives X2 at 09:20 (33600); Trip3 departs X2 at 09:30 (34200), arrives D at 09:50 (35400)
    cur.executemany(
        "INSERT INTO trips VALUES (?, ?, ?, ?, NULL, ?, ?)",
        [
            ("T1A", "R1", "S_DAILY", 0, "X1B", "P1"),
            ("T1B", "R1", "S_DAILY", 0, "X1B", "P1"),
            ("T2",  "R2", "S_DAILY", 0, "X2",  "P2"),
            ("T3",  "R3", "S_DAILY", 0, "D",   "P3"),
        ],
    )
    cur.executemany(
        "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("T1A", "O",   1, 27000, 27000, "07:30:00", "07:30:00"),
            ("T1A", "X1",  2, 28800, 28800, "08:00:00", "08:00:00"),
            ("T1A", "X1B", 3, 29100, 29100, "08:05:00", "08:05:00"),
            ("T1B", "O",   1, 28200, 28200, "07:50:00", "07:50:00"),
            ("T1B", "X1",  2, 30000, 30000, "08:20:00", "08:20:00"),
            ("T1B", "X1B", 3, 30300, 30300, "08:25:00", "08:25:00"),
            ("T2",  "X1",  1, 32400, 32400, "09:00:00", "09:00:00"),
            ("T2",  "X1B", 2, 32700, 32700, "09:05:00", "09:05:00"),
            ("T2",  "X2",  3, 33600, 33600, "09:20:00", "09:20:00"),
            ("T3",  "D",   1, 33000, 33000, "09:10:00", "09:10:00"),
            ("T3",  "X2",  2, 34200, 34200, "09:30:00", "09:30:00"),
            ("T3",  "D",   3, 35400, 35400, "09:50:00", "09:50:00"),
        ],
    )
    syn_conn.commit()

    @contextmanager
    def sf3():
        yield syn_conn

    st3 = _load_topology_cache(sf3)
    res3 = search_two_transfer_routes(
        "O", "D", day="monday", departure_after="07:00:00",
        min_transfer_minutes=5, max_transfer_minutes=45, limit=5,
        topology=st3, conn_factory=sf3,
    )
    assert res3.returned_options_count == 1, f"Expected 1 option (T1B->T2->T3), got {res3.returned_options_count}"
    opt = res3.options[0]
    assert opt.leg1.trip_id == "T1B", f"Expected T1B (later label), got {opt.leg1.trip_id}"
    assert opt.first_transfer_wait_minutes == 40.0
    assert opt.second_transfer_wait_minutes == 10.0
    assert res3.total_count_is_exact is True
    record("Test 3: Later label catches connection missed by earlier label", True, "T1B accepted (wait=40m), T1A rejected (wait=60m)")
except Exception as e:
    record("Test 3: Later label catches connection missed by earlier label", False, str(e))


# Test 4: Three-leg service-mask intersection (Mon/Tue + Tue/Wed + Mon/Wed -> REJECTED; + Tue/Fri -> ACCEPTED)
try:
    syn_conn = create_synthetic_db()
    cur = syn_conn.cursor()
    cur.executemany(
        "INSERT INTO trips VALUES (?, ?, ?, ?, NULL, ?, ?)",
        [
            ("T1_MT",  "R1", "S_MON_TUE", 0, "X1", "P1"),
            ("T2_TW",  "R2", "S_TUE_WED", 0, "X2", "P2"),
            ("T3_MW",  "R3", "S_MON_WED", 0, "D",  "P3"),  # No common day with T1_MT & T2_TW!
            ("T3_TF",  "R3", "S_TUE_FRI", 0, "D",  "P3"),  # Tuesday in common!
        ],
    )
    cur.executemany(
        "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("T1_MT", "O",  1, 28800, 28800, "08:00:00", "08:00:00"),
            ("T1_MT", "X1", 2, 29400, 29400, "08:10:00", "08:10:00"),
            ("T2_TW", "X1", 1, 30000, 30000, "08:20:00", "08:20:00"),
            ("T2_TW", "X2", 3, 30600, 30600, "08:30:00", "08:30:00"),
            ("T3_MW", "X2", 2, 31200, 31200, "08:40:00", "08:40:00"),
            ("T3_MW", "D",  3, 31800, 31800, "08:50:00", "08:50:00"),
            ("T3_TF", "X2", 2, 31500, 31500, "08:45:00", "08:45:00"),
            ("T3_TF", "D",  3, 32100, 32100, "08:55:00", "08:55:00"),
        ],
    )
    syn_conn.commit()

    @contextmanager
    def sf4():
        yield syn_conn

    st4 = _load_topology_cache(sf4)
    res4 = search_two_transfer_routes(
        "O", "D", day=None, departure_after="07:30:00",
        min_transfer_minutes=5, max_transfer_minutes=45, limit=5,
        topology=st4, conn_factory=sf4,
    )
    trip3_ids = [o.leg3.trip_id for o in res4.options]
    assert "T3_MW" not in trip3_ids, "Incompatible 3-leg service mask T3_MW was NOT rejected!"
    assert trip3_ids == ["T3_TF"], f"Expected ['T3_TF'], got {trip3_ids}"
    record("Test 4: Three-leg service-mask intersection", True, "T3_MW rejected (empty 3-way mask); T3_TF accepted (Tuesday)")
except Exception as e:
    record("Test 4: Three-leg service-mask intersection", False, str(e))


# Test 5: Lossless dominance vs Heuristic caps & truncation metadata
try:
    cfg_small = TwoTransferConfig(max_labels_per_bucket=1, max_labels_per_stop=2)
    labels: list[_Round1Label] = []
    # L1: dep 08:00, arr 08:30, mask 127
    l1 = _Round1Label("T1", "P1", "S1", 127, None, 1, "X1", 2, 28800, 30600, "08:00:00", "08:30:00", 1800)
    # L2: dep 07:50, arr 08:30, mask 1 (strictly dominated by L1 losslessly!)
    l2 = _Round1Label("T2", "P1", "S2", 1, None, 1, "X1", 2, 28200, 30600, "07:50:00", "08:30:00", 2400)
    # L3: dep 08:05, arr 08:32, mask 127 (same 10-min bucket as L1, different arr_sec -> heuristic bucket cap!)
    l3 = _Round1Label("T3", "P1", "S1", 127, None, 1, "X1", 2, 29100, 30720, "08:05:00", "08:32:00", 1620)

    assert _insert_label_pruned(labels, l1, cfg_small, is_round2=False) is False
    assert _insert_label_pruned(labels, l2, cfg_small, is_round2=False) is False
    assert len(labels) == 1 and labels[0].trip1_id == "T1", "Lossless dominance failed"
    trunc = _insert_label_pruned(labels, l3, cfg_small, is_round2=False)
    assert trunc is True, "Bucket cap should signal heuristic truncation"
    assert len(labels) == 1 and labels[0].trip1_id == "T3", "Better elapsed_sec label should win bucket rank"
    record("Test 5: Lossless dominance vs heuristic pruning", True, "Lossless dominance preserved; bucket cap signaled truncation")
except Exception as e:
    record("Test 5: Lossless dominance vs heuristic pruning", False, str(e))


# Test 6: Overnight GTFS times & deduplication on (trip1, trip2, trip3)
try:
    syn_conn = create_synthetic_db()
    cur = syn_conn.cursor()
    # Overnight journey starting at 24:10:00 (87000) -> 24:50:00 (89400)
    # Also P1 & P2 share X1 and X1B -> same (T1_OV, T2_OV, T3_OV) can transfer at X1 or X1B!
    cur.executemany(
        "INSERT INTO trips VALUES (?, ?, ?, ?, NULL, ?, ?)",
        [
            ("T1_OV", "R1", "S_DAILY", 0, "X1B", "P1"),
            ("T2_OV", "R2", "S_DAILY", 0, "X2",  "P2"),
            ("T3_OV", "R3", "S_DAILY", 0, "D",   "P3"),
        ],
    )
    cur.executemany(
        "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("T1_OV", "O",   1, 87000, 87000, "24:10:00", "24:10:00"),
            ("T1_OV", "X1",  2, 87600, 87600, "24:20:00", "24:20:00"),
            ("T1_OV", "X1B", 3, 87900, 87900, "24:25:00", "24:25:00"),
            ("T2_OV", "X1",  1, 87960, 87960, "24:26:00", "24:26:00"),  # wait at X1 = 6m
            ("T2_OV", "X1B", 2, 88260, 88260, "24:31:00", "24:31:00"),  # wait at X1B = 6m
            ("T2_OV", "X2",  3, 88500, 88500, "24:35:00", "24:35:00"),
            ("T3_OV", "X2",  2, 88800, 88800, "24:40:00", "24:40:00"),
            ("T3_OV", "D",   3, 89400, 89400, "24:50:00", "24:50:00"),
        ],
    )
    syn_conn.commit()

    @contextmanager
    def sf6():
        yield syn_conn

    st6 = _load_topology_cache(sf6)
    res6 = search_two_transfer_routes(
        "O", "D", day="monday", departure_after="24:00:00",
        min_transfer_minutes=5, max_transfer_minutes=45, limit=5,
        topology=st6, conn_factory=sf6,
    )
    assert res6.returned_options_count == 1, f"Expected deduplicated 1 option, got {res6.returned_options_count}"
    o6 = res6.options[0]
    assert o6.leg1.raw_departure_time == "24:10:00"
    assert o6.leg1.normalized_departure_time == "00:10:00"
    assert o6.leg1.departure_day_offset == 1
    assert o6.total_journey_minutes == 40.0
    record("Test 6: Overnight GTFS times & trip-triple deduplication", True, "24:10->24:50 preserved (offset=1), deduped to 1 option")
except Exception as e:
    record("Test 6: Overnight GTFS times & trip-triple deduplication", False, str(e))


# Test 7: Global schedule row cap & completion/truncation semantics
try:
    cfg_cap = TwoTransferConfig(max_total_schedule_rows=2, max_schedule_rows_per_batch=2)
    res7 = search_two_transfer_routes(
        "O", "D", day="monday", departure_after="24:00:00",
        topology=st6, conn_factory=sf6, config=cfg_cap,
    )
    assert res7.search_completed is True
    assert res7.search_truncated is True
    assert res7.total_count_is_exact is False
    assert res7.total_matched_before_limit is None
    assert "global_schedule_row_cap_reached" in res7.truncation_reasons or "schedule_row_cap_reached" in res7.truncation_reasons
    record("Test 7: Schedule-row caps & response completeness semantics", True, f"Reasons={res7.truncation_reasons}, total_exact={res7.total_count_is_exact}")
except Exception as e:
    record("Test 7: Schedule-row caps & response completeness semantics", False, str(e))


# Test 8: Timeout / interruption & progress handler cleanup + non-timeout error isolation
try:
    # 8a: Timeout raises 504 when 0 journeys evaluated and cleans up progress handler
    progress_calls = []

    class TrackedConn:
        def __init__(self, inner):
            self._inner = inner

        def cursor(self):
            return self._inner.cursor()

        def set_progress_handler(self, handler, n):
            progress_calls.append((handler is not None, n))
            return self._inner.set_progress_handler(handler, n)

    @contextmanager
    def tracked_sf():
        yield TrackedConn(syn_conn)

    cfg_timeout = TwoTransferConfig(soft_time_budget_ms=0.0, hard_timeout_ms=0.0)
    got_504 = False
    try:
        search_two_transfer_routes(
            "O", "D", day="monday", departure_after="24:00:00",
            topology=st6, conn_factory=tracked_sf, config=cfg_timeout,
        )
    except HTTPException as exc:
        got_504 = exc.status_code == 504
    assert got_504, "Expected HTTP 504 on timeout"
    assert progress_calls[0][0] is True and progress_calls[-1] == (False, 0), (
        f"Progress handler not cleaned up properly: {progress_calls}"
    )

    # 8b: Unrelated SQLite error must raise HTTP 500, NOT 504
    broken_conn = sqlite3.connect(":memory:")
    broken_conn.row_factory = sqlite3.Row

    @contextmanager
    def broken_sf():
        yield broken_conn

    got_500 = False
    try:
        search_two_transfer_routes(
            "O", "D", day="monday", departure_after="24:00:00",
            topology=st6, conn_factory=broken_sf,
        )
    except HTTPException as exc:
        got_500 = exc.status_code == 500
    assert got_500, "Unrelated sqlite3.OperationalError was misclassified instead of HTTP 500"
    record("Test 8: Timeout handling, progress handler cleanup, & SQL error isolation", True, "504 on timeout, cleanup verified, 500 on unrelated SQL error")
except Exception as e:
    record("Test 8: Timeout handling, progress handler cleanup, & SQL error isolation", False, str(e))


# Test 9: Real BMTC database focused read-only search (Banashankari -> ITPL)
try:
    real_topo = get_topology_cache()
    res_real = search_two_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        departure_after="07:00:00",
        min_transfer_minutes=5,
        max_transfer_minutes=30,
        limit=5,
        topology=real_topo,
        conn_factory=get_db_connection,
    )
    assert isinstance(res_real, TwoTransferSearchResult)
    assert res_real.from_stop.stop_id == "3GQJEct5"
    assert res_real.to_stop.stop_id == "7NXqKVZS"
    assert res_real.returned_options_count <= 5
    if res_real.options:
        o = res_real.options[0]
        assert o.leg1.source_sequence < o.leg1.destination_sequence
        assert o.leg2.source_sequence < o.leg2.destination_sequence
        assert o.leg3.source_sequence < o.leg3.destination_sequence
        assert 5.0 <= o.first_transfer_wait_minutes <= 30.0
        assert 5.0 <= o.second_transfer_wait_minutes <= 30.0
    record(
        "Test 9: Real BMTC DB read-only two-transfer search (Banashankari -> ITPL)",
        True,
        f"returned={res_real.returned_options_count}, completed={res_real.search_completed}, truncated={res_real.search_truncated}, reasons={res_real.truncation_reasons}",
    )
except Exception as e:
    record("Test 9: Real BMTC DB read-only two-transfer search (Banashankari -> ITPL)", False, str(e))


# Test 10: Round 3 batch reservation cannot be consumed by Rounds 1-2
try:
    # With batch_size_candidates=1, Round 1 uses 2 batches (1 R1A + 1 R1B), Round 2 uses 3 batches
    # (2 R2A + 1 R2B, hitting round2_batch_cap if more R2B needed), and Round 3 STILL gets its reserved batch!
    cfg_r3_res = TwoTransferConfig(
        batch_size_candidates=1,
        max_batches_round_1=2,
        max_batches_round_2=3,
        max_batches_round_3=1,
    )
    res10 = search_two_transfer_routes(
        "O", "D", day="monday", departure_after="24:00:00",
        topology=st6, conn_factory=sf6, config=cfg_r3_res,
    )
    assert res10.returned_options_count == 1, f"Round 3 was starved! Expected 1 option, got {res10.returned_options_count}"
    assert res10.search_completed is True
    record("Test 10: Round 3 batch reservation protected from Rounds 1-2", True, f"Returned {res10.returned_options_count} option despite tight R1/R2 caps")
except Exception as e:
    record("Test 10: Round 3 batch reservation protected from Rounds 1-2", False, str(e))


# Test 11: Round 2A pre-filtering drops invalid wait/service trips before Round 2B target fetch
try:
    syn_conn11 = create_synthetic_db()
    cur11 = syn_conn11.cursor()
    cur11.executemany(
        "INSERT INTO trips VALUES (?, ?, ?, ?, NULL, ?, ?)",
        [
            ("T1_OK",      "R1", "S_MON_TUE", 0, "X1", "P1"),
            ("T2_OK",      "R2", "S_TUE_WED", 0, "X2", "P2"),  # wait=10m, Tuesday common
            ("T2_BADWAIT", "R2", "S_DAILY",   0, "X2", "P2"),  # wait=60m > 45m -> must be pre-filtered!
            ("T2_BADDAY",  "R2", "S_MON_WED", 0, "X2", "P2"),  #wait=15m, wait ok, wait wait - S_MON_TUE & S_MON_WED share Mon! Use S_TUE_FRI vs S_MON_WED!
            ("T3_OK",      "R3", "S_TUE_FRI", 0, "D",  "P3"),
        ],
    )
    # Fix T2_BADDAY to S_TUE_FRI while T1_OK is S_MON_WED ->Wait: S_MON_TUE & S_TUE_FRI share Tue!
    # Let's make T1_OK = S_MON_WED, T2_OK = S_TUE_WED (share Wed), T2_BADDAY = S_TUE_FRI (Mon/Wed & Tue/Fri -> 0!)
    cur11.execute("UPDATE trips SET service_id='S_MON_WED' WHERE trip_id='T1_OK'")
    cur11.execute("UPDATE trips SET service_id='S_TUE_FRI' WHERE trip_id='T2_BADDAY'")
    cur11.execute("UPDATE trips SET service_id='S_TUE_WED' WHERE trip_id='T3_OK'")
    cur11.executemany(
        "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("T1_OK",      "O",  1, 28800, 28800, "08:00:00", "08:00:00"),
            ("T1_OK",      "X1", 2, 29400, 29400, "08:10:00", "08:10:00"),
            ("T2_OK",      "X1", 1, 30000, 30000, "08:20:00", "08:20:00"),
            ("T2_OK",      "X2", 3, 30600, 30600, "08:30:00", "08:30:00"),
            ("T2_BADWAIT", "X1", 1, 33000, 33000, "09:10:00", "09:10:00"),
            ("T2_BADWAIT", "X2", 3, 33600, 33600, "09:20:00", "09:20:00"),
            ("T2_BADDAY",  "X1", 1, 30300, 30300, "08:25:00", "08:25:00"),
            ("T2_BADDAY",  "X2", 3, 30900, 30900, "08:35:00", "08:35:00"),
            ("T3_OK",      "X2", 2, 31200, 31200, "08:40:00", "08:40:00"),
            ("T3_OK",      "D",  3, 31800, 31800, "08:50:00", "08:50:00"),
        ],
    )
    syn_conn11.commit()

    r2b_queried_params = []

    class R2BAuditCursor:
        def __init__(self, inner):
            self._inner = inner

        def execute(self, sql, params=()):
            if "WITH targets(" in sql:
                r2b_queried_params.extend(params)
            return self._inner.execute(sql, params)

        def fetchall(self):
            return self._inner.fetchall()

    class R2BAuditConn:
        def __init__(self, inner):
            self._inner = inner

        def cursor(self):
            return R2BAuditCursor(self._inner.cursor())

        def set_progress_handler(self, h, n):
            return self._inner.set_progress_handler(h, n)

    @contextmanager
    def sf11():
        yield R2BAuditConn(syn_conn11)

    st11 = _load_topology_cache(sf11)
    res11 = search_two_transfer_routes(
        "O", "D", day=None, departure_after="07:30:00",
        min_transfer_minutes=5, max_transfer_minutes=45, limit=5,
        topology=st11, conn_factory=sf11,
    )
    assert res11.returned_options_count == 1 and res11.options[0].leg2.trip_id == "T2_OK"
    assert "T2_OK" in r2b_queried_params
    assert "T2_BADWAIT" not in r2b_queried_params, "T2_BADWAIT was not pre-filtered before R2B!"
    assert "T2_BADDAY" not in r2b_queried_params, "T2_BADDAY was not pre-filtered before R2B!"
    record("Test 11: Round 2A pre-filtering before Round 2B fetch", True, "T2_BADWAIT and T2_BADDAY excluded from Round 2B SQL")
except Exception as e:
    record("Test 11: Round 2A pre-filtering before Round 2B fetch", False, str(e))


# Test 12: Destination-oriented ordering is deterministic
try:
    res12a = search_two_transfer_routes(
        "3GQJEct5", "7NXqKVZS", day="monday", departure_after="07:00:00",
        min_transfer_minutes=5, max_transfer_minutes=30, limit=5,
        topology=real_topo, conn_factory=get_db_connection,
    )
    res12b = search_two_transfer_routes(
        "3GQJEct5", "7NXqKVZS", day="monday", departure_after="07:00:00",
        min_transfer_minutes=5, max_transfer_minutes=30, limit=5,
        topology=real_topo, conn_factory=get_db_connection,
    )
    triples_a = [(o.leg1.trip_id, o.leg2.trip_id, o.leg3.trip_id) for o in res12a.options]
    triples_b = [(o.leg1.trip_id, o.leg2.trip_id, o.leg3.trip_id) for o in res12b.options]
    assert triples_a == triples_b, "Repeated runs produced non-deterministic ordering!"
    assert res12a.truncation_reasons == res12b.truncation_reasons
    record("Test 12: Deterministic destination-oriented ordering", True, f"Repeated runs identical ({len(triples_a)} options)")
except Exception as e:
    record("Test 12: Deterministic destination-oriented ordering", False, str(e))


# Test 13: Per-round batch exhaustion truncation flags remain accurate
try:
    cfg_r1_cap = TwoTransferConfig(max_batches_round_1=1)
    res13 = search_two_transfer_routes(
        "O", "D", day="monday", departure_after="24:00:00",
        topology=st6, conn_factory=sf6, config=cfg_r1_cap,
    )
    assert res13.search_truncated is True
    assert "round1_batch_cap" in res13.truncation_reasons
    assert res13.total_count_is_exact is False and res13.total_matched_before_limit is None
    record("Test 13: Per-round batch exhaustion flags accurate", True, f"Reasons={res13.truncation_reasons}")
except Exception as e:
    record("Test 13: Per-round batch exhaustion flags accurate", False, str(e))


print("\n" + "=" * 70)
print(f"STEP 4C-2 ENGINE CORE TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
