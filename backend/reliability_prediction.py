"""Schedule-based heuristic reliability and transfer-risk estimator for BMTC.

IMPORTANT:
- Uses ONLY static GTFS schedule indicators and TopologyCache connectivity.
- NOT an ML model and NOT calibrated against real-world bus delay observations.
- Does NOT represent actual bus delays, live traffic, or historical on-time performance.
"""

import sqlite3
from typing import Any, Literal, Optional
from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from backend.database import get_db_connection
from backend.routes import DirectRouteOption, ScheduledTrip, TransferOption
from backend.schemas import VALID_DAYS, parse_gtfs_time_to_seconds
from backend.topology import TopologyCache, get_topology_cache
from backend.two_transfer import TwoTransferOption

ReliabilityLevel = Literal["HIGH", "MODERATE", "LOW"]
JourneyType = Literal["DIRECT", "ONE_TRANSFER", "TWO_TRANSFER"]

RELIABILITY_DISCLAIMER = (
    "Estimated schedule reliability derived from static GTFS schedule-based "
    "indicators (duration, stop count, peak period, weekday, hub connectivity, "
    "and transfer buffer/headway). NOT based on actual bus delay observations "
    "or real-time traffic."
)


class LegInput(BaseModel):
    """Normalized leg input for schedule-based reliability scoring."""

    pattern_id: str
    boarding_stop_id: str
    alighting_stop_id: str
    board_sequence: int = Field(..., ge=1)
    departure_time: str
    arrival_time: str
    duration_minutes: float = Field(..., ge=0.0)
    stops_between: int = Field(..., ge=0)
    route_id: Optional[str] = None
    trip_id: Optional[str] = None


class TransferInput(BaseModel):
    """Normalized transfer input for transfer vulnerability scoring."""

    transfer_stop_id: str
    wait_minutes: float = Field(..., ge=0.0)
    next_pattern_id: str
    next_board_sequence: int = Field(..., ge=1)
    next_departure_time: str


class LegRiskAssessment(BaseModel):
    """Per-leg schedule risk breakdown."""

    leg_index: int
    pattern_id: str
    boarding_stop_id: str
    alighting_stop_id: str
    duration_minutes: float
    stops_between: int
    peak_period: str
    duration_weight: float
    stop_count_weight: float
    time_of_day_weight: float
    weekday_weight: float
    hub_exposure_weight: float
    leg_risk_score: float


class TransferVulnerabilityAssessment(BaseModel):
    """Per-transfer buffer and recovery headway risk breakdown."""

    transfer_index: int
    transfer_stop_id: str
    wait_minutes: float
    next_headway_minutes: Optional[float]
    buffer_tightness_weight: float
    transfer_hub_weight: float
    headway_weight: float
    transfer_risk_score: float


class ReliabilityEstimateResponse(BaseModel):
    """Structured schedule-based reliability and transfer-risk estimate."""

    journey_type: JourneyType
    day: Optional[str] = None
    risk_score_estimate: float = Field(..., ge=0.0, le=1.0)
    reliability_score_estimate: float = Field(..., ge=0.0, le=1.0)
    reliability_level: ReliabilityLevel
    risk_factors: list[str]
    leg_assessments: list[LegRiskAssessment]
    transfer_assessments: list[TransferVulnerabilityAssessment]
    is_estimated: Literal[True] = True
    prediction_method: Literal["schedule_based_heuristic"] = "schedule_based_heuristic"
    disclaimer: str = RELIABILITY_DISCLAIMER


def _classify_time_risk(seconds: int) -> tuple[str, float]:
    """Classify normalized 24h departure time into traffic-exposure weights."""
    norm_sec = seconds % 86400
    hour_float = norm_sec / 3600.0
    if 8.0 <= hour_float < 10.5:
        return "MORNING_PEAK", 0.26
    if 17.5 <= hour_float < 20.5:
        return "EVENING_PEAK", 0.26
    if (
        (7.0 <= hour_float < 8.0)
        or (10.5 <= hour_float < 11.5)
        or (16.5 <= hour_float < 17.5)
        or (20.5 <= hour_float < 21.5)
    ):
        return "SHOULDER", 0.16
    if 11.5 <= hour_float < 16.5:
        return "MIDDAY", 0.12
    return "OFF_PEAK", 0.04


