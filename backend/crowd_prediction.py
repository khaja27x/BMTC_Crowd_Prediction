"""Offline-first GTFS schedule-based estimated crowd prediction baseline for BMTC."""

import sqlite3
from typing import Any, Literal, Optional
from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from backend.database import get_db_connection
from backend.schemas import VALID_DAYS, parse_gtfs_time_to_seconds
from backend.topology import TopologyCache, get_topology_cache

CrowdLevel = Literal["LOW", "MEDIUM", "HIGH"]
PeakPeriod = Literal["MORNING_PEAK", "EVENING_PEAK", "SHOULDER", "MIDDAY", "OFF_PEAK"]

ESTIMATED_DISCLAIMER = (
    "Estimated crowd level derived from static GTFS schedule, time-of-day, "
    "weekday, and stop/route frequency heuristics. Does not represent "
    "real-time occupancy or actual passenger counts."
)


class CrowdPredictionFactors(BaseModel):
    """Breakdown of static GTFS heuristic factors used in the estimate."""

    peak_period: PeakPeriod
    time_of_day_weight: float
    weekday_weight: float
    stop_connectivity_patterns: int
    stop_connectivity_weight: float
    scheduled_trips_near_window: Optional[int] = None
    frequency_weight: float


class CrowdPredictionResponse(BaseModel):
    """Structured estimated crowd prediction suitable for 3D bus visualization."""

    stop_id: str
    stop_name: str
    route_id: Optional[str] = None
    day: Optional[str] = None
    departure_time: str
    crowd_level: CrowdLevel
    occupancy_ratio_estimate: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Estimated relative occupancy ratio (0.0-1.0) for visualization only; not actual passenger count.",
    )
    visual_tier_index: int = Field(..., ge=0, le=2, description="0=LOW, 1=MEDIUM, 2=HIGH")
    is_estimated: Literal[True] = True
    prediction_method: str = "gtfs_schedule_heuristic_baseline"
    disclaimer: str = ESTIMATED_DISCLAIMER
    factors: CrowdPredictionFactors


def _classify_time_of_day(seconds: int) -> tuple[PeakPeriod, float]:
    """Classify normalized 24h time-of-day into Bengaluru transit peak periods."""
    norm_sec = seconds % 86400
    hour_float = norm_sec / 3600.0

    if 8.0 <= hour_float < 10.5:
        return "MORNING_PEAK", 0.42
    if 17.5 <= hour_float < 20.5:
        return "EVENING_PEAK", 0.42
    if (
        (7.0 <= hour_float < 8.0)
        or (10.5 <= hour_float < 11.5)
        or (16.5 <= hour_float < 17.5)
        or (20.5 <= hour_float < 21.5)
    ):
        return "SHOULDER", 0.28
    if 11.5 <= hour_float < 16.5:
        return "MIDDAY", 0.22
    return "OFF_PEAK", 0.08


def _classify_weekday(day_col: Optional[str]) -> float:
    if day_col is None:
        return 0.10
    if day_col == "sunday":
        return 0.02
    if day_col == "saturday":
        return 0.08
    return 0.14


def _classify_stop_connectivity(pattern_count: int) -> float:
    if pattern_count >= 100:
        return 0.22
    if pattern_count >= 20:
        return 0.14
    return 0.06


def _count_route_trips_in_window(
    conn: sqlite3.Connection,
    route_id: str,
    stop_id: str,
    dep_sec: int,
    day_col: Optional[str],
) -> int:
    """Count scheduled trips for route_id passing stop_id within +/- 30 min of dep_sec."""
    day_clause = f"AND c.{day_col} = 1" if day_col else ""
    min_sec = dep_sec - 1800
    max_sec = dep_sec + 1800
    cursor = conn.cursor()
    cursor.execute(
        f"""
        SELECT COUNT(*) AS cnt
        FROM trips t
        JOIN calendar c ON t.service_id = c.service_id
        JOIN stop_times st ON st.trip_id = t.trip_id
        WHERE t.route_id = ?
          AND st.stop_id = ?
          AND st.departure_seconds BETWEEN ? AND ?
          {day_clause};
        """,
        (route_id, stop_id, min_sec, max_sec),
    )
    return int(cursor.fetchone()["cnt"])


def _classify_frequency(trips_in_window: Optional[int], stop_pattern_count: int) -> float:
    if trips_in_window is not None:
        if trips_in_window >= 6:
            return 0.18
        if trips_in_window >= 2:
            return 0.11
        return 0.04
    if stop_pattern_count >= 100:
        return 0.15
    if stop_pattern_count >= 20:
        return 0.10
    return 0.05


def predict_crowd_baseline(
    stop_id: str,
    departure_time: str,
    day: Optional[str] = None,
    route_id: Optional[str] = None,
    *,
    topology: Optional[TopologyCache] = None,
    conn_factory: Any = get_db_connection,
) -> CrowdPredictionResponse:
    """Compute an offline-first estimated crowd level (LOW/MEDIUM/HIGH) from GTFS context."""
    cleaned_stop = stop_id.strip() if isinstance(stop_id, str) else ""
    if not cleaned_stop:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="stop_id is required.",
        )

    cleaned_time = departure_time.strip() if isinstance(departure_time, str) else ""
    if not cleaned_time:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="departure_time is required (HH:MM or HH:MM:SS).",
        )
    try:
        dep_sec = parse_gtfs_time_to_seconds(cleaned_time)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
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
    stop_info = topo.stop_meta.get(cleaned_stop)
    if stop_info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Stop ID '{cleaned_stop}' not found in BMTC dataset.",
        )

    cleaned_route: Optional[str] = None
    trips_in_window: Optional[int] = None
    if route_id is not None and isinstance(route_id, str) and route_id.strip():
        cleaned_route = route_id.strip()
        known_routes = {pm.route_id for pm in topo.pattern_meta.values()}
        if cleaned_route not in known_routes:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Route ID '{cleaned_route}' not found in BMTC dataset.",
            )
        try:
            with conn_factory() as conn:
                trips_in_window = _count_route_trips_in_window(
                    conn, cleaned_route, cleaned_stop, dep_sec, day_col
                )
        except sqlite3.Error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database query error while computing route frequency.",
            )

    stop_pat_count = len({p_id for p_id, _ in topo.stop_to_patterns.get(cleaned_stop, ())})
    peak_period, time_w = _classify_time_of_day(dep_sec)
    day_w = _classify_weekday(day_col)
    stop_w = _classify_stop_connectivity(stop_pat_count)
    freq_w = _classify_frequency(trips_in_window, stop_pat_count)

    raw_score = time_w + day_w + stop_w + freq_w
    ratio = round(min(0.95, max(0.05, raw_score)), 2)

    if ratio >= 0.68:
        level: CrowdLevel = "HIGH"
        tier_idx = 2
    elif ratio >= 0.40:
        level = "MEDIUM"
        tier_idx = 1
    else:
        level = "LOW"
        tier_idx = 0

    return CrowdPredictionResponse(
        stop_id=stop_info.stop_id,
        stop_name=stop_info.stop_name,
        route_id=cleaned_route,
        day=day_col,
        departure_time=cleaned_time,
        crowd_level=level,
        occupancy_ratio_estimate=ratio,
        visual_tier_index=tier_idx,
        factors=CrowdPredictionFactors(
            peak_period=peak_period,
            time_of_day_weight=time_w,
            weekday_weight=day_w,
            stop_connectivity_patterns=stop_pat_count,
            stop_connectivity_weight=stop_w,
            scheduled_trips_near_window=trips_in_window,
            frequency_weight=freq_w,
        ),
    )
