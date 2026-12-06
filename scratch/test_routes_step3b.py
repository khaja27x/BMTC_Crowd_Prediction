"""Step 3B Automated Verification Test Suite for One-Transfer BMTC Route Search.

Executes all 18 test cases specified in the Phase 4 Step 3B objective.
"""

import sys
import os
import sqlite3
from fastapi import HTTPException

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.routes import (
    get_transfer_routes,
    get_direct_routes,
    parse_gtfs_time_to_seconds,
    format_seconds_to_gtfs_time,
    TransferRouteResponse,
    DirectRouteResponse,
)
from backend.database import get_db_connection, get_db_file_size

passed_count = 0
failed_count = 0
test_results = []


def record_result(name: str, passed: bool, details: str = ""):
    global passed_count, failed_count
    if passed:
        passed_count += 1
        status_str = "PASS"
    else:
        failed_count += 1
        status_str = "FAIL"
    test_results.append((name, status_str, details))
    print(f"[{status_str}] {name}: {details}")


# -------------------------------------------------------------
# Test 1: Banashankari -> ITPL transfer route search
# -------------------------------------------------------------
try:
    res = get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        departure_after="06:00:00",
        min_transfer_minutes=5,
        max_transfer_minutes=45,
        limit=5,
    )
    assert isinstance(res, TransferRouteResponse), "Response is not TransferRouteResponse"
    assert res.total_options > 0, f"Expected total_options > 0, got {res.total_options}"
    assert len(res.options) == 5, f"Expected 5 options, got {len(res.options)}"
    assert res.from_stop.stop_id == "3GQJEct5", f"Wrong from_stop: {res.from_stop.stop_id}"
    assert res.to_stop.stop_id == "7NXqKVZS", f"Wrong to_stop: {res.to_stop.stop_id}"

    # Verify first option details
    opt1 = res.options[0]
    assert opt1.transfer_stop.stop_id, "Missing transfer stop id"
    assert opt1.transfer_stop.stop_name, "Missing transfer stop name"
    assert opt1.transfer_wait_minutes >= 5.0, f"Wait < 5.0: {opt1.transfer_wait_minutes}"
    assert opt1.transfer_wait_minutes <= 45.0, f"Wait > 45.0: {opt1.transfer_wait_minutes}"
    assert opt1.leg1.route_short_name, "Missing leg1 route short name"
    assert opt1.leg2.route_short_name, "Missing leg2 route short name"
    assert opt1.leg1.source_sequence < opt1.leg1.destination_sequence, "Leg1 sequence inverted"
    assert opt1.leg2.source_sequence < opt1.leg2.destination_sequence, "Leg2 sequence inverted"

    expected_duration = round(opt1.leg1.duration_minutes + opt1.transfer_wait_minutes + opt1.leg2.duration_minutes, 1)
    diff = abs(opt1.total_journey_minutes - expected_duration)
    assert diff <= 0.2, f"Total journey mismatch: {opt1.total_journey_minutes} vs {expected_duration}"

    details = (
        f"Found {res.total_options} valid connections. Top 1: "
        f"{opt1.leg1.route_short_name} ({opt1.leg1.raw_departure_time}) -> "
        f"{opt1.transfer_stop.stop_name} (wait {opt1.transfer_wait_minutes}m) -> "
        f"{opt1.leg2.route_short_name} -> arr {opt1.leg2.raw_arrival_time} "
        f"(total: {opt1.total_journey_minutes}m)"
    )
    record_result("Test 1: Banashankari -> ITPL transfer search", True, details)
except Exception as e:
    record_result("Test 1: Banashankari -> ITPL transfer search", False, str(e))


# -------------------------------------------------------------
# Test 2: Majestic -> Whitefield direct corridor transfer search
# -------------------------------------------------------------
try:
    res = get_transfer_routes(
        from_stop_id="5zunAhWl",
        to_stop_id="Bv2Ha4s7",
        day="monday",
        departure_after="07:00:00",
        min_transfer_minutes=5,
        max_transfer_minutes=30,
        limit=5,
    )
    assert isinstance(res, TransferRouteResponse), "Response is not TransferRouteResponse"
    assert res.total_options > 0, f"Expected total_options > 0, got {res.total_options}"
    assert len(res.options) == 5, f"Expected 5 options, got {len(res.options)}"
    top = res.options[0]
    details = (
        f"Found {res.total_options} transfer options on direct corridor. Top: "
        f"{top.leg1.route_short_name} -> {top.transfer_stop.stop_name} (wait {top.transfer_wait_minutes}m) -> "
        f"{top.leg2.route_short_name} (journey {top.total_journey_minutes}m)"
    )
    record_result("Test 2: Direct corridor transfer search (Majestic -> Whitefield)", True, details)
