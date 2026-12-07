"""Direct route search engine and endpoints for BMTC GTFS database."""

from typing import Optional
import sqlite3
from fastapi import APIRouter, Query, HTTPException, status
from pydantic import BaseModel, Field

from backend.database import get_db_connection
from backend.crowd_prediction import CrowdPredictionResponse, predict_crowd_baseline
from backend.schemas import (
    StopDetail,
    TIME_PATTERN,
    VALID_DAYS,
    format_seconds_to_gtfs_time,
    parse_gtfs_time_to_seconds,
)
from backend.two_transfer import TwoTransferSearchResult, search_two_transfer_routes

router = APIRouter(prefix="/api/routes", tags=["Routes"])


class IntermediateStop(BaseModel):
    stop_id: str
    stop_name: str
    stop_sequence: int
    stop_lat: float
    stop_lon: float


class ScheduledTrip(BaseModel):
    trip_id: str
    service_id: str
    trip_headsign: Optional[str]
    raw_departure_time: str
    normalized_departure_time: str
    departure_day_offset: int
    raw_arrival_time: str
    normalized_arrival_time: str
    arrival_day_offset: int
    duration_minutes: float


class DirectRouteOption(BaseModel):
    route_id: str
    route_short_name: str
    route_long_name: Optional[str]
    pattern_id: str
    direction_id: int
    source_sequence: int
    destination_sequence: int
    stops_between: int
    pattern_stop_count: int
    intermediate_stops: list[IntermediateStop]
    trips: list[ScheduledTrip]
    total_trips_matched: int


class DirectRouteResponse(BaseModel):
    from_stop: StopDetail
    to_stop: StopDetail
    total_options: int
    filter_day: Optional[str] = None
    filter_departure_after: Optional[str] = None
    options: list[DirectRouteOption]


class TransferLeg(BaseModel):
    route_id: str
    route_short_name: str
    route_long_name: Optional[str]
    pattern_id: str
    direction_id: int
    source_sequence: int
    destination_sequence: int
    stops_between: int
    trip_id: str
    service_id: str
    trip_headsign: Optional[str]
    raw_departure_time: str
    normalized_departure_time: str
    departure_day_offset: int
    raw_arrival_time: str
    normalized_arrival_time: str
    arrival_day_offset: int
    duration_minutes: float


class TransferOption(BaseModel):
    transfer_stop: StopDetail
    transfer_wait_minutes: float
    total_journey_minutes: float
    leg1: TransferLeg
    leg2: TransferLeg


class TransferRouteResponse(BaseModel):
    from_stop: StopDetail
    to_stop: StopDetail
    total_options: int = Field(
        ...,
        description="Total count of valid transfer options matched before limit is applied",
    )
    filter_day: Optional[str] = None
    filter_departure_after: Optional[str] = None
    min_transfer_minutes: int
    max_transfer_minutes: int
    options: list[TransferOption]


