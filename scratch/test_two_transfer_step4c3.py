"""Focused verification suite for Phase 4, Step 4C-3: Two-Transfer API Integration."""

import os
import sys
import time
from unittest.mock import patch
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.main import app
from backend.routes import get_two_transfer_routes, parse_gtfs_time_to_seconds
from backend.topology import get_topology_cache
from backend.two_transfer import TwoTransferSearchResult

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


print("=== PART 1: HTTP & OPENAPI VALIDATION TESTS ===")

# H1: Same origin / destination -> 400
try:
    get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="3GQJEct5", day="monday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=5)
    record("H1: Same origin/destination -> 400", False, "Did not raise HTTPException")
except HTTPException as exc:
    ok = exc.status_code == 400
    record("H1: Same origin/destination -> 400", ok, f"HTTP {exc.status_code}: {exc.detail}")

# H2: Unknown origin -> 404
try:
    get_two_transfer_routes(from_stop_id="UNKNOWN_ORIG_XYZ", to_stop_id="7NXqKVZS", day="monday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=5)
    record("H2: Unknown origin -> 404", False, "Did not raise HTTPException")
except HTTPException as exc:
    ok = exc.status_code == 404
    record("H2: Unknown origin -> 404", ok, f"HTTP {exc.status_code}: {exc.detail}")

# H3: Unknown destination -> 404
try:
    get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="UNKNOWN_DEST_XYZ", day="monday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=5)
    record("H3: Unknown destination -> 404", False, "Did not raise HTTPException")
except HTTPException as exc:
    ok = exc.status_code == 404
    record("H3: Unknown destination -> 404", ok, f"HTTP {exc.status_code}: {exc.detail}")

# H4: Invalid day -> 422
try:
    get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", day="funday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=5)
    record("H4: Invalid day -> 422", False, "Did not raise HTTPException")
except HTTPException as exc:
    ok = exc.status_code == 422
    record("H4: Invalid day -> 422", ok, f"HTTP {exc.status_code}: {exc.detail}")

# H5: Invalid departure time -> 422
try:
    get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", day="monday", departure_after="25:99:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=5)
    record("H5: Invalid departure time -> 422", False, "Did not raise HTTPException")
except HTTPException as exc:
    ok = exc.status_code == 422
    record("H5: Invalid departure time -> 422", ok, f"HTTP {exc.status_code}: {exc.detail}")

# H6: Invalid transfer range -> 422
try:
    get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", day="monday", departure_after="07:00", min_transfer_minutes=45, max_transfer_minutes=15, limit=5)
    record("H6: Invalid transfer range -> 422", False, "Did not raise HTTPException")
except HTTPException as exc:
    ok = exc.status_code == 422
    record("H6: Invalid transfer range -> 422", ok, f"HTTP {exc.status_code}: {exc.detail}")

# H7: Invalid limit -> 422
try:
    get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", day="monday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=15)
    record("H7: Invalid limit -> 422", False, "Did not raise HTTPException")
except HTTPException as exc:
    ok = exc.status_code == 422
    record("H7: Invalid limit -> 422", ok, f"HTTP {exc.status_code}: {exc.detail}")

# H8: Timeout behavior (mocked engine: 504 on 0 options, 200 on partial options)
try:
    with patch("backend.routes.search_two_transfer_routes", side_effect=HTTPException(status_code=504, detail="Timeout")):
        got_504 = False
        try:
            get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", day="monday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=5)
        except HTTPException as exc:
            got_504 = exc.status_code == 504
        assert got_504, "Expected 504 propagation"

    topo = get_topology_cache()
    partial_mock = TwoTransferSearchResult(
        from_stop={"stop_id": "3GQJEct5", "stop_name": "Banashankari Bus Station", "stop_lat": 12.91, "stop_lon": 77.57},
        to_stop={"stop_id": "7NXqKVZS", "stop_name": "ITPL", "stop_lat": 12.98, "stop_lon": 77.72},
        returned_options_count=0,
        total_matched_before_limit=None,
        total_count_is_exact=False,
        search_completed=False,
        search_truncated=True,
        truncation_reasons=["execution_timeout"],
        search_horizon_minutes=180,
        filter_day="monday",
        filter_departure_after="07:00",
        min_transfer_minutes=5,
        max_transfer_minutes=45,
        options=[],
    )
    with patch("backend.routes.search_two_transfer_routes", return_value=partial_mock):
        res_partial = get_two_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", day="monday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=5)
        assert res_partial.search_completed is False
        assert res_partial.search_truncated is True
        assert res_partial.total_count_is_exact is False
        assert res_partial.total_matched_before_limit is None
    record("H8: Timeout behavior (504 empty / 200 partial)", True, "504 propagated and incomplete partial metadata preserved")
except Exception as e:
    record("H8: Timeout behavior (504 empty / 200 partial)", False, str(e))

# H9: Valid request with zero results -> 200 and correct completeness fields
try:
    res_zero = get_two_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        departure_after="23:55:00",
        min_transfer_minutes=5,
        max_transfer_minutes=45,
        limit=5,
    )
    assert res_zero.returned_options_count == 0
    assert res_zero.options == []
    if res_zero.search_truncated:
        assert res_zero.total_count_is_exact is False
        assert res_zero.total_matched_before_limit is None
    else:
        assert res_zero.total_count_is_exact is True
        assert res_zero.total_matched_before_limit == 0
    record(
        "H9: Valid request with zero results -> 200",
        True,
        f"returned=0, completed={res_zero.search_completed}, truncated={res_zero.search_truncated}, exact={res_zero.total_count_is_exact}",
    )