except Exception as e:
    record_result("Test 2: Direct corridor transfer search (Majestic -> Whitefield)", False, str(e))


# -------------------------------------------------------------
# Test 3: Invalid origin stop ID
# -------------------------------------------------------------
try:
    get_transfer_routes(from_stop_id="INVALID_STOP_ID_XYZ", to_stop_id="7NXqKVZS")
    record_result("Test 3: Invalid origin stop rejection", False, "Failed to raise HTTPException 404")
except HTTPException as e:
    if e.status_code == 404 and "Origin stop ID" in e.detail:
        record_result("Test 3: Invalid origin stop rejection", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 3: Invalid origin stop rejection", False, f"Unexpected exception: {e.status_code} {e.detail}")
except Exception as e:
    record_result("Test 3: Invalid origin stop rejection", False, str(e))


# -------------------------------------------------------------
# Test 4: Invalid destination stop ID
# -------------------------------------------------------------
try:
    get_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="INVALID_STOP_ID_XYZ")
    record_result("Test 4: Invalid destination stop rejection", False, "Failed to raise HTTPException 404")
except HTTPException as e:
    if e.status_code == 404 and "Destination stop ID" in e.detail:
        record_result("Test 4: Invalid destination stop rejection", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 4: Invalid destination stop rejection", False, f"Unexpected exception: {e.status_code} {e.detail}")
except Exception as e:
    record_result("Test 4: Invalid destination stop rejection", False, str(e))


# -------------------------------------------------------------
# Test 5: Same origin and destination stop
# -------------------------------------------------------------
try:
    get_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="3GQJEct5")
    record_result("Test 5: Same origin and destination rejection", False, "Failed to raise HTTPException 400")