@router.get(
    "/direct",
    response_model=DirectRouteResponse,
    summary="Search Direct BMTC Bus Routes",
    description="Find direct scheduled bus routes between two BMTC stops using pre-indexed GTFS patterns.",
)
def get_direct_routes(
    from_stop_id: str = Query(..., description="BMTC origin stop ID (e.g. '5zunAhWl')"),
    to_stop_id: str = Query(..., description="BMTC destination stop ID (e.g. 'Bv2Ha4s7')"),
    day: Optional[str] = Query(None, description="Optional service day filter: monday through sunday"),
    departure_after: Optional[str] = Query(None, description="Optional earliest departure time (HH:MM:SS or HH:MM)"),
    trip_limit_per_route: int = Query(5, ge=1, le=25, description="Maximum scheduled trips to return per route option"),
) -> DirectRouteResponse:
    """Execute parameterized direct route search between origin and destination stops."""
    orig_id = from_stop_id.strip()
    dest_id = to_stop_id.strip()

    # 1. Validation: Same stop
    if orig_id == dest_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Starting location and destination cannot be the same stop.",
        )

    # 2. Validation: Day of week
    day_col = None
    if day is not None and isinstance(day, str):
        cleaned_day = day.strip().lower()
        if cleaned_day not in VALID_DAYS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid day parameter '{day}'. Must be one of: {', '.join(sorted(VALID_DAYS))}.",
            )
        day_col = cleaned_day

    # 3. Validation: Departure time filter
    departure_seconds = None
    filter_departure_str = None
    if departure_after is not None and isinstance(departure_after, str):
        filter_departure_str = departure_after.strip()
        try:
            departure_seconds = parse_gtfs_time_to_seconds(filter_departure_str)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(e),
            )

    limit_val = trip_limit_per_route if isinstance(trip_limit_per_route, int) else 5

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()

            # 4. Resolve stop details & verify stop existence
            cursor.execute(
                "SELECT stop_id, stop_name, stop_lat, stop_lon FROM stops WHERE stop_id IN (?, ?);",
                (orig_id, dest_id),
            )
            stop_rows = {row["stop_id"]: row for row in cursor.fetchall()}

            if orig_id not in stop_rows:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Origin stop ID '{orig_id}' not found in BMTC dataset.",
                )
            if dest_id not in stop_rows:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Destination stop ID '{dest_id}' not found in BMTC dataset.",
                )

            from_stop = StopDetail(
                stop_id=stop_rows[orig_id]["stop_id"],
                stop_name=stop_rows[orig_id]["stop_name"],
                stop_lat=stop_rows[orig_id]["stop_lat"],
                stop_lon=stop_rows[orig_id]["stop_lon"],
            )
            to_stop = StopDetail(
                stop_id=stop_rows[dest_id]["stop_id"],
                stop_name=stop_rows[dest_id]["stop_name"],
                stop_lat=stop_rows[dest_id]["stop_lat"],
                stop_lon=stop_rows[dest_id]["stop_lon"],
            )

            # 5. Direct pattern query using idx_pattern_stops_lookup
            pattern_query = """
            SELECT 
                r.route_id,
                r.route_short_name,
                r.route_long_name,
                tp.pattern_id,
                tp.direction_id,
                tp.stop_count AS pattern_stop_count,
                ps_orig.stop_sequence AS source_sequence,
                ps_dest.stop_sequence AS destination_sequence,
                (ps_dest.stop_sequence - ps_orig.stop_sequence - 1) AS stops_between
            FROM pattern_stops ps_orig
            JOIN pattern_stops ps_dest 
                ON ps_orig.pattern_id = ps_dest.pattern_id
            JOIN trip_patterns tp 
                ON ps_orig.pattern_id = tp.pattern_id
            JOIN routes r 
                ON tp.route_id = r.route_id
            WHERE ps_orig.stop_id = ? 
              AND ps_dest.stop_id = ?
              AND ps_dest.stop_sequence > ps_orig.stop_sequence
            ORDER BY stops_between ASC, r.route_short_name ASC;
            """
            cursor.execute(pattern_query, (orig_id, dest_id))
            matched_patterns = cursor.fetchall()

            if not matched_patterns:
                return DirectRouteResponse(
                    from_stop=from_stop,
                    to_stop=to_stop,
                    total_options=0,
                    filter_day=day_col,
                    filter_departure_after=filter_departure_str,
                    options=[],
                )

            # Recheck the ordered stop list directly. This keeps the direction rule
            # explicit even if a future query refactor changes the join semantics.
            verified_patterns = []
            for pat in matched_patterns:
                cursor.execute(
                    """SELECT stop_id FROM pattern_stops WHERE pattern_id = ?
                       AND stop_sequence IN (?, ?) ORDER BY stop_sequence""",
                    (pat["pattern_id"], pat["source_sequence"], pat["destination_sequence"]),
                )
                pair = [row["stop_id"] for row in cursor.fetchall()]
                if pair == [orig_id, dest_id]:
                    verified_patterns.append(pat)
            matched_patterns = verified_patterns

            if not matched_patterns:
                return DirectRouteResponse(
                    from_stop=from_stop,
                    to_stop=to_stop,
                    total_options=0,
                    filter_day=day_col,
                    filter_departure_after=filter_departure_str,
                    options=[],
                )

            # 6. Retrieve intermediate stops and trip schedules for each matched option
            route_options: list[DirectRouteOption] = []

            for pat in matched_patterns:
                pattern_id = pat["pattern_id"]
                source_seq = pat["source_sequence"]
                dest_seq = pat["destination_sequence"]
                stops_between_count = pat["stops_between"]

                # 6a. Intermediate stops
                intermediate_stops: list[IntermediateStop] = []
                if stops_between_count > 0:
                    interm_query = """
                    SELECT 
                        ps.stop_sequence,
                        s.stop_id,
                        s.stop_name,
                        s.stop_lat,
                        s.stop_lon
                    FROM pattern_stops ps
                    JOIN stops s ON ps.stop_id = s.stop_id
                    WHERE ps.pattern_id = ?
                      AND ps.stop_sequence > ?
                      AND ps.stop_sequence < ?
                    ORDER BY ps.stop_sequence ASC;
                    """
                    cursor.execute(interm_query, (pattern_id, source_seq, dest_seq))
                    for istop in cursor.fetchall():
                        intermediate_stops.append(
                            IntermediateStop(
                                stop_id=istop["stop_id"],
                                stop_name=istop["stop_name"],
                                stop_sequence=istop["stop_sequence"],
                                stop_lat=istop["stop_lat"],
                                stop_lon=istop["stop_lon"],
                            )
                        )

                # 6b. Scheduled trips
                trip_query_clauses = [
                    "t.pattern_id = ?",
                ]
                trip_query_params: list = [source_seq, dest_seq, pattern_id]

                if day_col:
                    trip_query_clauses.append(f"c.{day_col} = 1")

                if departure_seconds is not None:
                    trip_query_clauses.append("st_orig.departure_seconds >= ?")
                    trip_query_params.append(departure_seconds)
                    trip_query_clauses.append("st_orig.departure_seconds <= ?")
                    trip_query_params.append(departure_seconds + 3 * 60 * 60)

                where_sql = " AND ".join(trip_query_clauses)

                # Count total matching trips
                count_sql = f"""
                SELECT COUNT(*) AS total
                FROM trips t
                JOIN calendar c ON t.service_id = c.service_id
                JOIN stop_times st_orig 
                    ON t.trip_id = st_orig.trip_id AND st_orig.stop_sequence = ?
                JOIN stop_times st_dest 
                    ON t.trip_id = st_dest.trip_id AND st_dest.stop_sequence = ?
                WHERE {where_sql};
                """
                cursor.execute(count_sql, trip_query_params)
                total_trips = cursor.fetchone()["total"]

                # Retrieve limited sample of trips
                trips_sql = f"""
                SELECT 
                    t.trip_id,
                    t.service_id,
                    t.trip_headsign,
                    st_orig.departure_time_text AS raw_dep_time,
                    st_orig.departure_seconds AS dep_seconds,
                    st_dest.arrival_time_text AS raw_arr_time,
                    st_dest.arrival_seconds AS arr_seconds,
                    ROUND((st_dest.arrival_seconds - st_orig.departure_seconds) / 60.0, 1) AS duration_minutes
                FROM trips t
                JOIN calendar c ON t.service_id = c.service_id
                JOIN stop_times st_orig 
                    ON t.trip_id = st_orig.trip_id AND st_orig.stop_sequence = ?
                JOIN stop_times st_dest 
                    ON t.trip_id = st_dest.trip_id AND st_dest.stop_sequence = ?
                WHERE {where_sql}
                ORDER BY st_orig.departure_seconds ASC
                LIMIT ?;
                """
                cursor.execute(trips_sql, trip_query_params + [limit_val])

                trips_list: list[ScheduledTrip] = []
                for tr in cursor.fetchall():
                    raw_dep, norm_dep, dep_offset = format_seconds_to_gtfs_time(
                        tr["dep_seconds"], tr["raw_dep_time"]
                    )
                    raw_arr, norm_arr, arr_offset = format_seconds_to_gtfs_time(
                        tr["arr_seconds"], tr["raw_arr_time"]
                    )
                    trips_list.append(
                        ScheduledTrip(
                            trip_id=tr["trip_id"],
                            service_id=tr["service_id"],
                            trip_headsign=tr["trip_headsign"],
                            raw_departure_time=raw_dep,
                            normalized_departure_time=norm_dep,
                            departure_day_offset=dep_offset,
                            raw_arrival_time=raw_arr,
                            normalized_arrival_time=norm_arr,
                            arrival_day_offset=arr_offset,
                            duration_minutes=tr["duration_minutes"],
                        )
                    )

                route_options.append(
                    DirectRouteOption(
                        route_id=pat["route_id"],
                        route_short_name=pat["route_short_name"],
                        route_long_name=pat["route_long_name"],
                        pattern_id=pat["pattern_id"],
                        direction_id=pat["direction_id"],
                        source_sequence=source_seq,
                        destination_sequence=dest_seq,
                        stops_between=stops_between_count,
                        pattern_stop_count=pat["pattern_stop_count"],
                        intermediate_stops=intermediate_stops,
                        trips=trips_list,
                        total_trips_matched=total_trips,
                    )
                )

            return DirectRouteResponse(
                from_stop=from_stop,
                to_stop=to_stop,
                total_options=len(route_options),
                filter_day=day_col,
                filter_departure_after=filter_departure_str,
                options=route_options,
            )

    except HTTPException:
        raise
    except sqlite3.Error as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database query error while searching direct routes.",
        )


