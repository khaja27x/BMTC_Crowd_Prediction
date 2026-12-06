"""Focused verification suite for Phase 5A: Schedule-Based Reliability Baseline."""

import os
import py_compile
import sys
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.reliability_prediction import (
    LegInput,
    ReliabilityEstimateResponse,
    TransferInput,
    estimate_direct_route_reliability,
    estimate_journey_reliability,
    estimate_transfer_option_reliability,
    estimate_two_transfer_option_reliability,
)
from backend.routes import get_direct_routes, get_transfer_routes, get_two_transfer_routes
from backend.topology import get_topology_cache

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


def assert_invariants(res: ReliabilityEstimateResponse) -> None:
    assert 0.0 <= res.risk_score_estimate <= 1.0
    assert 0.0 <= res.reliability_score_estimate <= 1.0
    assert res.reliability_score_estimate == round(1.0 - res.risk_score_estimate, 4)
    assert res.is_estimated is True
    assert res.prediction_method == "schedule_based_heuristic"
    assert "NOT based on actual bus delay observations" in res.disclaimer
    if res.reliability_score_estimate >= 0.65:
        assert res.reliability_level == "HIGH"
    elif res.reliability_score_estimate >= 0.40:
        assert res.reliability_level == "MODERATE"
    else:
        assert res.reliability_level == "LOW"


topo = get_topology_cache()

# Test 1: Compilation
try:
    py_compile.compile("backend/reliability_prediction.py", doraise=True)
    record("Test 1: Compile backend/reliability_prediction.py", True, "Compiled cleanly")
except Exception as e:
    record("Test 1: Compile backend/reliability_prediction.py", False, str(e))


# Test 2: Input validation
try:
    base_leg = LegInput(
        pattern_id="P", boarding_stop_id="9jCQoewh", alighting_stop_id="FyLRT3WT",
        board_sequence=1, departure_time="08:00:00", arrival_time="08:20:00",
        duration_minutes=20.0, stops_between=5,
    )
    for label, fn, code in [
        ("empty_legs", lambda: estimate_journey_reliability([], [], topology=topo), 422),
        ("too_many_legs", lambda: estimate_journey_reliability([base_leg] * 4, [], topology=topo), 422),
        ("xfer_mismatch", lambda: estimate_journey_reliability([base_leg, base_leg], [], topology=topo), 422),
        ("invalid_day", lambda: estimate_journey_reliability([base_leg], [], day="funday", topology=topo), 422),
        ("unknown_stop", lambda: estimate_journey_reliability([base_leg.model_copy(update={"boarding_stop_id": "BAD"})], [], topology=topo), 404),
        ("bad_time", lambda: estimate_journey_reliability([base_leg.model_copy(update={"departure_time": "25:99"})], [], topology=topo), 422),
    ]:
        raised = False
        try:
            fn()
        except HTTPException as exc:
            assert exc.status_code == code, f"{label}: expected {code}, got {exc.status_code}"
            raised = True
        assert raised, f"{label}: did not raise"
    record("Test 2: Input validation (404/422)", True, "All 6 invalid inputs rejected cleanly")
except Exception as e:
    record("Test 2: Input validation (404/422)", False, str(e))


# Test 3: HIGH / MODERATE / LOW tiers + Peak vs Off-Peak + Weekday vs Weekend + Long vs Short
try:
    short_offpeak_sun = estimate_journey_reliability(
        [
            LegInput(
                pattern_id="P", boarding_stop_id="9jCQoewh", alighting_stop_id="FyLRT3WT",
                board_sequence=1, departure_time="23:00:00", arrival_time="23:12:00",
                duration_minutes=12.0, stops_between=4,
            )
        ],
        day="sunday",
        topology=topo,
    )
    assert_invariants(short_offpeak_sun)
    assert short_offpeak_sun.reliability_level == "HIGH", f"Expected HIGH, got {short_offpeak_sun.reliability_level}"

    short_offpeak_mon = estimate_journey_reliability(
        [
            LegInput(
                pattern_id="P", boarding_stop_id="9jCQoewh", alighting_stop_id="FyLRT3WT",
                board_sequence=1, departure_time="23:00:00", arrival_time="23:12:00",
                duration_minutes=12.0, stops_between=4,
            )
        ],
        day="monday",
        topology=topo,
    )
    assert_invariants(short_offpeak_mon)
    assert short_offpeak_mon.risk_score_estimate > short_offpeak_sun.risk_score_estimate

    short_peak_mon = estimate_journey_reliability(
        [
            LegInput(
                pattern_id="P", boarding_stop_id="9jCQoewh", alighting_stop_id="FyLRT3WT",
                board_sequence=1, departure_time="08:30:00", arrival_time="08:42:00",
                duration_minutes=12.0, stops_between=4,
            )
        ],
        day="monday",
        topology=topo,
    )
    assert_invariants(short_peak_mon)
    assert short_peak_mon.reliability_level == "MODERATE", f"Expected MODERATE, got {short_peak_mon.reliability_level}"
    assert short_peak_mon.risk_score_estimate > short_offpeak_mon.risk_score_estimate

    long_peak_hub_mon = estimate_journey_reliability(
        [
            LegInput(
                pattern_id="P", boarding_stop_id="5zunAhWl", alighting_stop_id="3GQJEct5",
                board_sequence=1, departure_time="08:30:00", arrival_time="10:00:00",
                duration_minutes=90.0, stops_between=45,
            )
        ],
        day="monday",
        topology=topo,
    )
    assert_invariants(long_peak_hub_mon)
    assert long_peak_hub_mon.reliability_level == "LOW", f"Expected LOW, got {long_peak_hub_mon.reliability_level}"
    assert long_peak_hub_mon.risk_score_estimate > short_peak_mon.risk_score_estimate

    record(
        "Test 3: Tiers (HIGH/MODERATE/LOW), Peak vs Off-Peak, Weekday vs Weekend, Long vs Short",
        True,
        f"HIGH={short_offpeak_sun.reliability_score_estimate}, MOD={short_peak_mon.reliability_score_estimate}, LOW={long_peak_hub_mon.reliability_score_estimate}",
    )
