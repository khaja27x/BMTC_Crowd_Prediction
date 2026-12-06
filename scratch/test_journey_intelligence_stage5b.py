"""Focused verification suite for Phase 5B-2: Journey Intelligence Integration."""

import os
import py_compile
import sys
from unittest.mock import patch
from fastapi import HTTPException
from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.crowd_prediction import predict_crowd_baseline
from backend.journey_intelligence import (
    JourneyIntelligenceRequest,
    JourneyIntelligenceResponse,
    compute_journey_intelligence,
    post_journey_intelligence,
)
from backend.main import app
from backend.routes import get_transfer_routes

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


# Test 1: Compilation & OpenAPI / CORS POST configuration
try:
    py_compile.compile("backend/journey_intelligence.py", doraise=True)
    py_compile.compile("backend/main.py", doraise=True)
    schema = app.openapi()
    assert "/api/journey/intelligence" in schema["paths"], "Missing /api/journey/intelligence in OpenAPI"
    assert "post" in schema["paths"]["/api/journey/intelligence"]
    cors_mw = [m for m in app.user_middleware if "CORSMiddleware" in str(m.cls)]
    assert cors_mw and "POST" in cors_mw[0].kwargs["allow_methods"], "CORS does not allow POST"
    record("Test 1: Compile, OpenAPI registration, & CORS POST", True, "Registered POST /api/journey/intelligence with CORS POST")
except Exception as e:
    record("Test 1: Compile, OpenAPI registration, & CORS POST", False, str(e))