except HTTPException as e:
    if e.status_code == 400 and "same stop" in e.detail:
        record_result("Test 5: Same origin and destination rejection", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 5: Same origin and destination rejection", False, f"Unexpected exception: {e.status_code} {e.detail}")
except Exception as e:
    record_result("Test 5: Same origin and destination rejection", False, str(e))


# -------------------------------------------------------------
# Test 6: Invalid day of week
# -------------------------------------------------------------
try:
    get_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", day="funday")
    record_result("Test 6: Invalid day of week rejection", False, "Failed to raise HTTPException 422")
except HTTPException as e:
    if e.status_code == 422 and "Invalid day parameter" in e.detail:
        record_result("Test 6: Invalid day of week rejection", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 6: Invalid day of week rejection", False, f"Unexpected exception: {e.status_code} {e.detail}")
except Exception as e:
    record_result("Test 6: Invalid day of week rejection", False, str(e))


# -------------------------------------------------------------
# Test 7: Invalid departure time format
# -------------------------------------------------------------
try:
    get_transfer_routes(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", departure_after="25:99:00")
    record_result("Test 7: Invalid departure time rejection", False, "Failed to raise HTTPException 422")
except HTTPException as e:
    if e.status_code == 422 and "Invalid time format" in e.detail:
        record_result("Test 7: Invalid departure time rejection", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 7: Invalid departure time rejection", False, f"Unexpected exception: {e.status_code} {e.detail}")
except Exception as e:
    record_result("Test 7: Invalid departure time rejection", False, str(e))


# -------------------------------------------------------------
# Test 8: min_transfer_minutes > max_transfer_minutes
# -------------------------------------------------------------
try:
    get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        min_transfer_minutes=45,
        max_transfer_minutes=15,
    )
    record_result("Test 8: Min transfer > Max transfer rejection", False, "Failed to raise HTTPException 422")
except HTTPException as e:
    if e.status_code == 422 and "cannot exceed" in e.detail:
        record_result("Test 8: Min transfer > Max transfer rejection", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 8: Min transfer > Max transfer rejection", False, f"Unexpected exception: {e.status_code} {e.detail}")
except Exception as e:
    record_result("Test 8: Min transfer > Max transfer rejection", False, str(e))


# -------------------------------------------------------------
# Test 9: Minimum transfer time validation (<= 0)
# -------------------------------------------------------------
try:
    get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        min_transfer_minutes=0,
    )
    record_result("Test 9: Non-positive min transfer validation", False, "Failed to raise HTTPException 422")
except HTTPException as e:
    if e.status_code == 422:
        record_result("Test 9: Non-positive min transfer validation", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 9: Non-positive min transfer validation", False, f"Unexpected status: {e.status_code}")
except Exception as e:
    record_result("Test 9: Non-positive min transfer validation", False, str(e))


# -------------------------------------------------------------
# Test 10: Maximum transfer time validation (<= 0)
# -------------------------------------------------------------
try:
    get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        max_transfer_minutes=-5,
    )
    record_result("Test 10: Non-positive max transfer validation", False, "Failed to raise HTTPException 422")
except HTTPException as e:
    if e.status_code == 422:
        record_result("Test 10: Non-positive max transfer validation", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 10: Non-positive max transfer validation", False, f"Unexpected status: {e.status_code}")
except Exception as e:
    record_result("Test 10: Non-positive max transfer validation", False, str(e))


# -------------------------------------------------------------
# Test 11: Result limit validation (<= 0 or > 20)
# -------------------------------------------------------------
try:
    get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        limit=25,
    )
    record_result("Test 11: Out of bounds limit rejection", False, "Failed to raise HTTPException 422")
except HTTPException as e:
    if e.status_code == 422 and "limit" in e.detail:
        record_result("Test 11: Out of bounds limit rejection", True, f"HTTP {e.status_code}: {e.detail}")
    else:
        record_result("Test 11: Out of bounds limit rejection", False, f"Unexpected status: {e.status_code}")
except Exception as e:
    record_result("Test 11: Out of bounds limit rejection", False, str(e))


# -------------------------------------------------------------
# Test 12: Transfer waits below minimum rejected
# -------------------------------------------------------------
try:
    res12 = get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        min_transfer_minutes=15,
        max_transfer_minutes=45,
        limit=20,
    )
    violating = [opt for opt in res12.options if opt.transfer_wait_minutes < 15.0]
    assert len(violating) == 0, f"Found {len(violating)} options with wait < 15m"
    min_found = min(opt.transfer_wait_minutes for opt in res12.options) if res12.options else None
    record_result(
        "Test 12: Enforce min transfer wait boundary",
        True,
        f"0 options violated min=15m boundary (observed min wait: {min_found}m)",
    )
except Exception as e:
    record_result("Test 12: Enforce min transfer wait boundary", False, str(e))


# -------------------------------------------------------------
# Test 13: Transfer waits above maximum rejected
# -------------------------------------------------------------
try:
    res13 = get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        min_transfer_minutes=5,
        max_transfer_minutes=12,
        limit=20,
    )
    violating = [opt for opt in res13.options if opt.transfer_wait_minutes > 12.0]
    assert len(violating) == 0, f"Found {len(violating)} options with wait > 12m"
    max_found = max(opt.transfer_wait_minutes for opt in res13.options) if res13.options else None
    record_result(
        "Test 13: Enforce max transfer wait boundary",
        True,
        f"0 options violated max=12m boundary (observed max wait: {max_found}m)",
    )
except Exception as e:
    record_result("Test 13: Enforce max transfer wait boundary", False, str(e))


# -------------------------------------------------------------
# Test 14: Overnight GTFS times handling
# -------------------------------------------------------------
try:
    # Test time parser and formatter on >= 24h
    secs = parse_gtfs_time_to_seconds("25:45:00")
    assert secs == 25 * 3600 + 45 * 60, f"Expected 92700, got {secs}"
    raw, norm, offset = format_seconds_to_gtfs_time(secs)
    assert raw == "25:45:00", f"Expected raw '25:45:00', got {raw}"
    assert norm == "01:45:00", f"Expected norm '01:45:00', got {norm}"
    assert offset == 1, f"Expected offset 1, got {offset}"

    # Check that route search handles departure_after >= 24h cleanly
    res14 = get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        departure_after="24:00:00",
        limit=5,
    )
    record_result(
        "Test 14: Overnight GTFS times parsing and formatting",
        True,
        f"Parsed 25:45:00 -> raw={raw}, norm={norm}, offset={offset}; query with departure_after=24:00 returned total_options={res14.total_options}",
    )
except Exception as e:
    record_result("Test 14: Overnight GTFS times parsing and formatting", False, str(e))


# -------------------------------------------------------------
# Test 15: Duplicate corridor handling
# -------------------------------------------------------------
try:
    res15 = get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        limit=20,
    )
    trip_pairs = [(opt.leg1.trip_id, opt.leg2.trip_id) for opt in res15.options]
    unique_pairs = set(trip_pairs)
    assert len(trip_pairs) == len(unique_pairs), (
        f"Duplicates found in options! {len(trip_pairs)} options but only {len(unique_pairs)} unique trip pairs."
    )
    record_result(
        "Test 15: Duplicate corridor deduplication",
        True,
        f"All {len(trip_pairs)} returned options are distinct trip pairs without duplicate interchange redundancy",
    )