@router.get(
    "/transfer",
    response_model=TransferRouteResponse,
    summary="Search One-Transfer BMTC Bus Routes",
    description="Find schedule-aware one-transfer bus routes between two BMTC stops using GTFS patterns and trip timings.",
)
def get_transfer_routes(
    from_stop_id: str = Query(..., description="BMTC origin stop ID (e.g. '3GQJEct5')"),
    to_stop_id: str = Query(..., description="BMTC destination stop ID (e.g. '7NXqKVZS')"),
    day: Optional[str] = Query(None, description="Optional service day filter: monday through sunday"),
    departure_after: Optional[str] = Query(None, description="Optional earliest departure time (HH:MM:SS or HH:MM)"),
    min_transfer_minutes: int = Query(5, ge=1, le=120, description="Minimum transfer buffer in minutes (default: 5)"),
    max_transfer_minutes: int = Query(45, ge=1, le=240, description="Maximum transfer wait in minutes (default: 45)"),
    limit: int = Query(5, ge=1, le=20, description="Maximum transfer options to return (default: 5, max: 20)"),
) -> TransferRouteResponse:
    """Execute parameterized schedule-aware one-transfer route search between origin and destination stops."""
    orig_id = from_stop_id.strip() if isinstance(from_stop_id, str) else ""
    dest_id = to_stop_id.strip() if isinstance(to_stop_id, str) else ""

    # 1. Validation: Empty or same stop
    if not orig_id or not dest_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Origin and destination stop IDs are required.",
        )
    if orig_id == dest_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Starting location and destination cannot be the same stop.",
        )

    # 2. Validation: Transfer minutes and limits
    min_xfer = min_transfer_minutes if isinstance(min_transfer_minutes, int) else 5
    max_xfer = max_transfer_minutes if isinstance(max_transfer_minutes, int) else 45
    limit_val = limit if isinstance(limit, int) else 5

    if min_xfer < 1 or max_xfer < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Transfer minutes must be positive integers.",
        )
    if min_xfer > max_xfer:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"min_transfer_minutes ({min_xfer}) cannot exceed max_transfer_minutes ({max_xfer}).",
        )
    if limit_val < 1 or limit_val > 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"limit ({limit_val}) must be between 1 and 20.",
        )

    # 3. Validation: Day of week
    day_col = None
    if day is not None and isinstance(day, str):
        cleaned_day = day.strip().lower()
        if cleaned_day not in VALID_DAYS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Invalid day parameter '{day}'. Must be one of: {', '.join(sorted(VALID_DAYS))}.",
            )
        day_col = cleaned_day

    # 4. Validation: Departure time filter
    departure_seconds = None
    filter_departure_str = None
    if departure_after is not None and isinstance(departure_after, str):
        filter_departure_str = departure_after.strip()
        try:
            departure_seconds = parse_gtfs_time_to_seconds(filter_departure_str)
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(e),
            )

    min_wait_sec = min_xfer * 60
    max_wait_sec = max_xfer * 60

    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()

            # 5. Resolve stops & verify existence
            cursor.execute(
                "SELECT stop_id, stop_name, stop_lat, stop_lon FROM stops WHERE stop_id IN (?, ?);",
                (orig_id, dest_id),
            )
            stop_rows = {row["stop_id"]: row for row in cursor.fetchall()}

            if orig_id not in stop_rows:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Origin stop ID '{orig_id}' not found in BMTC dataset.",
                )
            if dest_id not in stop_rows:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Destination stop ID '{dest_id}' not found in BMTC dataset.",
                )

            from_stop = StopDetail(
                stop_id=stop_rows[orig_id]["stop_id"],
                stop_name=stop_rows[orig_id]["stop_name"],
                stop_lat=stop_rows[orig_id]["stop_lat"],
                stop_lon=stop_rows[orig_id]["stop_lon"],
            )
            to_stop = StopDetail(
                stop_id=stop_rows[dest_id]["stop_id"],
                stop_name=stop_rows[dest_id]["stop_name"],
                stop_lat=stop_rows[dest_id]["stop_lat"],
                stop_lon=stop_rows[dest_id]["stop_lon"],
            )

            # 6. Build transfer query with materialized CTEs and indexed seeks
            query_params: list = [orig_id, dest_id, min_wait_sec, max_wait_sec]

            if day_col:
                calendar_join_1 = f"JOIN calendar c1 ON t1.service_id = c1.service_id AND c1.{day_col} = 1"
                calendar_join_2 = f"JOIN calendar c2 ON t2.service_id = c2.service_id AND c2.{day_col} = 1"
                day_where_clause = ""
            else:
                calendar_join_1 = "JOIN calendar c1 ON t1.service_id = c1.service_id"
                calendar_join_2 = "JOIN calendar c2 ON t2.service_id = c2.service_id"
                day_where_clause = """
                  AND (
                      (c1.monday = 1 AND c2.monday = 1) OR
                      (c1.tuesday = 1 AND c2.tuesday = 1) OR
                      (c1.wednesday = 1 AND c2.wednesday = 1) OR
                      (c1.thursday = 1 AND c2.thursday = 1) OR
                      (c1.friday = 1 AND c2.friday = 1) OR
                      (c1.saturday = 1 AND c2.saturday = 1) OR
                      (c1.sunday = 1 AND c2.sunday = 1)
                  )
                """

            dep_after_clause = ""
            if departure_seconds is not None:
                dep_after_clause = "AND st_orig.departure_seconds BETWEEN ? AND ?"
                query_params.extend((departure_seconds, departure_seconds + 3 * 60 * 60))

            transfer_sql = f"""
            WITH leg1_pat AS MATERIALIZED (
                SELECT ps_orig.pattern_id, ps_orig.stop_sequence AS orig_seq,
                       ps_xfer.stop_id AS xfer_stop_id, ps_xfer.stop_sequence AS xfer1_seq,
                       (ps_xfer.stop_sequence - ps_orig.stop_sequence - 1) AS leg1_stops
                FROM pattern_stops ps_orig
                JOIN pattern_stops ps_xfer
                    ON ps_orig.pattern_id = ps_xfer.pattern_id
                WHERE ps_orig.stop_id = ?
                  AND ps_xfer.stop_sequence > ps_orig.stop_sequence
            ),
            leg2_pat AS MATERIALIZED (
                SELECT ps_dest.pattern_id, ps_dest.stop_sequence AS dest_seq,
                       ps_xfer.stop_id AS xfer_stop_id, ps_xfer.stop_sequence AS xfer2_seq,
                       (ps_dest.stop_sequence - ps_xfer.stop_sequence - 1) AS leg2_stops
                FROM pattern_stops ps_dest
                JOIN pattern_stops ps_xfer
                    ON ps_dest.pattern_id = ps_xfer.pattern_id
                WHERE ps_dest.stop_id = ?
                  AND ps_xfer.stop_sequence < ps_dest.stop_sequence
            ),
            candidate_pairs AS MATERIALIZED (
                SELECT
                    l1.pattern_id AS pat1_id,
                    l1.orig_seq,
                    l1.xfer1_seq,
                    l1.leg1_stops,
                    l2.pattern_id AS pat2_id,
                    l2.xfer2_seq,
                    l2.dest_seq,
                    l2.leg2_stops,
                    l1.xfer_stop_id
                FROM leg1_pat l1
                JOIN leg2_pat l2 ON l1.xfer_stop_id = l2.xfer_stop_id
            )
            SELECT
                cp.xfer_stop_id,
                s_xfer.stop_name AS xfer_stop_name,
                s_xfer.stop_lat AS xfer_stop_lat,
                s_xfer.stop_lon AS xfer_stop_lon,

                r1.route_id AS r1_id,
                r1.route_short_name AS r1_name,
                r1.route_long_name AS r1_long,
                tp1.pattern_id AS pat1_id,
                tp1.direction_id AS dir1,
                t1.trip_id AS trip1_id,
                t1.service_id AS s1_id,
                t1.trip_headsign AS headsign1,
                st_orig.departure_time_text AS dep1_text,
                st_orig.departure_seconds AS dep1_sec,
                st_xfer1.arrival_time_text AS arr1_text,
                st_xfer1.arrival_seconds AS arr1_sec,
                cp.orig_seq,
                cp.xfer1_seq,
                cp.leg1_stops,

                r2.route_id AS r2_id,
                r2.route_short_name AS r2_name,
                r2.route_long_name AS r2_long,
                tp2.pattern_id AS pat2_id,
                tp2.direction_id AS dir2,
                t2.trip_id AS trip2_id,
                t2.service_id AS s2_id,
                t2.trip_headsign AS headsign2,
                st_xfer2.departure_time_text AS dep2_text,
                st_xfer2.departure_seconds AS dep2_sec,
                st_dest.arrival_time_text AS arr2_text,
                st_dest.arrival_seconds AS arr2_sec,
                cp.xfer2_seq,
                cp.dest_seq,
                cp.leg2_stops,

                (st_xfer2.departure_seconds - st_xfer1.arrival_seconds) AS wait_seconds,
                (st_dest.arrival_seconds - st_orig.departure_seconds) AS journey_seconds
            FROM candidate_pairs cp
            JOIN stops s_xfer ON cp.xfer_stop_id = s_xfer.stop_id
            JOIN trip_patterns tp1 ON cp.pat1_id = tp1.pattern_id
            JOIN routes r1 ON tp1.route_id = r1.route_id
            JOIN trips t1 ON cp.pat1_id = t1.pattern_id
            {calendar_join_1}
            JOIN stop_times st_orig ON t1.trip_id = st_orig.trip_id AND st_orig.stop_sequence = cp.orig_seq
            JOIN stop_times st_xfer1 ON t1.trip_id = st_xfer1.trip_id AND st_xfer1.stop_sequence = cp.xfer1_seq

            JOIN trip_patterns tp2 ON cp.pat2_id = tp2.pattern_id
            JOIN routes r2 ON tp2.route_id = r2.route_id
            JOIN trips t2 ON cp.pat2_id = t2.pattern_id
            {calendar_join_2}
            JOIN stop_times st_xfer2 ON t2.trip_id = st_xfer2.trip_id AND st_xfer2.stop_sequence = cp.xfer2_seq
            JOIN stop_times st_dest ON t2.trip_id = st_dest.trip_id AND st_dest.stop_sequence = cp.dest_seq

            WHERE (st_xfer2.departure_seconds - st_xfer1.arrival_seconds) >= ?
              AND (st_xfer2.departure_seconds - st_xfer1.arrival_seconds) <= ?
              {dep_after_clause}
              {day_where_clause}
            ORDER BY journey_seconds ASC, wait_seconds ASC, st_orig.departure_seconds ASC;
            """
            cursor.execute(transfer_sql, query_params)

            seen_trip_pairs: set[tuple[str, str]] = set()
            deduplicated_options: list[TransferOption] = []

            for row in cursor.fetchall():
                trip_pair_key = (row["trip1_id"], row["trip2_id"])
                if trip_pair_key in seen_trip_pairs:
                    continue
                seen_trip_pairs.add(trip_pair_key)

                raw_dep1, norm_dep1, dep1_offset = format_seconds_to_gtfs_time(
                    row["dep1_sec"], row["dep1_text"]
                )
                raw_arr1, norm_arr1, arr1_offset = format_seconds_to_gtfs_time(
                    row["arr1_sec"], row["arr1_text"]
                )
                raw_dep2, norm_dep2, dep2_offset = format_seconds_to_gtfs_time(
                    row["dep2_sec"], row["dep2_text"]
                )
                raw_arr2, norm_arr2, arr2_offset = format_seconds_to_gtfs_time(
                    row["arr2_sec"], row["arr2_text"]
                )

                leg1_duration = round((row["arr1_sec"] - row["dep1_sec"]) / 60.0, 1)
                leg2_duration = round((row["arr2_sec"] - row["dep2_sec"]) / 60.0, 1)
                wait_minutes = round(row["wait_seconds"] / 60.0, 1)
                total_journey_minutes = round(row["journey_seconds"] / 60.0, 1)

                leg1 = TransferLeg(
                    route_id=row["r1_id"],
                    route_short_name=row["r1_name"],
                    route_long_name=row["r1_long"],
                    pattern_id=row["pat1_id"],
                    direction_id=row["dir1"],
                    source_sequence=row["orig_seq"],
                    destination_sequence=row["xfer1_seq"],
                    stops_between=row["leg1_stops"],
                    trip_id=row["trip1_id"],
                    service_id=row["s1_id"],
                    trip_headsign=row["headsign1"],
                    raw_departure_time=raw_dep1,
                    normalized_departure_time=norm_dep1,
                    departure_day_offset=dep1_offset,
                    raw_arrival_time=raw_arr1,
                    normalized_arrival_time=norm_arr1,
                    arrival_day_offset=arr1_offset,
                    duration_minutes=leg1_duration,
                )

                leg2 = TransferLeg(
                    route_id=row["r2_id"],
                    route_short_name=row["r2_name"],
                    route_long_name=row["r2_long"],
                    pattern_id=row["pat2_id"],
                    direction_id=row["dir2"],
                    source_sequence=row["xfer2_seq"],
                    destination_sequence=row["dest_seq"],
                    stops_between=row["leg2_stops"],
                    trip_id=row["trip2_id"],
                    service_id=row["s2_id"],
                    trip_headsign=row["headsign2"],
                    raw_departure_time=raw_dep2,
                    normalized_departure_time=norm_dep2,
                    departure_day_offset=dep2_offset,
                    raw_arrival_time=raw_arr2,
                    normalized_arrival_time=norm_arr2,
                    arrival_day_offset=arr2_offset,
                    duration_minutes=leg2_duration,
                )

                transfer_stop = StopDetail(
                    stop_id=row["xfer_stop_id"],
                    stop_name=row["xfer_stop_name"],
                    stop_lat=row["xfer_stop_lat"],
                    stop_lon=row["xfer_stop_lon"],
                )

                deduplicated_options.append(
                    TransferOption(
                        transfer_stop=transfer_stop,
                        transfer_wait_minutes=wait_minutes,
                        total_journey_minutes=total_journey_minutes,
                        leg1=leg1,
                        leg2=leg2,
                    )
                )

            total_matched = len(deduplicated_options)
            returned_options = deduplicated_options[:limit_val]

            return TransferRouteResponse(
                from_stop=from_stop,
                to_stop=to_stop,
                total_options=total_matched,
                filter_day=day_col,
                filter_departure_after=filter_departure_str,
                min_transfer_minutes=min_xfer,
                max_transfer_minutes=max_xfer,
                options=returned_options,
            )

    except HTTPException:
        raise
    except sqlite3.Error as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database query error while searching transfer routes.",
        )