def _classify_day_risk(day_col: Optional[str]) -> float:
    if day_col is None:
        return 0.07
    if day_col == "sunday":
        return 0.02
    if day_col == "saturday":
        return 0.06
    return 0.10


def _classify_duration_risk(duration_minutes: float) -> float:
    if duration_minutes >= 75.0:
        return 0.30
    if duration_minutes >= 45.0:
        return 0.22
    if duration_minutes >= 20.0:
        return 0.14
    return 0.05


def _classify_stop_count_risk(stops_between: int) -> float:
    if stops_between >= 40:
        return 0.22
    if stops_between >= 25:
        return 0.16
    if stops_between >= 10:
        return 0.10
    return 0.04


def _stop_pattern_degree(stop_id: str, topology: TopologyCache) -> int:
    return len({p_id for p_id, _ in topology.stop_to_patterns.get(stop_id, ())})


def _classify_hub_risk(max_degree: int) -> float:
    if max_degree >= 100:
        return 0.12
    if max_degree >= 20:
        return 0.07
    return 0.02


def _classify_buffer_risk(wait_minutes: float) -> float:
    if wait_minutes < 8.0:
        return 0.55
    if wait_minutes < 15.0:
        return 0.34
    if wait_minutes < 25.0:
        return 0.16
    return 0.06


def _classify_transfer_hub_risk(degree: int) -> float:
    if degree >= 100:
        return 0.20
    if degree >= 20:
        return 0.12
    return 0.04


