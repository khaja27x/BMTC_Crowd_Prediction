"""Direct route search engine and endpoints for BMTC GTFS database."""

from typing import Optional
import re
import sqlite3
from fastapi import APIRouter, Query, HTTPException, status
from pydantic import BaseModel

from backend.database import get_db_connection

router = APIRouter(prefix="/api/routes", tags=["Routes"])

VALID_DAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
TIME_PATTERN = re.compile(r"^(\d+):([0-5]\d)(?::([0-5]\d))?$")


class StopDetail(BaseModel):
    stop_id: str
    stop_name: str
    stop_lat: float
    stop_lon: float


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


def parse_gtfs_time_to_seconds(time_str: str) -> int:
    """Parse GTFS time (HH:MM or HH:MM:SS, where HH can exceed 24) to total seconds.
    
    Raises ValueError on invalid formats or out-of-range minutes/seconds.
    """
    match = TIME_PATTERN.match(time_str.strip())
    if not match:
        raise ValueError(f"Invalid time format: '{time_str}'. Expected HH:MM or HH:MM:SS.")
    hours = int(match.group(1))
    minutes = int(match.group(2))
    seconds = int(match.group(3)) if match.group(3) is not None else 0
    return hours * 3600 + minutes * 60 + seconds


def format_seconds_to_gtfs_time(seconds: int, raw_text: Optional[str] = None) -> tuple[str, str, int]:
    """Convert integer seconds to (raw_time, normalized_time, day_offset).
    
    Preserves raw GTFS hours (even when >= 24) and provides normalized 24h clock with day offset.
    """
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    raw = raw_text if raw_text else f"{hours:02d}:{minutes:02d}:{secs:02d}"
    day_offset = hours // 24
    norm_hours = hours % 24
    normalized = f"{norm_hours:02d}:{minutes:02d}:{secs:02d}"
    return raw, normalized, day_offset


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
