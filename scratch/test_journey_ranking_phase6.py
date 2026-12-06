"""Focused verification suite for Phase 6: AI Journey Ranking."""

import os
import py_compile
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.journey_intelligence import (
    JourneyIntelligenceRequest,
    JourneyIntelligenceResponse,
    post_journey_intelligence,
)
from backend.journey_ranking import RankingWeights, rank_journeys
from backend.routes import get_direct_routes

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


def _crowd(level: str, ratio: float):
    return SimpleNamespace(crowd_level=level, occupancy_ratio_estimate=ratio)


def _rel(level: str, score: float):
    return SimpleNamespace(reliability_level=level, reliability_score_estimate=score)


def _direct(
    route: str,
    duration: float,
    crowd_level: str = "MEDIUM",
    crowd_ratio: float = 0.55,
    rel_level: str = "MODERATE",
    rel_score: float = 0.65,
    dep: str = "08:00:00",
    arr: str = "08:30:00",
    has_crowd: bool = True,
    has_rel: bool = True,
):
    return SimpleNamespace(
        option=SimpleNamespace(route_short_name=route),
        trip=SimpleNamespace(
            raw_departure_time=dep,
            raw_arrival_time=arr,
            duration_minutes=duration,
        ),
        leg_crowd=_crowd(crowd_level, crowd_ratio) if has_crowd else None,
        reliability=_rel(rel_level, rel_score) if has_rel else None,
    )


def _one_x(
    r1: str,
    r2: str,
    duration: float,
    wait: float,
    crowd_ratio: float = 0.55,
    crowd_level: str = "MEDIUM",
    rel_score: float = 0.65,
    rel_level: str = "MODERATE",
):
    return SimpleNamespace(
        option=SimpleNamespace(
            leg1=SimpleNamespace(route_short_name=r1, raw_departure_time="08:00:00"),
            leg2=SimpleNamespace(route_short_name=r2, raw_arrival_time="09:00:00"),
            total_journey_minutes=duration,
            transfer_wait_minutes=wait,
        ),
        leg1_crowd=_crowd(crowd_level, crowd_ratio),
        leg2_crowd=_crowd(crowd_level, crowd_ratio),
        reliability=_rel(rel_level, rel_score),
    )


def _two_x(
    r1: str,
    r2: str,
    r3: str,
    duration: float,
    w1: float,
    w2: float,
    crowd_ratio: float = 0.55,
    crowd_level: str = "MEDIUM",
    rel_score: float = 0.65,
    rel_level: str = "MODERATE",
):
    return SimpleNamespace(
        option=SimpleNamespace(
            leg1=SimpleNamespace(route_short_name=r1, raw_departure_time="08:00:00"),
            leg2=SimpleNamespace(route_short_name=r2),
            leg3=SimpleNamespace(route_short_name=r3, raw_arrival_time="09:15:00"),
            total_journey_minutes=duration,
            first_transfer_wait_minutes=w1,
            second_transfer_wait_minutes=w2,
        ),
        leg1_crowd=_crowd(crowd_level, crowd_ratio),
        leg2_crowd=_crowd(crowd_level, crowd_ratio),
        leg3_crowd=_crowd(crowd_level, crowd_ratio),
        reliability=_rel(rel_level, rel_score),
    )


# Test 1: Compilation
try:
    py_compile.compile("backend/journey_ranking.py", doraise=True)
    py_compile.compile("backend/journey_intelligence.py", doraise=True)
    record("Test 1: Compile ranking & intelligence modules", True, "Compiled cleanly")
except Exception as e:
    record("Test 1: Compile ranking & intelligence modules", False, str(e))


# Test 2: Faster journey ranks higher when other factors are equal
try:
    slow = _direct("SLOW-1", duration=60.0)
    fast = _direct("FAST-1", duration=30.0)
    ranked, best = rank_journeys([slow, fast], [], [])
    assert [r.route_summary for r in ranked] == ["FAST-1", "SLOW-1"]
    assert ranked[0].overall_score > ranked[1].overall_score
    assert best is not None and best.route_summary == "FAST-1"
    record("Test 2: Faster journey ranks higher", True, f"FAST-1={ranked[0].overall_score} > SLOW-1={ranked[1].overall_score}")