except Exception as e:
    record_result("Test 15: Duplicate corridor deduplication", False, str(e))


# -------------------------------------------------------------
# Test 16: Direction and stop sequence correctness
# -------------------------------------------------------------
try:
    res16 = get_transfer_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
        day="monday",
        limit=10,
    )
    for i, opt in enumerate(res16.options):
        assert opt.leg1.source_sequence < opt.leg1.destination_sequence, (
            f"Opt {i}: Leg 1 source_seq ({opt.leg1.source_sequence}) >= dest_seq ({opt.leg1.destination_sequence})"
        )
        assert opt.leg2.source_sequence < opt.leg2.destination_sequence, (
            f"Opt {i}: Leg 2 source_seq ({opt.leg2.source_sequence}) >= dest_seq ({opt.leg2.destination_sequence})"
        )
        assert opt.transfer_wait_minutes >= 0, f"Opt {i}: Negative wait {opt.transfer_wait_minutes}"
        assert opt.total_journey_minutes > opt.leg1.duration_minutes, "Total journey shorter than leg 1"
        assert opt.total_journey_minutes > opt.leg2.duration_minutes, "Total journey shorter than leg 2"

    record_result(
        "Test 16: Direction, sequence, and timing monotonicity",
        True,
        f"All {len(res16.options)} options have strictly increasing stop sequences and positive leg & wait times",
    )
except Exception as e:
    record_result("Test 16: Direction, sequence, and timing monotonicity", False, str(e))


# -------------------------------------------------------------
# Test 17: Database read-only safety
# -------------------------------------------------------------
try:
    with get_db_connection() as conn:
        cursor = conn.cursor()
        write_rejected = False
        try:
            cursor.execute("CREATE TABLE IF NOT EXISTS _test_write_violation (id INT);")
        except sqlite3.OperationalError as op_err:
            if "readonly" in str(op_err).lower() or "read-only" in str(op_err).lower():
                write_rejected = True
            else:
                raise

        assert write_rejected, "Write query was NOT rejected on read-only connection!"
        db_size = get_db_file_size()

    record_result(
        "Test 17: Database read-only safety verification",
        True,
        f"Write attempted and successfully blocked (sqlite3.OperationalError: attempt to write a readonly database). DB size: {db_size:,} bytes.",
    )
except Exception as e:
    record_result("Test 17: Database read-only safety verification", False, str(e))


# -------------------------------------------------------------
# Test 18: Existing direct endpoint regression tests
# -------------------------------------------------------------
try:
    # 18a: Direct routes Majestic -> Whitefield
    direct_res = get_direct_routes(
        from_stop_id="5zunAhWl",
        to_stop_id="Bv2Ha4s7",
        day="monday",
        trip_limit_per_route=3,
    )
    assert isinstance(direct_res, DirectRouteResponse), "direct_res is not DirectRouteResponse"
    assert direct_res.total_options > 0, "Expected direct routes on Majestic -> Whitefield"
    assert len(direct_res.options) > 0, "No direct options returned"

    # 18b: Banashankari -> ITPL should have 0 direct routes
    no_direct = get_direct_routes(
        from_stop_id="3GQJEct5",
        to_stop_id="7NXqKVZS",
    )
    assert no_direct.total_options == 0, f"Expected 0 direct routes, got {no_direct.total_options}"
    assert len(no_direct.options) == 0, "Expected empty options list for 0 direct routes"

    # 18c: Same stop error on direct endpoint
    direct_same_stop_error = False
    try:
        get_direct_routes(from_stop_id="3GQJEct5", to_stop_id="3GQJEct5")
    except HTTPException as e:
        if e.status_code == 400:
            direct_same_stop_error = True
    assert direct_same_stop_error, "Direct endpoint failed to raise HTTP 400 for same stop"

    record_result(
        "Test 18: Existing direct endpoint regression tests",
        True,
        f"Direct endpoint verified unchanged: Majestic->Whitefield found {direct_res.total_options} options, Banashankari->ITPL correctly found 0 direct routes, validation preserved",
    )
except Exception as e:
    record_result("Test 18: Existing direct endpoint regression tests", False, str(e))


# -------------------------------------------------------------
# Summary
# -------------------------------------------------------------
print("\n" + "=" * 70)
print(f"STEP 3B TEST SUITE SUMMARY: {passed_count} PASSED, {failed_count} FAILED (TOTAL: {passed_count + failed_count})")
print("=" * 70)

if failed_count > 0:
    sys.exit(1)
