"""Focused verification suite for Stage 4A: Crowd Prediction Baseline."""

import os
import py_compile
import sys
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.crowd_prediction import CrowdPredictionResponse, predict_crowd_baseline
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


# Test 1: Compilation
try:
    py_compile.compile("backend/crowd_prediction.py", doraise=True)
    record("Test 1: Compile backend/crowd_prediction.py", True, "Compiled cleanly")
except Exception as e:
    record("Test 1: Compile backend/crowd_prediction.py", False, str(e))


topo = get_topology_cache()

# Test 2: HIGH crowd level (Morning & Evening Peaks at major hubs)
try:
    res_am = predict_crowd_baseline("5zunAhWl", "08:30:00", day="monday", topology=topo)
    res_pm = predict_crowd_baseline("3GQJEct5", "18:30:00", day="friday", topology=topo)
    assert isinstance(res_am, CrowdPredictionResponse)
    assert res_am.crowd_level == "HIGH" and res_am.visual_tier_index == 2
    assert res_am.factors.peak_period == "MORNING_PEAK"
    assert res_pm.crowd_level == "HIGH" and res_pm.visual_tier_index == 2
    assert res_pm.factors.peak_period == "EVENING_PEAK"
    assert res_am.is_estimated is True and "Estimated" in res_am.disclaimer
    record("Test 2: HIGH crowd level (AM & PM peaks)", True, f"AM={res_am.occupancy_ratio_estimate}, PM={res_pm.occupancy_ratio_estimate}")
except Exception as e:
    record("Test 2: HIGH crowd level (AM & PM peaks)", False, str(e))


# Test 3: MEDIUM crowd level (Midday / Shoulder)
try:
    res_mid = predict_crowd_baseline("Bv2Ha4s7", "14:00:00", day="monday", topology=topo)
    res_sh = predict_crowd_baseline("7NXqKVZS", "07:30:00", day="saturday", topology=topo)
    assert res_mid.crowd_level == "MEDIUM" and res_mid.visual_tier_index == 1
    assert res_mid.factors.peak_period == "MIDDAY"
    assert res_sh.crowd_level == "MEDIUM" and res_sh.visual_tier_index == 1
    assert res_sh.factors.peak_period == "SHOULDER"
    record("Test 3: MEDIUM crowd level (Midday & Shoulder)", True, f"Midday={res_mid.occupancy_ratio_estimate}, Shoulder={res_sh.occupancy_ratio_estimate}")
except Exception as e:
    record("Test 3: MEDIUM crowd level (Midday & Shoulder)", False, str(e))


# Test 4: LOW crowd level (Off-peak & overnight >= 24h)
try:
    res_low = predict_crowd_baseline("9jCQoewh", "23:30:00", day="sunday", topology=topo)
    res_ov = predict_crowd_baseline("9jCQoewh", "24:30:00", day="monday", topology=topo)
    assert res_low.crowd_level == "LOW" and res_low.visual_tier_index == 0
    assert res_low.factors.peak_period == "OFF_PEAK"
    assert res_ov.crowd_level == "LOW" and res_ov.factors.peak_period == "OFF_PEAK"
    record("Test 4: LOW crowd level (Off-peak & overnight >=24h)", True, f"Night={res_low.occupancy_ratio_estimate}, Overnight={res_ov.occupancy_ratio_estimate}")
except Exception as e:
    record("Test 4: LOW crowd level (Off-peak & overnight >=24h)", False, str(e))


# Test 5: Route-context scheduled frequency lookup
try:
    sample_pat_id = topo.stop_to_patterns["3GQJEct5"][0][0]
    sample_route_id = topo.pattern_meta[sample_pat_id].route_id
    res_rt = predict_crowd_baseline("3GQJEct5", "08:30:00", day="monday", route_id=sample_route_id, topology=topo)
    assert res_rt.route_id == sample_route_id
    assert res_rt.factors.scheduled_trips_near_window is not None
    assert res_rt.factors.scheduled_trips_near_window >= 0
    record("Test 5: Route-context scheduled frequency lookup", True, f"route={sample_route_id}, trips_in_window={res_rt.factors.scheduled_trips_near_window}, level={res_rt.crowd_level}")
except Exception as e:
    record("Test 5: Route-context scheduled frequency lookup", False, str(e))


# Test 6: Input validation (empty stop, unknown stop, unknown route, invalid day, invalid time)
try:
    for label, fn, expected_code in [
        ("empty_stop", lambda: predict_crowd_baseline("", "08:30", topology=topo), 400),
        ("unknown_stop", lambda: predict_crowd_baseline("NO_SUCH_STOP", "08:30", topology=topo), 404),
        ("unknown_route", lambda: predict_crowd_baseline("3GQJEct5", "08:30", route_id="NO_SUCH_ROUTE", topology=topo), 404),
        ("invalid_day", lambda: predict_crowd_baseline("3GQJEct5", "08:30", day="funday", topology=topo), 422),
        ("invalid_time", lambda: predict_crowd_baseline("3GQJEct5", "25:99", topology=topo), 422),
        ("empty_time", lambda: predict_crowd_baseline("3GQJEct5", "", topology=topo), 422),
    ]:
        raised = False
        try:
            fn()
        except HTTPException as exc:
            assert exc.status_code == expected_code, f"{label}: expected {expected_code}, got {exc.status_code}"
            raised = True
        assert raised, f"{label}: did not raise HTTPException"
    record("Test 6: Input validation (400/404/422)", True, "All 6 invalid input cases rejected cleanly")
except Exception as e:
    record("Test 6: Input validation (400/404/422)", False, str(e))


# Test 7: Deterministic output
try:
    a = predict_crowd_baseline("3GQJEct5", "09:15:00", day="tuesday", route_id=sample_route_id, topology=topo)
    b = predict_crowd_baseline("3GQJEct5", "09:15:00", day="tuesday", route_id=sample_route_id, topology=topo)
    assert a == b
    record("Test 7: Deterministic output", True, f"Repeated calls identical ({a.crowd_level}, {a.occupancy_ratio_estimate})")
except Exception as e:
    record("Test 7: Deterministic output", False, str(e))


print("\n" + "=" * 70)
print(f"STAGE 4A CROWD PREDICTION TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