except Exception as e:
    record("Test 2: Faster journey ranks higher", False, str(e))


# Test 3: Lower crowd improves ranking
try:
    crowded = _direct("CROWD-HIGH", duration=45.0, crowd_level="HIGH", crowd_ratio=0.85)
    quiet = _direct("CROWD-LOW", duration=45.0, crowd_level="LOW", crowd_ratio=0.25)
    ranked, _ = rank_journeys([crowded, quiet], [], [])
    assert [r.route_summary for r in ranked] == ["CROWD-LOW", "CROWD-HIGH"]
    assert ranked[0].scoring_breakdown.crowd_score > ranked[1].scoring_breakdown.crowd_score
    record("Test 3: Lower crowd improves ranking", True, f"LOW={ranked[0].overall_score} > HIGH={ranked[1].overall_score}")
except Exception as e:
    record("Test 3: Lower crowd improves ranking", False, str(e))


# Test 4: Higher reliability improves ranking
try:
    low_rel = _direct("REL-LOW", duration=45.0, rel_level="LOW", rel_score=0.20)
    high_rel = _direct("REL-HIGH", duration=45.0, rel_level="HIGH", rel_score=0.90)
    ranked, _ = rank_journeys([low_rel, high_rel], [], [])
    assert [r.route_summary for r in ranked] == ["REL-HIGH", "REL-LOW"]
    assert ranked[0].scoring_breakdown.reliability_score > ranked[1].scoring_breakdown.reliability_score
    record("Test 4: Higher reliability improves ranking", True, f"HIGH={ranked[0].overall_score} > LOW={ranked[1].overall_score}")
except Exception as e:
    record("Test 4: Higher reliability improves ranking", False, str(e))


# Test 5: Fewer transfers improve ranking (0 < 1 < 2 when duration/crowd/reliability equal)
try:
    d0 = _direct("DIRECT-0X", duration=50.0)
    x1 = _one_x("R1", "R2", duration=50.0, wait=10.0)
    x2 = _two_x("R1", "R2", "R3", duration=50.0, w1=5.0, w2=5.0)
    ranked, _ = rank_journeys([d0], [x1], [x2])
    assert [r.journey_type for r in ranked] == ["DIRECT", "ONE_TRANSFER", "TWO_TRANSFER"]
    assert ranked[0].overall_score > ranked[1].overall_score > ranked[2].overall_score
    record("Test 5: Fewer transfers improve ranking", True, f"Scores={[r.overall_score for r in ranked]}")
except Exception as e:
    record("Test 5: Fewer transfers improve ranking", False, str(e))


# Test 6: Lower transfer waiting time improves ranking
try:
    long_wait = _one_x("LONG-1", "LONG-2", duration=50.0, wait=35.0)
    short_wait = _one_x("SHORT-1", "SHORT-2", duration=50.0, wait=5.0)
    ranked, _ = rank_journeys([], [long_wait, short_wait], [])
    assert [r.route_summary for r in ranked] == ["SHORT-1 -> SHORT-2", "LONG-1 -> LONG-2"]
    assert ranked[0].scoring_breakdown.transfer_wait_score > ranked[1].scoring_breakdown.transfer_wait_score
    record("Test 6: Lower transfer wait improves ranking", True, f"short={ranked[0].overall_score} > long={ranked[1].overall_score}")
except Exception as e:
    record("Test 6: Lower transfer wait improves ranking", False, str(e))