@router.get(
    "/two-transfer",
    response_model=TwoTransferSearchResult,
    summary="Search Two-Transfer BMTC Bus Routes",
    description=(
        "Find bounded schedule-aware two-transfer (three-leg) bus routes between two BMTC stops "
        "using cached pattern topology and per-round SQL batching."
    ),
)
def get_two_transfer_routes(
    from_stop_id: str = Query(..., description="BMTC origin stop ID (e.g. '3GQJEct5')"),
    to_stop_id: str = Query(..., description="BMTC destination stop ID (e.g. '7NXqKVZS')"),
    day: Optional[str] = Query(None, description="Optional service day filter: monday through sunday"),
    departure_after: Optional[str] = Query(
        None,
        description="Optional earliest departure time (HH:MM:SS or HH:MM, defaults to 06:00:00)",
    ),
    min_transfer_minutes: int = Query(5, ge=1, le=120, description="Minimum transfer wait in minutes (default: 5)"),
    max_transfer_minutes: int = Query(45, ge=1, le=240, description="Maximum transfer wait in minutes (default: 45)"),
    limit: int = Query(5, ge=1, le=10, description="Maximum two-transfer options to return (default: 5, max: 10)"),
) -> TwoTransferSearchResult:
    """Execute bounded three-round two-transfer route search between origin and destination stops."""
    return search_two_transfer_routes(
        from_stop_id=from_stop_id,
        to_stop_id=to_stop_id,
        day=day,
        departure_after=departure_after,
        min_transfer_minutes=min_transfer_minutes,
        max_transfer_minutes=max_transfer_minutes,
        limit=limit,
    )