except Exception as e:
    record("Test 3: Tiers (HIGH/MODERATE/LOW), Peak vs Off-Peak, Weekday vs Weekend, Long vs Short", False, str(e))


# Test 4: Tight vs generous transfer buffer risk
try:
    leg1 = LegInput(
        pattern_id="P1", boarding_stop_id="3GQJEct5", alighting_stop_id="dzEvCwCd",
        board_sequence=1, departure_time="08:26:00", arrival_time="09:36:30",
        duration_minutes=70.5, stops_between=44,
    )
    leg2 = LegInput(
        pattern_id="P2", boarding_stop_id="dzEvCwCd", alighting_stop_id="7NXqKVZS",
        board_sequence=12, departure_time="09:42:00", arrival_time="10:08:00",
        duration_minutes=26.0, stops_between=13,
    )
    tight_xfer = TransferInput(
        transfer_stop_id="dzEvCwCd", wait_minutes=5.5,
        next_pattern_id="NONEXISTENT_PAT", next_board_sequence=12, next_departure_time="09:42:00",
    )
    generous_xfer = TransferInput(
        transfer_stop_id="dzEvCwCd", wait_minutes=28.0,
        next_pattern_id="NONEXISTENT_PAT", next_board_sequence=12, next_departure_time="10:04:30",
    )
    res_tight = estimate_journey_reliability([leg1, leg2], [tight_xfer], day="monday", topology=topo)
    res_gen = estimate_journey_reliability([leg1, leg2], [generous_xfer], day="monday", topology=topo)
    assert_invariants(res_tight)
    assert_invariants(res_gen)
    assert res_tight.risk_score_estimate > res_gen.risk_score_estimate
    record(
        "Test 4: Tight vs generous transfer buffer risk",
        True,
        f"tight_risk={res_tight.risk_score_estimate} > generous_risk={res_gen.risk_score_estimate}",
    )
except Exception as e:
    record("Test 4: Tight vs generous transfer buffer risk", False, str(e))


# Test 5: Multi-leg adapters on real BMTC route results (Direct, 1-Transfer, 2-Transfer) + Determinism
try:
    d_res = get_direct_routes("5zunAhWl", "Bv2Ha4s7", day="monday", departure_after="08:00", trip_limit_per_route=1)
    d_opt = d_res.options[0]
    rel_direct = estimate_direct_route_reliability(
        d_opt, d_opt.trips[0], "5zunAhWl", "Bv2Ha4s7", day="monday", topology=topo
    )
    assert_invariants(rel_direct)
    assert rel_direct.journey_type == "DIRECT" and len(rel_direct.leg_assessments) == 1 and len(rel_direct.transfer_assessments) == 0

    t_res = get_transfer_routes("3GQJEct5", "7NXqKVZS", day="monday", departure_after="06:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=1)
    rel_1x = estimate_transfer_option_reliability(
        t_res.options[0], "3GQJEct5", "7NXqKVZS", day="monday", topology=topo
    )
    assert_invariants(rel_1x)
    assert rel_1x.journey_type == "ONE_TRANSFER" and len(rel_1x.leg_assessments) == 2 and len(rel_1x.transfer_assessments) == 1

    tt_res = get_two_transfer_routes("3GQJEct5", "7NXqKVZS", day="monday", departure_after="07:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=1)
    rel_2x_a = estimate_two_transfer_option_reliability(
        tt_res.options[0], "3GQJEct5", "7NXqKVZS", day="monday", topology=topo
    )
    rel_2x_b = estimate_two_transfer_option_reliability(
        tt_res.options[0], "3GQJEct5", "7NXqKVZS", day="monday", topology=topo
    )
    assert_invariants(rel_2x_a)
    assert rel_2x_a.journey_type == "TWO_TRANSFER" and len(rel_2x_a.leg_assessments) == 3 and len(rel_2x_a.transfer_assessments) == 2
    assert rel_2x_a == rel_2x_b, "Determinism check failed!"

    record(
        "Test 5: Real BMTC Direct, 1-Transfer, & 2-Transfer adapters + determinism",
        True,
        f"Direct={rel_direct.reliability_level}({rel_direct.reliability_score_estimate}), 1X={rel_1x.reliability_level}({rel_1x.reliability_score_estimate}), 2X={rel_2x_a.reliability_level}({rel_2x_a.reliability_score_estimate})",
    )
except Exception as e:
    record("Test 5: Real BMTC Direct, 1-Transfer, & 2-Transfer adapters + determinism", False, str(e))


print("\n" + "=" * 70)
print(f"STAGE 5A RELIABILITY BASELINE TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