def _query_next_connecting_headway_minutes(
    conn: sqlite3.Connection,
    pattern_id: str,
    board_sequence: int,
    dep_sec: int,
    day_col: Optional[str],
) -> Optional[float]:
    """Find minutes until the next scheduled trip on pattern_id at board_sequence."""
    day_clause = f"AND c.{day_col} = 1" if day_col else ""
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT MIN(st.departure_seconds) AS next_dep
        FROM trips t
        JOIN calendar c ON t.service_id = c.service_id
        JOIN stop_times st
            ON st.trip_id = t.trip_id
           AND st.stop_sequence = ?
        WHERE t.pattern_id = ?
          AND st.departure_seconds > ?
          {day_clause};
        """,
        (board_sequence, pattern_id, dep_sec),
    )
    row = cursor.fetchone()
    if row is None or row["next_dep"] is None:
        return None
    return round((int(row["next_dep"]) - dep_sec) / 60.0, 1)


def _classify_headway_risk(headway_minutes: Optional[float]) -> float:
    if headway_minutes is None or headway_minutes >= 30.0:
        return 0.25
    if headway_minutes >= 15.0:
        return 0.16
    return 0.06


def estimate_journey_reliability(
    legs: list[LegInput],
    transfers: Optional[list[TransferInput]] = None,
    day: Optional[str] = None,
    *,
    topology: Optional[TopologyCache] = None,
    conn_factory: Any = get_db_connection,
) -> ReliabilityEstimateResponse:
    """Compute a deterministic schedule-based reliability and transfer-risk estimate."""
    if not legs or len(legs) > 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Journey must contain between 1 and 3 legs.",
        )

    xfer_list = transfers or []
    if len(xfer_list) != len(legs) - 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Expected {len(legs) - 1} transfer(s) for {len(legs)} leg(s), got {len(xfer_list)}.",
        )

    day_col: Optional[str] = None
    if day is not None and isinstance(day, str) and day.strip():
        cleaned_day = day.strip().lower()
        if cleaned_day not in VALID_DAYS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid day parameter '{day}'. Must be one of: {', '.join(sorted(VALID_DAYS))}.",
            )
        day_col = cleaned_day

    topo = topology if topology is not None else get_topology_cache(conn_factory=conn_factory)
    day_w = _classify_day_risk(day_col)

    leg_assessments: list[LegRiskAssessment] = []
    risk_factors: list[str] = []

    for idx, leg in enumerate(legs, 1):
        if leg.boarding_stop_id not in topo.stop_meta:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Boarding stop ID '{leg.boarding_stop_id}' not found in BMTC dataset.",
            )
        if leg.alighting_stop_id not in topo.stop_meta:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Alighting stop ID '{leg.alighting_stop_id}' not found in BMTC dataset.",
            )
        try:
            dep_sec = parse_gtfs_time_to_seconds(leg.departure_time)
            parse_gtfs_time_to_seconds(leg.arrival_time)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            )

        peak_period, time_w = _classify_time_risk(dep_sec)
        dur_w = _classify_duration_risk(leg.duration_minutes)
        stop_w = _classify_stop_count_risk(leg.stops_between)
        max_deg = max(
            _stop_pattern_degree(leg.boarding_stop_id, topo),
            _stop_pattern_degree(leg.alighting_stop_id, topo),
        )
        hub_w = _classify_hub_risk(max_deg)

        leg_risk = round(min(0.98, max(0.02, dur_w + stop_w + time_w + day_w + hub_w)), 4)
        leg_assessments.append(
            LegRiskAssessment(
                leg_index=idx,
                pattern_id=leg.pattern_id,
                boarding_stop_id=leg.boarding_stop_id,
                alighting_stop_id=leg.alighting_stop_id,
                duration_minutes=leg.duration_minutes,
                stops_between=leg.stops_between,
                peak_period=peak_period,
                duration_weight=dur_w,
                stop_count_weight=stop_w,
                time_of_day_weight=time_w,
                weekday_weight=day_w,
                hub_exposure_weight=hub_w,
                leg_risk_score=leg_risk,
            )
        )

        if dur_w >= 0.22:
            risk_factors.append(f"Leg {idx}: long scheduled duration ({leg.duration_minutes}m)")
        if stop_w >= 0.16:
            risk_factors.append(f"Leg {idx}: high intermediate stop count ({leg.stops_between} stops)")
        if time_w >= 0.26:
            risk_factors.append(f"Leg {idx}: peak-hour departure ({peak_period})")
        if hub_w >= 0.12:
            risk_factors.append(f"Leg {idx}: major hub exposure (degree={max_deg})")

    transfer_assessments: list[TransferVulnerabilityAssessment] = []
    if xfer_list:
        try:
            with conn_factory() as conn:
                for idx, xfer in enumerate(xfer_list, 1):
                    if xfer.transfer_stop_id not in topo.stop_meta:
                        raise HTTPException(
                            status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Transfer stop ID '{xfer.transfer_stop_id}' not found in BMTC dataset.",
                        )
                    try:
                        next_dep_sec = parse_gtfs_time_to_seconds(xfer.next_departure_time)
                    except ValueError as exc:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=str(exc),
                        )

                    buf_w = _classify_buffer_risk(xfer.wait_minutes)
                    deg = _stop_pattern_degree(xfer.transfer_stop_id, topo)
                    xhub_w = _classify_transfer_hub_risk(deg)
                    headway_min = _query_next_connecting_headway_minutes(
                        conn,
                        xfer.next_pattern_id,
                        xfer.next_board_sequence,
                        next_dep_sec,
                        day_col,
                    )
                    headway_w = _classify_headway_risk(headway_min)
                    xfer_risk = round(min(0.98, max(0.02, buf_w + xhub_w + headway_w)), 4)

                    transfer_assessments.append(
                        TransferVulnerabilityAssessment(
                            transfer_index=idx,
                            transfer_stop_id=xfer.transfer_stop_id,
                            wait_minutes=xfer.wait_minutes,
                            next_headway_minutes=headway_min,
                            buffer_tightness_weight=buf_w,
                            transfer_hub_weight=xhub_w,
                            headway_weight=headway_w,
                            transfer_risk_score=xfer_risk,
                        )
                    )

                    if buf_w >= 0.34:
                        risk_factors.append(f"Transfer {idx}: tight wait buffer ({xfer.wait_minutes}m)")
                    if headway_w >= 0.16:
                        hw_txt = f"{headway_min}m" if headway_min is not None else "no later trip"
                        risk_factors.append(f"Transfer {idx}: long recovery headway ({hw_txt})")
        except HTTPException:
            raise
        except sqlite3.Error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database query error while computing transfer headway.",
            )

    leg_scores = [la.leg_risk_score for la in leg_assessments]
    leg_agg = max(leg_scores) * 0.6 + (sum(leg_scores) / len(leg_scores)) * 0.4

    if len(legs) == 1:
        journey_type: JourneyType = "DIRECT"
        raw_risk = leg_scores[0]
    elif len(legs) == 2:
        journey_type = "ONE_TRANSFER"
        xfer_scores = [ta.transfer_risk_score for ta in transfer_assessments]
        xfer_agg = xfer_scores[0]
        raw_risk = 0.55 * leg_agg + 0.45 * xfer_agg
    else:
        journey_type = "TWO_TRANSFER"
        xfer_scores = [ta.transfer_risk_score for ta in transfer_assessments]
        xfer_agg = max(xfer_scores) * 0.7 + (sum(xfer_scores) / len(xfer_scores)) * 0.3
        raw_risk = 0.48 * leg_agg + 0.44 * xfer_agg + 0.08
        risk_factors.append("Two-transfer journey complexity (+0.08)")

    if not risk_factors:
        risk_factors.append("Low schedule exposure across off-peak/moderate-length segments")

    risk_score = round(min(0.98, max(0.02, raw_risk)), 4)
    reliability_score = round(1.0 - risk_score, 4)

    if reliability_score >= 0.65:
        rel_level: ReliabilityLevel = "HIGH"
    elif reliability_score >= 0.40:
        rel_level = "MODERATE"
    else:
        rel_level = "LOW"

    return ReliabilityEstimateResponse(
        journey_type=journey_type,
        day=day_col,
        risk_score_estimate=risk_score,
        reliability_score_estimate=reliability_score,
        reliability_level=rel_level,
        risk_factors=risk_factors,
        leg_assessments=leg_assessments,
        transfer_assessments=transfer_assessments,
    )


def estimate_direct_route_reliability(
    option: DirectRouteOption,
    trip: ScheduledTrip,
    from_stop_id: str,
    to_stop_id: str,
    day: Optional[str] = None,
    *,
    topology: Optional[TopologyCache] = None,
    conn_factory: Any = get_db_connection,
) -> ReliabilityEstimateResponse:
    """Adapter estimating schedule reliability for a DirectRouteOption + ScheduledTrip."""
    leg = LegInput(
        pattern_id=option.pattern_id,
        boarding_stop_id=from_stop_id,
        alighting_stop_id=to_stop_id,
        board_sequence=option.source_sequence,
        departure_time=trip.raw_departure_time,
        arrival_time=trip.raw_arrival_time,
        duration_minutes=trip.duration_minutes,
        stops_between=option.stops_between,
        route_id=option.route_id,
        trip_id=trip.trip_id,
    )
    return estimate_journey_reliability(
        [leg], [], day=day, topology=topology, conn_factory=conn_factory
    )


def estimate_transfer_option_reliability(
    option: TransferOption,
    from_stop_id: str,
    to_stop_id: str,
    day: Optional[str] = None,
    *,
    topology: Optional[TopologyCache] = None,
    conn_factory: Any = get_db_connection,
) -> ReliabilityEstimateResponse:
    """Adapter estimating schedule reliability for a 1-transfer TransferOption."""
    xfer_id = option.transfer_stop.stop_id
    leg1 = LegInput(
        pattern_id=option.leg1.pattern_id,
        boarding_stop_id=from_stop_id,
        alighting_stop_id=xfer_id,
        board_sequence=option.leg1.source_sequence,
        departure_time=option.leg1.raw_departure_time,
        arrival_time=option.leg1.raw_arrival_time,
        duration_minutes=option.leg1.duration_minutes,
        stops_between=option.leg1.stops_between,
        route_id=option.leg1.route_id,
        trip_id=option.leg1.trip_id,
    )
    leg2 = LegInput(
        pattern_id=option.leg2.pattern_id,
        boarding_stop_id=xfer_id,
        alighting_stop_id=to_stop_id,
        board_sequence=option.leg2.source_sequence,
        departure_time=option.leg2.raw_departure_time,
        arrival_time=option.leg2.raw_arrival_time,
        duration_minutes=option.leg2.duration_minutes,
        stops_between=option.leg2.stops_between,
        route_id=option.leg2.route_id,
        trip_id=option.leg2.trip_id,
    )
    xfer = TransferInput(
        transfer_stop_id=xfer_id,
        wait_minutes=option.transfer_wait_minutes,
        next_pattern_id=option.leg2.pattern_id,
        next_board_sequence=option.leg2.source_sequence,
        next_departure_time=option.leg2.raw_departure_time,
    )
    return estimate_journey_reliability(
        [leg1, leg2], [xfer], day=day, topology=topology, conn_factory=conn_factory
    )


def estimate_two_transfer_option_reliability(
    option: TwoTransferOption,
    from_stop_id: str,
    to_stop_id: str,
    day: Optional[str] = None,
    *,
    topology: Optional[TopologyCache] = None,
    conn_factory: Any = get_db_connection,
) -> ReliabilityEstimateResponse:
    """Adapter estimating schedule reliability for a 2-transfer TwoTransferOption."""
    x1_id = option.first_transfer_stop.stop_id
    x2_id = option.second_transfer_stop.stop_id
    leg1 = LegInput(
        pattern_id=option.leg1.pattern_id,
        boarding_stop_id=from_stop_id,
        alighting_stop_id=x1_id,
        board_sequence=option.leg1.source_sequence,
        departure_time=option.leg1.raw_departure_time,
        arrival_time=option.leg1.raw_arrival_time,
        duration_minutes=option.leg1.duration_minutes,
        stops_between=option.leg1.stops_between,
        route_id=option.leg1.route_id,
        trip_id=option.leg1.trip_id,
    )
    leg2 = LegInput(
        pattern_id=option.leg2.pattern_id,
        boarding_stop_id=x1_id,
        alighting_stop_id=x2_id,
        board_sequence=option.leg2.source_sequence,
        departure_time=option.leg2.raw_departure_time,
        arrival_time=option.leg2.raw_arrival_time,
        duration_minutes=option.leg2.duration_minutes,
        stops_between=option.leg2.stops_between,
        route_id=option.leg2.route_id,
        trip_id=option.leg2.trip_id,
    )
    leg3 = LegInput(
        pattern_id=option.leg3.pattern_id,
        boarding_stop_id=x2_id,
        alighting_stop_id=to_stop_id,
        board_sequence=option.leg3.source_sequence,
        departure_time=option.leg3.raw_departure_time,
        arrival_time=option.leg3.raw_arrival_time,
        duration_minutes=option.leg3.duration_minutes,
        stops_between=option.leg3.stops_between,
        route_id=option.leg3.route_id,
        trip_id=option.leg3.trip_id,
    )
    xfer1 = TransferInput(
        transfer_stop_id=x1_id,
        wait_minutes=option.first_transfer_wait_minutes,
        next_pattern_id=option.leg2.pattern_id,
        next_board_sequence=option.leg2.source_sequence,
        next_departure_time=option.leg2.raw_departure_time,
    )
    xfer2 = TransferInput(
        transfer_stop_id=x2_id,
        wait_minutes=option.second_transfer_wait_minutes,
        next_pattern_id=option.leg3.pattern_id,
        next_board_sequence=option.leg3.source_sequence,
        next_departure_time=option.leg3.raw_departure_time,
    )
    return estimate_journey_reliability(
        [leg1, leg2, leg3], [xfer1, xfer2], day=day, topology=topology, conn_factory=conn_factory
    )