class RouteCatalogItem(BaseModel):
    route_id: str
    route_short_name: str
    route_long_name: str
    route_desc: Optional[str] = None
    start_stop_name: Optional[str] = None
    end_stop_name: Optional[str] = None
    pattern_count: int = 0
    max_stops: Optional[int] = None


class RouteCatalogResponse(BaseModel):
    total_routes: int
    limit: int
    offset: int
    routes: list[RouteCatalogItem]


@router.get(
    "",
    response_model=RouteCatalogResponse,
    summary="List BMTC Routes Catalog",
    description="Browse and filter available BMTC bus routes from the read-only GTFS database.",
)
def list_routes_catalog(
    q: Optional[str] = Query(None, description="Filter by route number, route name, or description"),
    limit: int = Query(24, ge=1, le=100, description="Maximum routes to return (default: 24, max: 100)"),
    offset: int = Query(0, ge=0, description="Pagination offset (default: 0)"),
) -> RouteCatalogResponse:
    """Return paginated BMTC routes with starting/ending stops and pattern metadata."""
    cleaned_q = q.strip() if q else ""
    try:
        with get_db_connection() as conn:
            where_sql = ""
            params: list[object] = []
            if cleaned_q:
                like_val = f"%{cleaned_q}%"
                where_sql = (
                    "WHERE r.route_short_name LIKE ? "
                    "OR r.route_long_name LIKE ? "
                    "OR COALESCE(r.route_desc, '') LIKE ?"
                )
                params = [like_val, like_val, like_val]

            total_row = conn.execute(
                f"SELECT COUNT(*) AS cnt FROM routes r {where_sql}",
                params,
            ).fetchone()
            total_routes = int(total_row["cnt"]) if total_row else 0

            rows = conn.execute(
                f"""
                SELECT
                    r.route_id,
                    r.route_short_name,
                    r.route_long_name,
                    r.route_desc,
                    COUNT(tp.pattern_id) AS pattern_count,
                    MAX(tp.stop_count) AS max_stops,
                    COALESCE(
                        MAX(CASE WHEN tp.direction_id = 0 THEN s_orig.stop_name END),
                        MIN(s_orig.stop_name)
                    ) AS start_stop_name,
                    COALESCE(
                        MAX(CASE WHEN tp.direction_id = 0 THEN s_dest.stop_name END),
                        MIN(s_dest.stop_name)
                    ) AS end_stop_name
                FROM routes r
                LEFT JOIN trip_patterns tp ON tp.route_id = r.route_id
                LEFT JOIN stops s_orig ON s_orig.stop_id = tp.origin_stop_id
                LEFT JOIN stops s_dest ON s_dest.stop_id = tp.destination_stop_id
                {where_sql}
                GROUP BY r.route_id
                ORDER BY r.route_short_name ASC, r.route_id ASC
                LIMIT ? OFFSET ?
                """,
                [*params, limit, offset],
            ).fetchall()

            items = [
                RouteCatalogItem(
                    route_id=row["route_id"],
                    route_short_name=row["route_short_name"],
                    route_long_name=row["route_long_name"],
                    route_desc=row["route_desc"],
                    start_stop_name=row["start_stop_name"],
                    end_stop_name=row["end_stop_name"],
                    pattern_count=int(row["pattern_count"] or 0),
                    max_stops=int(row["max_stops"]) if row["max_stops"] is not None else None,
                )
                for row in rows
            ]

        return RouteCatalogResponse(
            total_routes=total_routes,
            limit=limit,
            offset=offset,
            routes=items,
        )
    except sqlite3.Error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database query error while listing BMTC routes.",
        )


@router.get(
    "/{route_id}/crowd",
    response_model=CrowdPredictionResponse,
    summary="Estimate Crowd for a BMTC Route",
    description="Return a static GTFS schedule-based crowd estimate for a route at a requested time.",
)
def get_route_crowd_estimate(
    route_id: str,
    departure_time: str = Query(..., description="Local departure time (HH:MM or HH:MM:SS)"),
    day: Optional[str] = Query(None, description="Service weekday"),
) -> CrowdPredictionResponse:
    """Estimate route crowd at its representative GTFS origin stop."""
    try:
        with get_db_connection() as conn:
            row = conn.execute(
                """SELECT tp.origin_stop_id FROM trip_patterns tp
                   WHERE tp.route_id = ?
                   ORDER BY tp.direction_id ASC, tp.pattern_id ASC LIMIT 1""",
                (route_id,),
            ).fetchone()
    except sqlite3.Error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database query error while finding the route origin stop.",
        )

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Route was not found in the GTFS catalog.",
        )

    return predict_crowd_baseline(
        stop_id=row["origin_stop_id"],
        departure_time=departure_time,
        day=day,
        route_id=route_id,
    )