except Exception as e:
    record("H9: Valid request with zero results -> 200", False, str(e))

# H10: OpenAPI endpoint registration and parameter schema
try:
    schema = app.openapi()
    paths = schema["paths"]
    assert "/api/routes/two-transfer" in paths, "Missing /api/routes/two-transfer in OpenAPI"
    assert "/api/routes/direct" in paths and "/api/routes/transfer" in paths
    op = paths["/api/routes/two-transfer"]["get"]
    params = {p["name"]: p for p in op["parameters"]}
    expected_params = {
        "from_stop_id",
        "to_stop_id",
        "day",
        "departure_after",
        "min_transfer_minutes",
        "max_transfer_minutes",
        "limit",
    }
    assert expected_params.issubset(params.keys()), f"Missing params: {expected_params - params.keys()}"
    assert params["min_transfer_minutes"]["schema"]["minimum"] == 1
    assert params["min_transfer_minutes"]["schema"]["maximum"] == 120
    assert params["max_transfer_minutes"]["schema"]["minimum"] == 1
    assert params["max_transfer_minutes"]["schema"]["maximum"] == 240
    assert params["limit"]["schema"]["minimum"] == 1
    assert params["limit"]["schema"]["maximum"] == 10
    record("H10: OpenAPI endpoint registration & parameter schema", True, "Registered with all 7 validated parameters")
except Exception as e:
    record("H10: OpenAPI endpoint registration & parameter schema", False, str(e))


print("\n=== PART 2: REAL-DATA 6-CORRIDOR VALIDATION MATRIX ===")

corridors = [
    ("R1", "Banashankari -> ITPL", "3GQJEct5", "7NXqKVZS", "monday", "07:00"),
    ("R2", "Majestic -> Whitefield", "5zunAhWl", "Bv2Ha4s7", "monday", "08:00"),
    ("R3", "KR Market -> Shivajinagara", "Afqg410p", "6fsNmFMo", "monday", "09:00"),
    ("R4", "Hebbala -> Central Silk Board", "qsp7MFZk", "lBIC04me", "monday", "08:00"),
    ("R5", "Kengeri Bus Stand -> Marathahalli Bridge", "b9aUrVBW", "4RS7uUdv", "monday", "08:00"),
    ("R6", "Seethakempanahalli Cross -> Nanjapura", "9jCQoewh", "FyLRT3WT", "monday", "07:00"),
]

topo = get_topology_cache()
r1_first_triples = None

for cid, cname, orig, dest, day_val, dep_val in corridors:
    try:
        t0 = time.perf_counter()
        res = get_two_transfer_routes(
            from_stop_id=orig,
            to_stop_id=dest,
            day=day_val,
            departure_after=dep_val,
            min_transfer_minutes=5,
            max_transfer_minutes=45,
            limit=5,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        if res.search_truncated:
            assert res.total_count_is_exact is False
            assert res.total_matched_before_limit is None
        else:
            assert res.total_count_is_exact is True
            assert res.total_matched_before_limit is not None

        for opt in res.options:
            assert opt.leg1.source_sequence < opt.leg1.destination_sequence
            assert opt.leg2.source_sequence < opt.leg2.destination_sequence
            assert opt.leg3.source_sequence < opt.leg3.destination_sequence
            assert 5.0 <= opt.first_transfer_wait_minutes <= 45.0
            assert 5.0 <= opt.second_transfer_wait_minutes <= 45.0

            d1 = parse_gtfs_time_to_seconds(opt.leg1.raw_departure_time)
            a1 = parse_gtfs_time_to_seconds(opt.leg1.raw_arrival_time)
            d2 = parse_gtfs_time_to_seconds(opt.leg2.raw_departure_time)
            a2 = parse_gtfs_time_to_seconds(opt.leg2.raw_arrival_time)
            d3 = parse_gtfs_time_to_seconds(opt.leg3.raw_departure_time)
            a3 = parse_gtfs_time_to_seconds(opt.leg3.raw_arrival_time)
            assert d1 <= a1 < d2 <= a2 < d3 <= a3, "Non-monotonic journey timestamps"

            assert (topo.service_masks[opt.leg1.service_id] & 1) != 0
            assert (topo.service_masks[opt.leg2.service_id] & 1) != 0
            assert (topo.service_masks[opt.leg3.service_id] & 1) != 0

        if cid == "R1":
            r1_first_triples = [(o.leg1.trip_id, o.leg2.trip_id, o.leg3.trip_id) for o in res.options]

        detail = (
            f"status=200, returned={res.returned_options_count}, time={elapsed_ms}ms, "
            f"completed={res.search_completed}, truncated={res.search_truncated}, "
            f"exact={res.total_count_is_exact}, reasons={res.truncation_reasons}"
        )
        record(f"{cid}: {cname}", True, detail)
    except Exception as e:
        record(f"{cid}: {cname}", False, str(e))

# Determinism check on R1
try:
    res_r1_repeat = get_two_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        departure_after="07:00",
        min_transfer_minutes=5,
        max_transfer_minutes=45,
        limit=5,
    )
    r1_repeat_triples = [(o.leg1.trip_id, o.leg2.trip_id, o.leg3.trip_id) for o in res_r1_repeat.options]
    assert r1_first_triples == r1_repeat_triples, "Determinism failed on repeated R1 query"
    record("Determinism check (R1 repeated)", True, f"Identical {len(r1_repeat_triples)} trip triples")
except Exception as e:
    record("Determinism check (R1 repeated)", False, str(e))


print("\n" + "=" * 70)
print(f"STEP 4C-3 INTEGRATION TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