# Test 7: Missing values handled safely without inventing data
try:
    partial = _direct("MISSING-METRICS", duration=40.0, has_crowd=False, has_rel=False)
    complete = _direct("COMPLETE-METRICS", duration=40.0, crowd_level="LOW", crowd_ratio=0.20, rel_level="HIGH", rel_score=0.90)
    ranked, best = rank_journeys([partial, complete], [], [])
    partial_item = [r for r in ranked if r.route_summary == "MISSING-METRICS"][0]
    assert partial_item.scoring_breakdown.crowd_score is None
    assert partial_item.scoring_breakdown.crowd_level_summary is None
    assert partial_item.scoring_breakdown.reliability_score is None
    assert partial_item.scoring_breakdown.reliability_level is None
    assert set(partial_item.scoring_breakdown.missing_metrics) == {"crowd", "reliability"}
    assert abs(partial_item.scoring_breakdown.active_weight_total - 0.50) < 1e-6
    assert best is not None
    record("Test 7: Missing values handled safely", True, f"missing={partial_item.scoring_breakdown.missing_metrics}")
except Exception as e:
    record("Test 7: Missing values handled safely", False, str(e))


# Test 8: Empty journey results return no recommendation
try:
    ranked_empty, best_empty = rank_journeys([], [], [])
    assert ranked_empty == []
    assert best_empty is None
    record("Test 8: Empty journey results", True, "Returned ([], None)")
except Exception as e:
    record("Test 8: Empty journey results", False, str(e))


# Test 9: Best Journey selection & deterministic ranking
try:
    items = [
        _direct("A", duration=55.0, crowd_level="HIGH", crowd_ratio=0.80, rel_level="LOW", rel_score=0.30),
        _direct("B", duration=35.0, crowd_level="LOW", crowd_ratio=0.25, rel_level="HIGH", rel_score=0.85),
        _direct("C", duration=45.0, crowd_level="MEDIUM", crowd_ratio=0.55, rel_level="MODERATE", rel_score=0.60),
    ]
    r1, b1 = rank_journeys(items, [], [])
    r2, b2 = rank_journeys(items, [], [])
    assert r1 == r2 and b1 == b2
    assert [r.rank for r in r1] == [1, 2, 3]
    assert b1 is not None and b1 == r1[0]
    assert r1[0].best_journey is True and r1[0].recommendation_label == "BEST JOURNEY"
    assert r1[1].best_journey is False and r1[2].best_journey is False
    record("Test 9: Best Journey & deterministic ranking", True, f"Best={b1.route_summary} ({b1.overall_score})")
except Exception as e:
    record("Test 9: Best Journey & deterministic ranking", False, str(e))


# Test 10: Real API compatibility (POST /api/journey/intelligence preserves original fields & order)
try:
    req = JourneyIntelligenceRequest(
        from_stop_id="5zunAhWl",
        to_stop_id="Bv2Ha4s7",
        day="monday",
        departure_after="08:00",
        modes=["direct", "one_transfer"],
        limit_per_mode=3,
    )
    res = post_journey_intelligence(req)
    raw_direct = get_direct_routes(
        from_stop_id="5zunAhWl",
        to_stop_id="Bv2Ha4s7",
        day="monday",
        departure_after="08:00",
        trip_limit_per_route=3,
    )
    assert isinstance(res, JourneyIntelligenceResponse)
    assert res.is_estimated is True
    assert "static GTFS" in res.estimations_disclaimer
    assert res.direct_journeys[0].option.route_id == raw_direct.options[0].route_id
    assert res.best_journey is not None
    assert res.best_journey.best_journey is True
    assert res.best_journey.recommendation_label == "BEST JOURNEY"
    assert len(res.ranked_journeys) == len(res.direct_journeys) + len(res.one_transfer_journeys)
    record(
        "Test 10: API compatibility & real GTFS ranking",
        True,
        f"ranked={len(res.ranked_journeys)}, best={res.best_journey.journey_type}:{res.best_journey.route_summary} ({res.best_journey.overall_score})",
    )
except Exception as e:
    record("Test 10: API compatibility & real GTFS ranking", False, str(e))


print("\n" + "=" * 70)
print(f"PHASE 6 JOURNEY RANKING TESTS: {passed} PASSED, {failed} FAILED (TOTAL: {passed + failed})")
print("=" * 70)
if failed > 0:
    sys.exit(1)