# Test 2: Request validation
try:
    for label, kwargs, code in [
        ("same_stop", {"from_stop_id": "3GQJEct5", "to_stop_id": "3GQJEct5"}, 400),
        ("empty_stop", {"from_stop_id": "", "to_stop_id": "7NXqKVZS"}, 400),
        ("unknown_orig", {"from_stop_id": "BAD_ORIG", "to_stop_id": "7NXqKVZS"}, 404),
        ("unknown_dest", {"from_stop_id": "3GQJEct5", "to_stop_id": "BAD_DEST"}, 404),
        ("invalid_day", {"from_stop_id": "3GQJEct5", "to_stop_id": "7NXqKVZS", "day": "funday"}, 422),
        ("invalid_time", {"from_stop_id": "3GQJEct5", "to_stop_id": "7NXqKVZS", "departure_after": "25:99"}, 422),
        ("min_gt_max", {"from_stop_id": "3GQJEct5", "to_stop_id": "7NXqKVZS", "min_transfer_minutes": 45, "max_transfer_minutes": 10}, 422),
    ]:
        raised = False
        try:
            post_journey_intelligence(JourneyIntelligenceRequest(**kwargs))
        except HTTPException as exc:
            assert exc.status_code == code, f"{label}: expected {code}, got {exc.status_code}"
            raised = True
        assert raised, f"{label}: did not raise"

    pyd_raised = False
    try:
        JourneyIntelligenceRequest(from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS", modes=[])
    except ValidationError:
        pyd_raised = True
    assert pyd_raised, "Empty modes list was not rejected"
    record("Test 2: Request validation (400/404/422 & Pydantic)", True, "All invalid inputs rejected cleanly")
except Exception as e:
    record("Test 2: Request validation (400/404/422 & Pydantic)", False, str(e))


# Test 3: Direct journey crowd & reliability enrichment
try:
    res_d = post_journey_intelligence(
        JourneyIntelligenceRequest(
            from_stop_id="5zunAhWl", to_stop_id="Bv2Ha4s7",
            day="monday", departure_after="08:00", modes=["direct"], limit_per_mode=2,
        )
    )
    assert isinstance(res_d, JourneyIntelligenceResponse)
    assert len(res_d.direct_journeys) == 2
    assert res_d.one_transfer_journeys == [] and res_d.two_transfer_journeys == []
    for item in res_d.direct_journeys:
        assert item.leg_crowd is not None and item.leg_crowd.is_estimated is True
        assert item.reliability is not None and item.reliability.journey_type == "DIRECT"
        assert item.enrichment_status == "complete"
    record("Test 3: Direct journey enrichment", True, f"Enriched {len(res_d.direct_journeys)} direct journeys")
except Exception as e:
    record("Test 3: Direct journey enrichment", False, str(e))


# Test 4: One-transfer enrichment (both legs) + original order preservation
try:
    req_1x = JourneyIntelligenceRequest(
        from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
        day="monday", departure_after="06:00", modes=["one_transfer"], limit_per_mode=3,
    )
    res_1x = post_journey_intelligence(req_1x)
    raw_1x = get_transfer_routes(
        from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
        day="monday", departure_after="06:00", min_transfer_minutes=5, max_transfer_minutes=45, limit=3,
    )
    assert len(res_1x.one_transfer_journeys) == len(raw_1x.options) == 3
    for enriched, orig_opt in zip(res_1x.one_transfer_journeys, raw_1x.options):
        assert enriched.option == orig_opt, "Original 1X route option or order altered!"
        assert enriched.leg1_crowd is not None and enriched.leg2_crowd is not None
        assert enriched.reliability is not None and enriched.reliability.journey_type == "ONE_TRANSFER"
        assert enriched.enrichment_status == "complete"
    record("Test 4: One-transfer enrichment & order preservation", True, "3 options matched exact order & enriched both legs")
except Exception as e:
    record("Test 4: One-transfer enrichment & order preservation", False, str(e))


# Test 5: Two-transfer enrichment (all 3 legs) + metadata preservation
try:
    res_2x = post_journey_intelligence(
        JourneyIntelligenceRequest(
            from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
            day="monday", departure_after="07:00", modes=["two_transfer"], limit_per_mode=2,
        )
    )
    assert len(res_2x.two_transfer_journeys) == 2
    assert res_2x.two_transfer_metadata is not None
    assert res_2x.two_transfer_metadata.search_completed is True
    assert res_2x.two_transfer_metadata.search_truncated is True
    assert res_2x.two_transfer_metadata.total_count_is_exact is False
    for item in res_2x.two_transfer_journeys:
        assert item.leg1_crowd is not None and item.leg2_crowd is not None and item.leg3_crowd is not None
        assert item.reliability is not None and item.reliability.journey_type == "TWO_TRANSFER"
        assert item.enrichment_status == "complete"
    record("Test 5: Two-transfer enrichment & metadata preservation", True, f"Enriched 2 2X options; reasons={res_2x.two_transfer_metadata.truncation_reasons}")
except Exception as e:
    record("Test 5: Two-transfer enrichment & metadata preservation", False, str(e))


# Test 6: Crowd cache deduplication & exact crowd arguments
try:
    crowd_calls = []

    def spy_crowd(**kwargs):
        crowd_calls.append((kwargs["stop_id"], kwargs["departure_time"], kwargs["day"], kwargs["route_id"]))
        return predict_crowd_baseline(**kwargs)

    with patch("backend.journey_intelligence.predict_crowd_baseline", side_effect=spy_crowd):
        # Banashankari -> ITPL 1X top 3 options share V-500CK (08:26:00) on Leg 1 in Opt #1 & #3!
        res_spy = compute_journey_intelligence(
            JourneyIntelligenceRequest(
                from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
                day="monday", departure_after="06:00", modes=["one_transfer"], limit_per_mode=3,
            )
        )
    assert len(crowd_calls) == len(set(crowd_calls)), f"Duplicate crowd calls were not cached: {crowd_calls}"
    # Verify exact arguments on first call
    opt0 = res_spy.one_transfer_journeys[0].option
    assert (
        "3GQJEct5", opt0.leg1.raw_departure_time, "monday", opt0.leg1.route_id
    ) in crowd_calls
    assert (
        opt0.transfer_stop.stop_id, opt0.leg2.raw_departure_time, "monday", opt0.leg2.route_id
    ) in crowd_calls
    record("Test 6: Crowd cache deduplication & exact args", True, f"{len(crowd_calls)} unique calls for 6 leg slots")
except Exception as e:
    record("Test 6: Crowd cache deduplication & exact args", False, str(e))


# Test 7: Estimator failure fallbacks (never fake LOW, preserve routes)
try:
    with patch("backend.journey_intelligence.predict_crowd_baseline", side_effect=RuntimeError("boom")):
        res_cfail = compute_journey_intelligence(
            JourneyIntelligenceRequest(
                from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
                day="monday", departure_after="06:00", modes=["one_transfer"], limit_per_mode=1,
            )
        )
    assert len(res_cfail.one_transfer_journeys) == 1
    j_cf = res_cfail.one_transfer_journeys[0]
    assert j_cf.leg1_crowd is None and j_cf.leg2_crowd is None
    assert j_cf.reliability is not None
    assert j_cf.enrichment_status == "partial"

    with (
        patch("backend.journey_intelligence.predict_crowd_baseline", side_effect=RuntimeError("boom")),
        patch("backend.journey_intelligence.estimate_transfer_option_reliability", side_effect=RuntimeError("boom")),
    ):
        res_allfail = compute_journey_intelligence(
            JourneyIntelligenceRequest(
                from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
                day="monday", departure_after="06:00", modes=["one_transfer"], limit_per_mode=1,
            )
        )
    j_af = res_allfail.one_transfer_journeys[0]
    assert j_af.leg1_crowd is None and j_af.leg2_crowd is None and j_af.reliability is None
    assert j_af.enrichment_status == "unavailable"
    record("Test 7: Estimator failure fallbacks (partial & unavailable)", True, "Routes preserved; failed estimators returned None")
except Exception as e:
    record("Test 7: Estimator failure fallbacks (partial & unavailable)", False, str(e))


# Test 8: Two-transfer timeout fallback (mixed modes -> preserve 1X; 2X-only -> 504)
try:
    with patch("backend.journey_intelligence.search_two_transfer_routes", side_effect=HTTPException(status_code=504, detail="Timeout")):
        res_mixed = compute_journey_intelligence(
            JourneyIntelligenceRequest(
                from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
                day="monday", departure_after="06:00", modes=["one_transfer", "two_transfer"], limit_per_mode=1,
            )
        )
        assert len(res_mixed.one_transfer_journeys) == 1
        assert res_mixed.two_transfer_journeys == []
        assert res_mixed.two_transfer_metadata is not None and res_mixed.two_transfer_metadata.timed_out is True

        got_504 = False
        try:
            compute_journey_intelligence(
                JourneyIntelligenceRequest(
                    from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
                    day="monday", departure_after="06:00", modes=["two_transfer"], limit_per_mode=1,
                )
            )
        except HTTPException as exc:
            got_504 = exc.status_code == 504
        assert got_504, "Expected 504 when only two_transfer requested"
    record("Test 8: Two-transfer timeout fallback (mixed vs 2X-only)", True, "Mixed preserved 1X + timed_out=True; 2X-only raised 504")
except Exception as e:
    record("Test 8: Two-transfer timeout fallback (mixed vs 2X-only)", False, str(e))


# Test 9: Deterministic output
try:
    req_det = JourneyIntelligenceRequest(
        from_stop_id="3GQJEct5", to_stop_id="7NXqKVZS",
        day="monday", departure_after="07:00", modes=["one_transfer", "two_transfer"], limit_per_mode=2,
    )
    a = post_journey_intelligence(req_det)
    b = post_journey_intelligence(req_det)
    assert a == b
    record("Test 9: Deterministic output", True, "Repeated calls returned identical responses")
except Exception as e:
    record("Test 9: Deterministic output", False, str(e))


print("\n" + "=" * 70)
print(f"STAGE 5B JOURNEY INTELLIGENCE TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)

if failed > 0:
    sys.exit(1)
