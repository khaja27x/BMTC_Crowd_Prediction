"""Focused verification suite for Phase 4, Step 4C-5 Stage 3: Round 2B Ordering-Only."""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.topology import PatternMeta, StopInfo, TopologyCache
from backend.two_transfer import (
    TwoTransferConfig,
    _SearchBudget,
    _TripBoardRow,
    _fetch_r2_target_times_batched,
)
from types import MappingProxyType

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


# Build minimal topology & in-memory DB with stop_times for 4 trips:
# - T_Z_R0_EARLY (trip_id="Z_EARLY"): rank=0, board_dep=28800 (08:00)
# - T_B_R0_LATE  (trip_id="B_LATE"):  rank=0, board_dep=29400 (08:10)
# - T_A_R1_EARLY (trip_id="A_RANK1"): rank=1, board_dep=28200 (07:50) -> alphabetically FIRST, but rank=1!
# - T_C_R0_TIE   (trip_id="C_TIE"):   rank=0, board_dep=28800 (08:00) -> same rank & dep as Z_EARLY, C < Z!
topo = TopologyCache(
    stop_to_patterns=MappingProxyType({}),
    pattern_stops=MappingProxyType({
        "P2_R0": (("X1", 1), ("X2_A", 2), ("X2_B", 3)),
        "P2_R1": (("X1", 1), ("X2_A", 2)),
    }),
    pattern_meta=MappingProxyType({}),
    stop_meta=MappingProxyType({}),
    service_masks=MappingProxyType({}),
    load_duration_ms=0.0,
)
x2_to_p3 = {"X2_A": [("P3", 1, 2)], "X2_B": [("P3", 1, 2)]}
p2_rank_map = {("P2_R0", 1): 0, ("P2_R1", 1): 1}

r2_trips = [
    _TripBoardRow("P2_R1", 1, "A_RANK1", "S1", None, 28200, "07:50:00"),
    _TripBoardRow("P2_R0", 1, "Z_EARLY", "S1", None, 28800, "08:00:00"),
    _TripBoardRow("P2_R0", 1, "C_TIE",   "S1", None, 28800, "08:00:00"),
    _TripBoardRow("P2_R0", 1, "B_LATE",  "S1", None, 29400, "08:10:00"),
]

conn = sqlite3.connect(":memory:")
conn.row_factory = sqlite3.Row
conn.execute(
    "CREATE TABLE stop_times (trip_id TEXT, stop_sequence INTEGER, arrival_seconds INTEGER, arrival_time_text TEXT, PRIMARY KEY (trip_id, stop_sequence))"
)
conn.executemany(
    "INSERT INTO stop_times VALUES (?, ?, ?, ?)",
    [
        ("A_RANK1", 2, 29000, "08:03:20"),
        ("Z_EARLY", 2, 29100, "08:05:00"),
        ("Z_EARLY", 3, 29200, "08:06:40"),
        ("C_TIE",   2, 29100, "08:05:00"),
        ("C_TIE",   3, 29200, "08:06:40"),
        ("B_LATE",  2, 29700, "08:15:00"),
        ("B_LATE",  3, 29800, "08:16:40"),
    ],
)
conn.commit()


class RecordingConn:
    def __init__(self, inner):
        self._inner = inner
        self.batches = []

    def cursor(self):
        parent = self

        class Cur:
            def __init__(self, c):
                self._c = c

            def execute(self, sql, params=()):
                # params = [t0, s0, t1, s1, ..., limit]
                pairs = [(params[i], params[i + 1]) for i in range(0, len(params) - 1, 2)]
                parent.batches.append(pairs)
                return self._c.execute(sql, params)

            def fetchall(self):
                return self._c.fetchall()

        return Cur(self._inner.cursor())


# Test 1: Exact priority + deterministic tie-breaking order across all 7 target pairs
try:
    rec_conn = RecordingConn(conn)
    cfg = TwoTransferConfig(batch_size_trips=2)
    budget = _SearchBudget(cfg)
    arrs = _fetch_r2_target_times_batched(
        rec_conn, r2_trips, "ORIG", x2_to_p3, topo, budget, p2_rank_map=p2_rank_map
    )
    flattened = [pair for b in rec_conn.batches for pair in b]
    expected_order = [
        ("C_TIE", 2),
        ("C_TIE", 3),
        ("Z_EARLY", 2),
        ("Z_EARLY", 3),
        ("B_LATE", 2),
        ("B_LATE", 3),
        ("A_RANK1", 2),
    ]
    assert flattened == expected_order, f"Expected {expected_order}, got {flattened}"
    assert len(arrs) == 7, f"Expected all 7 pairs fetched when uncapped, got {len(arrs)}"
    record("Test 1: Exact priority & deterministic tie-break order", True, f"order={flattened}")
except Exception as e:
    record("Test 1: Exact priority & deterministic tie-break order", False, str(e))


# Test 2: Under round2_batch_cap, top-priority (p2_rank=0, earliest dep) pairs are fetched first
try:
    rec_conn2 = RecordingConn(conn)
    cfg_cap = TwoTransferConfig(batch_size_trips=2, max_batches_round_2=1)
    budget2 = _SearchBudget(cfg_cap)
    arrs2 = _fetch_r2_target_times_batched(
        rec_conn2, r2_trips, "ORIG", x2_to_p3, topo, budget2, p2_rank_map=p2_rank_map
    )
    assert list(arrs2.keys()) == [("C_TIE", 2), ("C_TIE", 3)], f"Unexpected capped pairs: {list(arrs2.keys())}"
    assert budget2.truncated and "round2_batch_cap" in budget2.reasons
    record("Test 2: Capped Round 2B fetches highest-priority pairs first", True, f"fetched={list(arrs2.keys())}")
except Exception as e:
    record("Test 2: Capped Round 2B fetches highest-priority pairs first", False, str(e))


print("\n" + "=" * 70)
print(f"STAGE 3 ROUND 2B ORDERING TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
