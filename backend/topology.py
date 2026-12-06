"""Read-only, immutable in-memory GTFS pattern topology cache for BMTC routing."""

from collections import defaultdict
from contextlib import AbstractContextManager
from dataclasses import dataclass
import sqlite3
import threading
import time
from types import MappingProxyType
from typing import Callable, Mapping, Optional

from backend.database import get_db_connection

WEEKDAY_COLUMNS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)


@dataclass(frozen=True, slots=True)
class StopInfo:
    """Immutable stop metadata."""

    stop_id: str
    stop_name: str
    stop_lat: float
    stop_lon: float


@dataclass(frozen=True, slots=True)
class PatternMeta:
    """Immutable pattern and route metadata."""

    pattern_id: str
    route_id: str
    route_short_name: str
    route_long_name: Optional[str]
    direction_id: int
    origin_stop_id: str
    destination_stop_id: str
    stop_count: int


@dataclass(frozen=True, slots=True)
class TopologyCache:
    """Immutable in-memory GTFS network topology without stop_times."""

    stop_to_patterns: Mapping[str, tuple[tuple[str, int], ...]]
    pattern_stops: Mapping[str, tuple[tuple[str, int], ...]]
    pattern_meta: Mapping[str, PatternMeta]
    stop_meta: Mapping[str, StopInfo]
    service_masks: Mapping[str, int]
    load_duration_ms: float


_cache_lock = threading.Lock()
_topology_cache: Optional[TopologyCache] = None


def _build_weekday_mask(row: sqlite3.Row) -> int:
    """Encode calendar weekday flags (monday..sunday) into a 7-bit integer mask."""
    mask = 0
    for bit_idx, col_name in enumerate(WEEKDAY_COLUMNS):
        if row[col_name]:
            mask |= 1 << bit_idx
    return mask


def _load_topology_cache(
    conn_factory: Callable[[], AbstractContextManager[sqlite3.Connection]] = get_db_connection,
) -> TopologyCache:
    """Load topology structures from read-only SQLite tables without touching stop_times."""
    t0 = time.perf_counter()

    with conn_factory() as conn:
        cursor = conn.cursor()

        # 1. Stop metadata
        cursor.execute(
            """
            SELECT stop_id, stop_name, stop_lat, stop_lon
            FROM stops
            ORDER BY stop_id ASC;
            """
        )
        stop_meta_dict: dict[str, StopInfo] = {
            row["stop_id"]: StopInfo(
                stop_id=row["stop_id"],
                stop_name=row["stop_name"],
                stop_lat=row["stop_lat"],
                stop_lon=row["stop_lon"],
            )
            for row in cursor.fetchall()
        }

        # 2. Pattern and route metadata
        cursor.execute(
            """
            SELECT
                tp.pattern_id,
                tp.route_id,
                r.route_short_name,
                r.route_long_name,
                tp.direction_id,
                tp.origin_stop_id,
                tp.destination_stop_id,
                tp.stop_count
            FROM trip_patterns tp
            JOIN routes r ON tp.route_id = r.route_id
            ORDER BY tp.pattern_id ASC;
            """
        )
        pattern_meta_dict: dict[str, PatternMeta] = {
            row["pattern_id"]: PatternMeta(
                pattern_id=row["pattern_id"],
                route_id=row["route_id"],
                route_short_name=row["route_short_name"],
                route_long_name=row["route_long_name"],
                direction_id=row["direction_id"],
                origin_stop_id=row["origin_stop_id"],
                destination_stop_id=row["destination_stop_id"],
                stop_count=row["stop_count"],
            )
            for row in cursor.fetchall()
        }

        # 3. Ordered pattern stops and stop-to-pattern reverse index
        # Preserves repeated stop_ids at distinct stop_sequence positions in loop patterns.
        cursor.execute(
            """
            SELECT pattern_id, stop_id, stop_sequence
            FROM pattern_stops
            ORDER BY pattern_id ASC, stop_sequence ASC;
            """
        )
        pat_stops_builder: dict[str, list[tuple[str, int]]] = defaultdict(list)
        stop_pats_builder: dict[str, list[tuple[str, int]]] = defaultdict(list)

        for row in cursor.fetchall():
            pat_id = row["pattern_id"]
            stop_id = row["stop_id"]
            seq = row["stop_sequence"]
            pat_stops_builder[pat_id].append((stop_id, seq))
            stop_pats_builder[stop_id].append((pat_id, seq))

        pattern_stops_frozen: dict[str, tuple[tuple[str, int], ...]] = {
            pat_id: tuple(stops) for pat_id, stops in pat_stops_builder.items()
        }
        stop_to_patterns_frozen: dict[str, tuple[tuple[str, int], ...]] = {
            stop_id: tuple(sorted(entries, key=lambda item: (item[0], item[1])))
            for stop_id, entries in stop_pats_builder.items()
        }

        # 4. Weekday service masks
        cursor.execute(
            """
            SELECT
                service_id,
                monday, tuesday, wednesday, thursday, friday, saturday, sunday
            FROM calendar
            ORDER BY service_id ASC;
            """
        )
        service_masks_dict: dict[str, int] = {
            row["service_id"]: _build_weekday_mask(row)
            for row in cursor.fetchall()
        }

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return TopologyCache(
        stop_to_patterns=MappingProxyType(stop_to_patterns_frozen),
        pattern_stops=MappingProxyType(pattern_stops_frozen),
        pattern_meta=MappingProxyType(pattern_meta_dict),
        stop_meta=MappingProxyType(stop_meta_dict),
        service_masks=MappingProxyType(service_masks_dict),
        load_duration_ms=elapsed_ms,
    )


def get_topology_cache(
    conn_factory: Callable[[], AbstractContextManager[sqlite3.Connection]] = get_db_connection,
) -> TopologyCache:
    """Return the singleton TopologyCache, initializing it lazily and thread-safely."""
    global _topology_cache
    cached = _topology_cache
    if cached is not None:
        return cached

    with _cache_lock:
        if _topology_cache is None:
            _topology_cache = _load_topology_cache(conn_factory)
        return _topology_cache


def _reset_topology_cache() -> None:
    """Reset the singleton cache (intended for isolated unit tests)."""
    global _topology_cache
    with _cache_lock:
        _topology_cache = None
