"""Isolated bounded three-round two-transfer route search engine for BMTC."""

from collections import defaultdict
from dataclasses import dataclass
import math
import sqlite3
import time
from typing import Any, Optional, Union
from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from backend.database import get_db_connection
from backend.schemas import (
    StopDetail,
    VALID_DAYS,
    format_seconds_to_gtfs_time,
    parse_gtfs_time_to_seconds,
)
from backend.topology import TopologyCache, get_topology_cache


@dataclass(frozen=True, slots=True)
class TwoTransferConfig:
    """Configurable search bounds and hard caps for two-transfer routing."""

    search_horizon_sec: int = 10800  # 3-hour Round 1 departure window
    batch_size_candidates: int = 100  # <= 500 bind params per VALUES CTE batch
    batch_size_trips: int = 200
    max_patterns_round_1: int = 400
    max_patterns_round_2: int = 700  # <= 7 batches in R2A, reserving >= 7 batches for R2B
    max_trips_per_candidate: int = 50
    max_labels_per_bucket: int = 2
    bucket_size_sec: int = 600  # 10-minute arrival buckets
    max_labels_per_stop: int = 24
    max_candidate_expansions: int = 25000
    max_schedule_rows_per_batch: int = 10000
    max_total_schedule_rows: int = 100000
    max_batches_round_1: int = 10
    max_batches_round_2: int = 14
    max_batches_round_3: int = 8
    soft_time_budget_ms: float = 2000.0
    hard_timeout_ms: float = 2500.0
    progress_handler_steps: int = 10000


DEFAULT_CONFIG = TwoTransferConfig()


class TwoTransferLeg(BaseModel):
    route_id: str
    route_short_name: str
    route_long_name: Optional[str]
    pattern_id: str
    direction_id: int
    boarding_stop: StopDetail
    alighting_stop: StopDetail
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


class TwoTransferOption(BaseModel):
    first_transfer_stop: StopDetail
    first_transfer_wait_minutes: float
    second_transfer_stop: StopDetail
    second_transfer_wait_minutes: float
    total_journey_minutes: float
    leg1: TwoTransferLeg
    leg2: TwoTransferLeg
    leg3: TwoTransferLeg


class TwoTransferSearchResult(BaseModel):
    from_stop: StopDetail
    to_stop: StopDetail
    returned_options_count: int
    total_matched_before_limit: Optional[int] = Field(
        None,
        description="Exact count of valid deduplicated journeys within horizon, or null if truncated/incomplete.",
    )
    total_count_is_exact: bool
    search_completed: bool
    search_truncated: bool
    truncation_reasons: list[str]
    search_horizon_minutes: int
    filter_day: Optional[str] = None
    filter_departure_after: str
    min_transfer_minutes: int
    max_transfer_minutes: int
    options: list[TwoTransferOption]


@dataclass(frozen=True, slots=True)
class _TripBoardRow:
    pattern_id: str
    board_seq: int
    trip_id: str
    service_id: str
    trip_headsign: Optional[str]
    board_dep_sec: int
    board_dep_text: str


@dataclass(frozen=True, slots=True)
class _Round1Label:
    trip1_id: str
    pattern1_id: str
    service1_id: str
    service_mask1: int
    headsign1: Optional[str]
    orig_seq: int
    x1_stop_id: str
    x1_seq: int
    dep1_sec: int
    arr1_sec: int
    dep1_text: str
    arr1_text: str
    elapsed_sec: int


@dataclass(frozen=True, slots=True)
class _Round2Label:
    parent: _Round1Label
    trip2_id: str
    pattern2_id: str
    service2_id: str
    service_mask12: int
    headsign2: Optional[str]
    x1_seq_p2: int
    x2_stop_id: str
    x2_seq: int
    dep2_sec: int
    arr2_sec: int
    dep2_text: str
    arr2_text: str
    wait1_sec: int
    elapsed_sec: int


@dataclass(frozen=True, slots=True)
class _Leg3TripRow:
    pattern_id: str
    x2_seq: int
    dest_seq: int
    trip_id: str
    service_id: str
    trip_headsign: Optional[str]
    x2_dep_sec: int
    x2_dep_text: str
    dest_arr_sec: int
    dest_arr_text: str


@dataclass(frozen=True, slots=True)
class _JourneyCandidate:
    total_sec: int
    total_wait_sec: int
    dep1_sec: int
    trip_triple: tuple[str, str, str]
    option: TwoTransferOption


class _SearchBudget:
    """Tracks per-round SQL batch reservations, global row limits, and soft time budgets."""

    def __init__(self, config: TwoTransferConfig) -> None:
        self.config = config
        self.start_time = time.monotonic()
        self.soft_deadline = self.start_time + (config.soft_time_budget_ms / 1000.0)
        self.hard_deadline = self.start_time + (config.hard_timeout_ms / 1000.0)
        self.total_rows_fetched = 0
        self.batches_by_round: dict[int, int] = {1: 0, 2: 0, 3: 0}
        self.round_limits: dict[int, int] = {
            1: config.max_batches_round_1,
            2: config.max_batches_round_2,
            3: config.max_batches_round_3,
        }
        self.timed_out = False
        self.truncated = False
        self.reasons: set[str] = set()

    @property
    def batches_executed(self) -> int:
        return self.batches_by_round[1] + self.batches_by_round[2] + self.batches_by_round[3]

    def mark_truncated(self, reason: str) -> None:
        self.truncated = True
        self.reasons.add(reason)

    def can_issue_batch(self, round_num: int) -> bool:
        if time.monotonic() >= self.soft_deadline:
            self.mark_truncated("soft_time_budget")
            return False
        if self.batches_by_round[round_num] >= self.round_limits[round_num]:
            self.mark_truncated(f"round{round_num}_batch_cap")
            return False
        if self.total_rows_fetched >= self.config.max_total_schedule_rows:
            self.mark_truncated("global_schedule_row_cap_reached")
            return False
        return True

    def record_batch(self, round_num: int, raw_row_count: int) -> int:
        """Record batch execution for round_num and return rows allowed under caps."""
        self.batches_by_round[round_num] += 1
        allowed = raw_row_count
        if allowed > self.config.max_schedule_rows_per_batch:
            allowed = self.config.max_schedule_rows_per_batch
            self.mark_truncated("schedule_row_cap_reached")

        remaining_global = self.config.max_total_schedule_rows - self.total_rows_fetched
        if allowed > remaining_global:
            allowed = max(0, remaining_global)
            self.mark_truncated("global_schedule_row_cap_reached")

        self.total_rows_fetched += allowed
        return allowed


def _stop_detail_from_cache(stop_id: str, topology: TopologyCache) -> StopDetail:
    info = topology.stop_meta[stop_id]
    return StopDetail(
        stop_id=info.stop_id,
        stop_name=info.stop_name,
        stop_lat=info.stop_lat,
        stop_lon=info.stop_lon,
    )


def build_backward_reach(
    orig_id: str,
    dest_id: str,
    topology: TopologyCache,
) -> dict[str, list[tuple[str, int, int]]]:
    """Build backward reachability map x2_stop_id -> [(p3_id, x2_seq, dest_seq)].

    Preserves all repeated stop occurrences in loop patterns while enforcing x2_seq < dest_seq.
    """
    x2_to_p3: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
    for p3_id, dest_seq in topology.stop_to_patterns.get(dest_id, ()):
        ordered_stops = topology.pattern_stops.get(p3_id)
        if not ordered_stops:
            continue
        min_seq = ordered_stops[0][1]
        if dest_seq <= min_seq:
            continue
        for stop_id, seq in ordered_stops:
            if seq >= dest_seq:
                break
            if stop_id == orig_id or stop_id == dest_id:
                continue
            x2_to_p3[stop_id].append((p3_id, seq, dest_seq))
    return x2_to_p3


def _min_downstream_dist_to_dest(
    pattern_id: str,
    after_seq: int,
    dest_lat: float,
    dest_lon: float,
    topology: TopologyCache,
) -> tuple[int, float]:
    """Return (remaining_stop_count, min_coord_distance_to_dest) after after_seq."""
    remaining = 0
    min_dist = float("inf")
    stop_meta = topology.stop_meta
    for stop_id, seq in topology.pattern_stops.get(pattern_id, ()):
        if seq <= after_seq:
            continue
        remaining += 1
        info = stop_meta.get(stop_id)
        if info is not None:
            dist = math.hypot(info.stop_lat - dest_lat, info.stop_lon - dest_lon)
            if dist < min_dist:
                min_dist = dist
    return remaining, min_dist


def _min_x2_dist_after(
    p2_id: str,
    x1_id: str,
    x1_seq: int,
    orig_id: str,
    x2_to_p3: dict[str, list[tuple[str, int, int]]],
    dest_lat: float,
    dest_lon: float,
    topology: TopologyCache,
) -> Optional[float]:
    """Return min distance to dest among x2 stops reachable on p2_id after x1_seq, or None."""
    min_dist: Optional[float] = None
    stop_meta = topology.stop_meta
    for stop_id, seq in topology.pattern_stops.get(p2_id, ()):
        if seq <= x1_seq:
            continue
        if stop_id == x1_id or stop_id == orig_id:
            continue
        if stop_id in x2_to_p3:
            info = stop_meta.get(stop_id)
            dist = math.hypot(info.stop_lat - dest_lat, info.stop_lon - dest_lon) if info else float("inf")
            if min_dist is None or dist < min_dist:
                min_dist = dist
    return min_dist


def _dominates_r1(a: _Round1Label, b: _Round1Label) -> bool:
    """Lossless dominance for Round 1 labels."""
    return (
        a.arr1_sec == b.arr1_sec
        and a.dep1_sec >= b.dep1_sec
        and (a.service_mask1 & b.service_mask1) == b.service_mask1
    )


def _dominates_r2(a: _Round2Label, b: _Round2Label) -> bool:
    """Lossless dominance for Round 2 labels preserving total_wait tie-breaks."""
    if not (
        a.arr2_sec == b.arr2_sec
        and a.parent.dep1_sec >= b.parent.dep1_sec
        and (a.service_mask12 & b.service_mask12) == b.service_mask12
    ):
        return False
    if a.parent.dep1_sec == b.parent.dep1_sec:
        return a.wait1_sec <= b.wait1_sec
    return True


def _label_sort_key(lbl: Union[_Round1Label, _Round2Label]) -> tuple[int, int, int, int, str]:
    if isinstance(lbl, _Round1Label):
        return (lbl.elapsed_sec, 0, lbl.arr1_sec, -lbl.dep1_sec, lbl.trip1_id)
    return (
        lbl.elapsed_sec,
        lbl.wait1_sec,
        lbl.arr2_sec,
        -lbl.parent.dep1_sec,
        f"{lbl.parent.trip1_id}:{lbl.trip2_id}",
    )


def _label_arr_sec(lbl: Union[_Round1Label, _Round2Label]) -> int:
    return lbl.arr1_sec if isinstance(lbl, _Round1Label) else lbl.arr2_sec


def _insert_label_pruned(
    existing: list[Any],
    new_label: Any,
    config: TwoTransferConfig,
    is_round2: bool,
) -> bool:
    """Insert label using lossless dominance first, then heuristic bucket/stop caps.

    Returns True iff heuristic pruning dropped any label.
    """
    dom_fn = _dominates_r2 if is_round2 else _dominates_r1

    for lbl in existing:
        if dom_fn(lbl, new_label):
            return False

    survivors = [lbl for lbl in existing if not dom_fn(new_label, lbl)]
    survivors.append(new_label)

    # Heuristic 1: Per-bucket cap
    truncated = False
    buckets: dict[int, list[Any]] = defaultdict(list)
    for lbl in survivors:
        b_id = _label_arr_sec(lbl) // config.bucket_size_sec
        buckets[b_id].append(lbl)

    retained_buckets: dict[int, list[Any]] = {}
    for b_id in sorted(buckets.keys()):
        b_list = sorted(buckets[b_id], key=_label_sort_key)
        if len(b_list) > config.max_labels_per_bucket:
            b_list = b_list[: config.max_labels_per_bucket]
            truncated = True
        retained_buckets[b_id] = b_list

    # Heuristic 2: Per-stop cap via round-robin across populated buckets
    total_retained = sum(len(v) for v in retained_buckets.values())
    if total_retained > config.max_labels_per_stop:
        truncated = True
        capped: list[Any] = []
        bucket_ids = sorted(retained_buckets.keys())
        max_depth = max(len(v) for v in retained_buckets.values())
        for depth in range(max_depth):
            round_items = [
                retained_buckets[b_id][depth]
                for b_id in bucket_ids
                if depth < len(retained_buckets[b_id])
            ]
            if len(capped) + len(round_items) <= config.max_labels_per_stop:
                capped.extend(round_items)
            else:
                round_items.sort(key=_label_sort_key)
                needed = config.max_labels_per_stop - len(capped)
                capped.extend(round_items[:needed])
                break
        existing[:] = capped
    else:
        existing[:] = [lbl for b_id in sorted(retained_buckets.keys()) for lbl in retained_buckets[b_id]]

    return truncated


def _fetch_boarding_trips_batched(
    conn: sqlite3.Connection,
    candidates: list[tuple[str, int, int, int]],
    day_col: Optional[str],
    budget: _SearchBudget,
    round_num: int,
) -> list[_TripBoardRow]:
    """Fetch boarding trips for heterogeneous (pat_id, board_seq, min_dep, max_dep) tuples."""
    if not candidates:
        return []

    cursor = conn.cursor()
    day_clause = f"AND cal.{day_col} = 1" if day_col else ""
    results: list[_TripBoardRow] = []
    batch_size = budget.config.batch_size_candidates
    row_limit_probe = budget.config.max_schedule_rows_per_batch + 1

    for idx in range(0, len(candidates), batch_size):
        if not budget.can_issue_batch(round_num):
            break

        batch = candidates[idx : idx + batch_size]
        values_sql = ", ".join("(?, ?, ?, ?)" for _ in batch)
        params: list[Any] = []
        for pat_id, board_seq, min_dep, max_dep in batch:
            params.extend((pat_id, board_seq, min_dep, max_dep))
        params.append(row_limit_probe)

        sql = f"""
        WITH candidates(pat_id, board_seq, min_dep_sec, max_dep_sec) AS (
            VALUES {values_sql}
        )
        SELECT
            c_in.pat_id,
            c_in.board_seq,
            t.trip_id,
            t.service_id,
            t.trip_headsign,
            st_b.departure_seconds AS board_dep_sec,
            st_b.departure_time_text AS board_dep_text
        FROM candidates c_in
        JOIN trips t ON t.pattern_id = c_in.pat_id
        JOIN calendar cal ON cal.service_id = t.service_id
        JOIN stop_times st_b
            ON st_b.trip_id = t.trip_id
           AND st_b.stop_sequence = c_in.board_seq
        WHERE st_b.departure_seconds BETWEEN c_in.min_dep_sec AND c_in.max_dep_sec
          {day_clause}
        ORDER BY c_in.pat_id ASC, c_in.board_seq ASC, st_b.departure_seconds ASC, t.trip_id ASC
        LIMIT ?;
        """
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        allowed = budget.record_batch(round_num, len(rows))
        rows = rows[:allowed]

        per_cand_counts: dict[tuple[str, int], int] = defaultdict(int)
        for row in rows:
            key = (row["pat_id"], row["board_seq"])
            if per_cand_counts[key] >= budget.config.max_trips_per_candidate:
                budget.mark_truncated("trip_cap_reached")
                continue
            per_cand_counts[key] += 1
            results.append(
                _TripBoardRow(
                    pattern_id=row["pat_id"],
                    board_seq=row["board_seq"],
                    trip_id=row["trip_id"],
                    service_id=row["service_id"],
                    trip_headsign=row["trip_headsign"],
                    board_dep_sec=row["board_dep_sec"],
                    board_dep_text=row["board_dep_text"],
                )
            )

    return results


def _compute_viable_r1_occurrences(
    r1_trips: list[_TripBoardRow],
    orig_id: str,
    dest_id: str,
    x2_to_p3: dict[str, list[tuple[str, int, int]]],
    dest_lat: float,
    dest_lon: float,
    topology: TopologyCache,
) -> dict[tuple[str, int], frozenset[int]]:
    """Compute viable downstream x1_seq occurrences per Round 1 (pattern_id, board_seq).

    A downstream occurrence (pattern_id, x1_seq) is viable iff x1_seq > board_seq,
    x1_id not in (orig_id, dest_id), and x1_id has at least one Round 2 pattern
    occurrence reaching x2_to_p3 downstream.
    """
    stop_viable_cache: dict[str, bool] = {}
    viable_by_pat_board: dict[tuple[str, int], frozenset[int]] = {}

    for tr in r1_trips:
        key = (tr.pattern_id, tr.board_seq)
        if key in viable_by_pat_board:
            continue

        viable_seqs: list[int] = []
        for x1_id, x1_seq in topology.pattern_stops.get(tr.pattern_id, ()):
            if x1_seq <= tr.board_seq or x1_id == orig_id or x1_id == dest_id:
                continue
            is_viable = stop_viable_cache.get(x1_id)
            if is_viable is None:
                is_viable = any(
                    _min_x2_dist_after(
                        p2_id, x1_id, p2_x1_seq, orig_id, x2_to_p3, dest_lat, dest_lon, topology
                    )
                    is not None
                    for p2_id, p2_x1_seq in topology.stop_to_patterns.get(x1_id, ())
                )
                stop_viable_cache[x1_id] = is_viable
            if is_viable:
                viable_seqs.append(x1_seq)

        viable_by_pat_board[key] = frozenset(viable_seqs)

    return viable_by_pat_board


def _fetch_r1_downstream_times_batched(
    conn: sqlite3.Connection,
    r1_trips: list[_TripBoardRow],
    viable_by_pat_board: dict[tuple[str, int], frozenset[int]],
    budget: _SearchBudget,
) -> dict[tuple[str, int], tuple[int, str]]:
    """Fetch downstream stop_times bounded by per-batch viable sequence ranges."""
    if not r1_trips:
        return {}

    cursor = conn.cursor()
    arrivals: dict[tuple[str, int], tuple[int, str]] = {}
    batch_size = budget.config.batch_size_trips
    row_limit_probe = budget.config.max_schedule_rows_per_batch + 1

    # Deduplicate trip_ids while preserving conservative [min_viable_seq, max_viable_seq] bounds
    trip_seq_bounds: dict[str, tuple[int, int]] = {}
    for tr in r1_trips:
        viable_seqs = viable_by_pat_board.get((tr.pattern_id, tr.board_seq))
        if not viable_seqs:
            continue
        t_min = min(viable_seqs)
        t_max = max(viable_seqs)
        prev = trip_seq_bounds.get(tr.trip_id)
        if prev is None:
            trip_seq_bounds[tr.trip_id] = (t_min, t_max)
        else:
            trip_seq_bounds[tr.trip_id] = (min(prev[0], t_min), max(prev[1], t_max))

    unique_trips = list(trip_seq_bounds.items())
    for idx in range(0, len(unique_trips), batch_size):
        if not budget.can_issue_batch(1):
            break

        batch = unique_trips[idx : idx + batch_size]
        min_seq = min(bounds[0] for _, bounds in batch)
        max_seq = max(bounds[1] for _, bounds in batch)
        placeholders = ", ".join("?" for _ in batch)
        params: list[Any] = [trip_id for trip_id, _ in batch]
        params.append(min_seq)
        params.append(max_seq)
        params.append(row_limit_probe)

        sql = f"""
        SELECT trip_id, stop_sequence, arrival_seconds, arrival_time_text
        FROM stop_times
        WHERE trip_id IN ({placeholders})
          AND stop_sequence BETWEEN ? AND ?
        ORDER BY trip_id ASC, stop_sequence ASC
        LIMIT ?;
        """
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        allowed = budget.record_batch(1, len(rows))
        for row in rows[:allowed]:
            arrivals[(row["trip_id"], row["stop_sequence"])] = (
                row["arrival_seconds"],
                row["arrival_time_text"],
            )

    return arrivals


def _fetch_r2_target_times_batched(
    conn: sqlite3.Connection,
    r2_trips: list[_TripBoardRow],
    orig_id: str,
    x2_to_p3: dict[str, list[tuple[str, int, int]]],
    topology: TopologyCache,
    budget: _SearchBudget,
) -> dict[tuple[str, int], tuple[int, str]]:
    """Fetch only exact target X2 stop_times for matched Round 2 trips via PK seeks."""
    if not r2_trips:
        return {}

    target_pairs: set[tuple[str, int]] = set()
    for tr in r2_trips:
        for stop_id, seq in topology.pattern_stops.get(tr.pattern_id, ()):
            if seq <= tr.board_seq or stop_id == orig_id:
                continue
            if stop_id in x2_to_p3:
                target_pairs.add((tr.trip_id, seq))

    if not target_pairs:
        return {}

    cursor = conn.cursor()
    arrivals: dict[tuple[str, int], tuple[int, str]] = {}
    sorted_pairs = sorted(target_pairs)
    batch_size = budget.config.batch_size_trips
    row_limit_probe = budget.config.max_schedule_rows_per_batch + 1

    for idx in range(0, len(sorted_pairs), batch_size):
        if not budget.can_issue_batch(2):
            break

        batch = sorted_pairs[idx : idx + batch_size]
        values_sql = ", ".join("(?, ?)" for _ in batch)
        params: list[Any] = []
        for trip_id, seq in batch:
            params.extend((trip_id, seq))
        params.append(row_limit_probe)

        sql = f"""
        WITH targets(trip_id, stop_sequence) AS (
            VALUES {values_sql}
        )
        SELECT st.trip_id, st.stop_sequence, st.arrival_seconds, st.arrival_time_text
        FROM targets tgt
        JOIN stop_times st
            ON st.trip_id = tgt.trip_id
           AND st.stop_sequence = tgt.stop_sequence
        LIMIT ?;
        """
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        allowed = budget.record_batch(2, len(rows))
        for row in rows[:allowed]:
            arrivals[(row["trip_id"], row["stop_sequence"])] = (
                row["arrival_seconds"],
                row["arrival_time_text"],
            )

    return arrivals


def _fetch_leg3_trips_batched(
    conn: sqlite3.Connection,
    candidates: list[tuple[str, int, int, int, int]],
    day_col: Optional[str],
    budget: _SearchBudget,
) -> list[_Leg3TripRow]:
    """Fetch Round 3 trips validating both x2 boarding and destination arrival on the same trip."""
    if not candidates:
        return []

    cursor = conn.cursor()
    day_clause = f"AND cal.{day_col} = 1" if day_col else ""
    results: list[_Leg3TripRow] = []
    batch_size = budget.config.batch_size_candidates
    row_limit_probe = budget.config.max_schedule_rows_per_batch + 1

    for idx in range(0, len(candidates), batch_size):
        if not budget.can_issue_batch(3):
            break

        batch = candidates[idx : idx + batch_size]
        values_sql = ", ".join("(?, ?, ?, ?, ?)" for _ in batch)
        params: list[Any] = []
        for pat_id, x2_seq, dest_seq, min_dep, max_dep in batch:
            params.extend((pat_id, x2_seq, dest_seq, min_dep, max_dep))
        params.append(row_limit_probe)

        sql = f"""
        WITH candidates(pat_id, x2_seq, dest_seq, min_dep_sec, max_dep_sec) AS (
            VALUES {values_sql}
        )
        SELECT
            c_in.pat_id,
            c_in.x2_seq,
            c_in.dest_seq,
            t.trip_id,
            t.service_id,
            t.trip_headsign,
            st_b.departure_seconds AS x2_dep_sec,
            st_b.departure_time_text AS x2_dep_text,
            st_d.arrival_seconds AS dest_arr_sec,
            st_d.arrival_time_text AS dest_arr_text
        FROM candidates c_in
        JOIN trips t ON t.pattern_id = c_in.pat_id
        JOIN calendar cal ON cal.service_id = t.service_id
        JOIN stop_times st_b
            ON st_b.trip_id = t.trip_id
           AND st_b.stop_sequence = c_in.x2_seq
        JOIN stop_times st_d
            ON st_d.trip_id = t.trip_id
           AND st_d.stop_sequence = c_in.dest_seq
        WHERE c_in.x2_seq < c_in.dest_seq
          AND st_b.departure_seconds BETWEEN c_in.min_dep_sec AND c_in.max_dep_sec
          {day_clause}
        ORDER BY c_in.pat_id ASC, c_in.x2_seq ASC, c_in.dest_seq ASC, st_b.departure_seconds ASC, t.trip_id ASC
        LIMIT ?;
        """
        cursor.execute(sql, params)
        rows = cursor.fetchall()
        allowed = budget.record_batch(3, len(rows))
        rows = rows[:allowed]

        per_cand_counts: dict[tuple[str, int, int], int] = defaultdict(int)
        for row in rows:
            key = (row["pat_id"], row["x2_seq"], row["dest_seq"])
            if per_cand_counts[key] >= budget.config.max_trips_per_candidate:
                budget.mark_truncated("trip_cap_reached")
                continue
            per_cand_counts[key] += 1
            results.append(
                _Leg3TripRow(
                    pattern_id=row["pat_id"],
                    x2_seq=row["x2_seq"],
                    dest_seq=row["dest_seq"],
                    trip_id=row["trip_id"],
                    service_id=row["service_id"],
                    trip_headsign=row["trip_headsign"],
                    x2_dep_sec=row["x2_dep_sec"],
                    x2_dep_text=row["x2_dep_text"],
                    dest_arr_sec=row["dest_arr_sec"],
                    dest_arr_text=row["dest_arr_text"],
                )
            )

    return results


def _build_leg(
    route_id: str,
    route_short_name: str,
    route_long_name: Optional[str],
    pattern_id: str,
    direction_id: int,
    boarding_stop: StopDetail,
    alighting_stop: StopDetail,
    source_seq: int,
    dest_seq: int,
    stops_between: int,
    trip_id: str,
    service_id: str,
    trip_headsign: Optional[str],
    dep_sec: int,
    dep_text: str,
    arr_sec: int,
    arr_text: str,
) -> TwoTransferLeg:
    raw_dep, norm_dep, dep_offset = format_seconds_to_gtfs_time(dep_sec, dep_text)
    raw_arr, norm_arr, arr_offset = format_seconds_to_gtfs_time(arr_sec, arr_text)
    return TwoTransferLeg(
        route_id=route_id,
        route_short_name=route_short_name,
        route_long_name=route_long_name,
        pattern_id=pattern_id,
        direction_id=direction_id,
        boarding_stop=boarding_stop,
        alighting_stop=alighting_stop,
        source_sequence=source_seq,
        destination_sequence=dest_seq,
        stops_between=stops_between,
        trip_id=trip_id,
        service_id=service_id,
        trip_headsign=trip_headsign,
        raw_departure_time=raw_dep,
        normalized_departure_time=norm_dep,
        departure_day_offset=dep_offset,
        raw_arrival_time=raw_arr,
        normalized_arrival_time=norm_arr,
        arrival_day_offset=arr_offset,
        duration_minutes=round((arr_sec - dep_sec) / 60.0, 1),
    )


def _count_stops_between(
    pattern_id: str,
    board_seq: int,
    alight_seq: int,
    topology: TopologyCache,
) -> int:
    count = 0
    for _, seq in topology.pattern_stops.get(pattern_id, ()):
        if board_seq < seq < alight_seq:
            count += 1
    return count


def _assemble_journey(
    r2: _Round2Label,
    trip3: _Leg3TripRow,
    wait2_sec: int,
    orig_stop: StopDetail,
    dest_stop: StopDetail,
    topology: TopologyCache,
) -> _JourneyCandidate:
    r1 = r2.parent
    x1_stop = _stop_detail_from_cache(r1.x1_stop_id, topology)
    x2_stop = _stop_detail_from_cache(r2.x2_stop_id, topology)

    pm1 = topology.pattern_meta[r1.pattern1_id]
    pm2 = topology.pattern_meta[r2.pattern2_id]
    pm3 = topology.pattern_meta[trip3.pattern_id]

    leg1 = _build_leg(
        pm1.route_id, pm1.route_short_name, pm1.route_long_name,
        r1.pattern1_id, pm1.direction_id,
        orig_stop, x1_stop,
        r1.orig_seq, r1.x1_seq,
        _count_stops_between(r1.pattern1_id, r1.orig_seq, r1.x1_seq, topology),
        r1.trip1_id, r1.service1_id, r1.headsign1,
        r1.dep1_sec, r1.dep1_text, r1.arr1_sec, r1.arr1_text,
    )
    leg2 = _build_leg(
        pm2.route_id, pm2.route_short_name, pm2.route_long_name,
        r2.pattern2_id, pm2.direction_id,
        x1_stop, x2_stop,
        r2.x1_seq_p2, r2.x2_seq,
        _count_stops_between(r2.pattern2_id, r2.x1_seq_p2, r2.x2_seq, topology),
        r2.trip2_id, r2.service2_id, r2.headsign2,
        r2.dep2_sec, r2.dep2_text, r2.arr2_sec, r2.arr2_text,
    )
    leg3 = _build_leg(
        pm3.route_id, pm3.route_short_name, pm3.route_long_name,
        trip3.pattern_id, pm3.direction_id,
        x2_stop, dest_stop,
        trip3.x2_seq, trip3.dest_seq,
        _count_stops_between(trip3.pattern_id, trip3.x2_seq, trip3.dest_seq, topology),
        trip3.trip_id, trip3.service_id, trip3.trip_headsign,
        trip3.x2_dep_sec, trip3.x2_dep_text, trip3.dest_arr_sec, trip3.dest_arr_text,
    )

    total_sec = trip3.dest_arr_sec - r1.dep1_sec
    total_wait_sec = r2.wait1_sec + wait2_sec

    option = TwoTransferOption(
        first_transfer_stop=x1_stop,
        first_transfer_wait_minutes=round(r2.wait1_sec / 60.0, 1),
        second_transfer_stop=x2_stop,
        second_transfer_wait_minutes=round(wait2_sec / 60.0, 1),
        total_journey_minutes=round(total_sec / 60.0, 1),
        leg1=leg1,
        leg2=leg2,
        leg3=leg3,
    )
    return _JourneyCandidate(
        total_sec=total_sec,
        total_wait_sec=total_wait_sec,
        dep1_sec=r1.dep1_sec,
        trip_triple=(r1.trip1_id, r2.trip2_id, trip3.trip_id),
        option=option,
    )


def _deduplicate_and_sort(candidates: list[_JourneyCandidate]) -> list[TwoTransferOption]:
    """Sort deterministically and keep the best interchange option per (trip1, trip2, trip3)."""
    ordered = sorted(
        candidates,
        key=lambda c: (c.total_sec, c.total_wait_sec, c.dep1_sec, c.trip_triple),
    )
    seen_triples: set[tuple[str, str, str]] = set()
    deduped: list[TwoTransferOption] = []
    for cand in ordered:
        if cand.trip_triple in seen_triples:
            continue
        seen_triples.add(cand.trip_triple)
        deduped.append(cand.option)
    return deduped


def _build_response(
    orig_stop: StopDetail,
    dest_stop: StopDetail,
    deduped_options: list[TwoTransferOption],
    limit_val: int,
    day_col: Optional[str],
    dep_after_str: str,
    min_xfer: int,
    max_xfer: int,
    completed: bool,
    truncated: bool,
    reasons: list[str],
    config: TwoTransferConfig,
) -> TwoTransferSearchResult:
    sliced = deduped_options[:limit_val]
    is_exact = completed and not truncated
    return TwoTransferSearchResult(
        from_stop=orig_stop,
        to_stop=dest_stop,
        returned_options_count=len(sliced),
        total_matched_before_limit=len(deduped_options) if is_exact else None,
        total_count_is_exact=is_exact,
        search_completed=completed,
        search_truncated=truncated,
        truncation_reasons=reasons,
        search_horizon_minutes=config.search_horizon_sec // 60,
        filter_day=day_col,
        filter_departure_after=dep_after_str,
        min_transfer_minutes=min_xfer,
        max_transfer_minutes=max_xfer,
        options=sliced,
    )


def search_two_transfer_routes(
    from_stop_id: str,
    to_stop_id: str,
    day: Optional[str] = None,
    departure_after: Optional[str] = None,
    min_transfer_minutes: int = 5,
    max_transfer_minutes: int = 45,
    limit: int = 5,
    *,
    topology: Optional[TopologyCache] = None,
    conn_factory: Any = get_db_connection,
    config: TwoTransferConfig = DEFAULT_CONFIG,
) -> TwoTransferSearchResult:
    """Execute bounded three-round two-transfer BMTC route search."""
    orig_id = from_stop_id.strip() if isinstance(from_stop_id, str) else ""
    dest_id = to_stop_id.strip() if isinstance(to_stop_id, str) else ""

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

    if min_transfer_minutes < 1 or max_transfer_minutes < 1:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Transfer minutes must be positive integers.",
        )
    if min_transfer_minutes > max_transfer_minutes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"min_transfer_minutes ({min_transfer_minutes}) cannot exceed "
                f"max_transfer_minutes ({max_transfer_minutes})."
            ),
        )
    if limit < 1 or limit > 10:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"limit ({limit}) must be between 1 and 10.",
        )

    day_col: Optional[str] = None
    if day is not None and isinstance(day, str):
        cleaned_day = day.strip().lower()
        if cleaned_day not in VALID_DAYS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid day parameter '{day}'. Must be one of: {', '.join(sorted(VALID_DAYS))}.",
            )
        day_col = cleaned_day

    dep_after_str = departure_after.strip() if isinstance(departure_after, str) and departure_after.strip() else "06:00:00"
    try:
        dep_after_sec = parse_gtfs_time_to_seconds(dep_after_str)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )

    topo = topology if topology is not None else get_topology_cache(conn_factory=conn_factory)
    if orig_id not in topo.stop_meta:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Origin stop ID '{orig_id}' not found in BMTC dataset.",
        )
    if dest_id not in topo.stop_meta:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Destination stop ID '{dest_id}' not found in BMTC dataset.",
        )

    orig_stop = _stop_detail_from_cache(orig_id, topo)
    dest_stop = _stop_detail_from_cache(dest_id, topo)
    min_wait_sec = min_transfer_minutes * 60
    max_wait_sec = max_transfer_minutes * 60

    budget = _SearchBudget(config)
    complete_journeys: list[_JourneyCandidate] = []

    with conn_factory() as conn:
        def _progress_cb() -> int:
            if time.monotonic() >= budget.hard_deadline:
                budget.timed_out = True
                return 1
            return 0

        conn.set_progress_handler(_progress_cb, config.progress_handler_steps)
        try:
            # Step 0: Backward destination reachability
            x2_to_p3 = build_backward_reach(orig_id, dest_id, topo)
            if not x2_to_p3:
                return _build_response(
                    orig_stop, dest_stop, [], limit, day_col, dep_after_str,
                    min_transfer_minutes, max_transfer_minutes,
                    completed=True, truncated=False, reasons=[], config=config,
                )

            # Round 1: Origin -> First Transfer (X1)
            dest_lat, dest_lon = dest_stop.stop_lat, dest_stop.stop_lon
            r1_raw_cands: list[tuple[float, int, str, int]] = []
            for p1_id, orig_seq in topo.stop_to_patterns.get(orig_id, ()):
                ordered = topo.pattern_stops.get(p1_id)
                if not ordered or orig_seq >= ordered[-1][1]:
                    continue
                remaining_stops, min_dist = _min_downstream_dist_to_dest(
                    p1_id, orig_seq, dest_lat, dest_lon, topo
                )
                r1_raw_cands.append((min_dist, remaining_stops, p1_id, orig_seq))

            r1_raw_cands.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
            if len(r1_raw_cands) > config.max_patterns_round_1:
                r1_raw_cands = r1_raw_cands[: config.max_patterns_round_1]
                budget.mark_truncated("round1_pattern_cap")

            if not r1_raw_cands:
                return _build_response(
                    orig_stop, dest_stop, [], limit, day_col, dep_after_str,
                    min_transfer_minutes, max_transfer_minutes,
                    completed=True, truncated=budget.truncated,
                    reasons=sorted(budget.reasons), config=config,
                )

            p1_cands = [
                (p1_id, orig_seq, dep_after_sec, dep_after_sec + config.search_horizon_sec)
                for _, _, p1_id, orig_seq in r1_raw_cands
            ]
            r1_trips = _fetch_boarding_trips_batched(conn, p1_cands, day_col, budget, round_num=1)
            viable_r1_occurrences = _compute_viable_r1_occurrences(
                r1_trips, orig_id, dest_id, x2_to_p3, dest_lat, dest_lon, topo
            )
            r1_trips_viable = [
                tr for tr in r1_trips if viable_r1_occurrences.get((tr.pattern_id, tr.board_seq))
            ]
            r1_arrivals = _fetch_r1_downstream_times_batched(
                conn, r1_trips_viable, viable_r1_occurrences, budget
            )

            labels_r1: dict[str, list[_Round1Label]] = defaultdict(list)
            for trip1 in r1_trips_viable:
                mask1 = topo.service_masks.get(trip1.service_id, 0)
                if mask1 == 0:
                    continue
                viable_seqs = viable_r1_occurrences.get((trip1.pattern_id, trip1.board_seq))
                if not viable_seqs:
                    continue
                for x1_id, x1_seq in topo.pattern_stops.get(trip1.pattern_id, ()):
                    if x1_seq not in viable_seqs:
                        continue
                    arr_info = r1_arrivals.get((trip1.trip_id, x1_seq))
                    if arr_info is None:
                        continue
                    arr1_sec, arr1_text = arr_info
                    lbl1 = _Round1Label(
                        trip1_id=trip1.trip_id,
                        pattern1_id=trip1.pattern_id,
                        service1_id=trip1.service_id,
                        service_mask1=mask1,
                        headsign1=trip1.trip_headsign,
                        orig_seq=trip1.board_seq,
                        x1_stop_id=x1_id,
                        x1_seq=x1_seq,
                        dep1_sec=trip1.board_dep_sec,
                        arr1_sec=arr1_sec,
                        dep1_text=trip1.board_dep_text,
                        arr1_text=arr1_text,
                        elapsed_sec=arr1_sec - trip1.board_dep_sec,
                    )
                    if _insert_label_pruned(labels_r1[x1_id], lbl1, config, is_round2=False):
                        budget.mark_truncated("label_cap_reached")

            del r1_arrivals

            if time.monotonic() >= budget.soft_deadline:
                budget.mark_truncated("soft_time_budget")
                raise TimeoutError("Round 1 exceeded soft time budget")

            # Round 2: First Transfer (X1) -> Second Transfer (X2)
            p2_groups: dict[tuple[str, int], list[_Round1Label]] = defaultdict(list)
            p2_x2_dist: dict[tuple[str, int], float] = {}
            for x1_id, r1_list in labels_r1.items():
                if not r1_list:
                    continue
                for p2_id, x1_seq in topo.stop_to_patterns.get(x1_id, ()):
                    x2_dist = _min_x2_dist_after(
                        p2_id, x1_id, x1_seq, orig_id, x2_to_p3, dest_lat, dest_lon, topo
                    )
                    if x2_dist is not None:
                        key = (p2_id, x1_seq)
                        p2_groups[key].extend(r1_list)
                        if key not in p2_x2_dist or x2_dist < p2_x2_dist[key]:
                            p2_x2_dist[key] = x2_dist

            ordered_p2_keys = sorted(
                p2_groups.keys(),
                key=lambda k: (
                    p2_x2_dist[k],
                    min(l.elapsed_sec for l in p2_groups[k]),
                    min(l.arr1_sec for l in p2_groups[k]),
                    k[0],
                    k[1],
                ),
            )
            if len(ordered_p2_keys) > config.max_patterns_round_2:
                ordered_p2_keys = ordered_p2_keys[: config.max_patterns_round_2]
                budget.mark_truncated("round2_pattern_cap")

            p2_cands = [
                (
                    p2_id,
                    x1_seq,
                    min(l.arr1_sec for l in p2_groups[(p2_id, x1_seq)]) + min_wait_sec,
                    max(l.arr1_sec for l in p2_groups[(p2_id, x1_seq)]) + max_wait_sec,
                )
                for p2_id, x1_seq in ordered_p2_keys
            ]

            r2_trips_raw = _fetch_boarding_trips_batched(conn, p2_cands, day_col, budget, round_num=2)

            # Round 2A pre-filtering: retain only trips with >= 1 valid connecting Round 1 label
            r2_trips: list[_TripBoardRow] = []
            for trip2 in r2_trips_raw:
                mask2 = topo.service_masks.get(trip2.service_id, 0)
                if mask2 == 0:
                    continue
                for r1 in p2_groups.get((trip2.pattern_id, trip2.board_seq), ()):
                    if day_col is None and (r1.service_mask1 & mask2) == 0:
                        continue
                    wait1_sec = trip2.board_dep_sec - r1.arr1_sec
                    if min_wait_sec <= wait1_sec <= max_wait_sec:
                        r2_trips.append(trip2)
                        break

            r2_target_arrs = _fetch_r2_target_times_batched(
                conn, r2_trips, orig_id, x2_to_p3, topo, budget
            )

            labels_r2: dict[str, list[_Round2Label]] = defaultdict(list)
            expansions = 0
            expansion_capped = False

            for trip2 in r2_trips:
                mask2 = topo.service_masks.get(trip2.service_id, 0)
                if mask2 == 0:
                    continue
                pat2_stops = topo.pattern_stops.get(trip2.pattern_id, ())
                matching_r1s = p2_groups.get((trip2.pattern_id, trip2.board_seq), ())

                for r1 in matching_r1s:
                    common_mask12 = r1.service_mask1 & mask2
                    if day_col is None and common_mask12 == 0:
                        continue
                    wait1_sec = trip2.board_dep_sec - r1.arr1_sec
                    if not (min_wait_sec <= wait1_sec <= max_wait_sec):
                        continue

                    for x2_id, x2_seq in pat2_stops:
                        if x2_seq <= trip2.board_seq or x2_id not in x2_to_p3:
                            continue
                        if x2_id == r1.x1_stop_id or x2_id == orig_id:
                            continue
                        arr_info = r2_target_arrs.get((trip2.trip_id, x2_seq))
                        if arr_info is None:
                            continue
                        arr2_sec, arr2_text = arr_info
                        expansions += 1
                        lbl2 = _Round2Label(
                            parent=r1,
                            trip2_id=trip2.trip_id,
                            pattern2_id=trip2.pattern_id,
                            service2_id=trip2.service_id,
                            service_mask12=common_mask12,
                            headsign2=trip2.trip_headsign,
                            x1_seq_p2=trip2.board_seq,
                            x2_stop_id=x2_id,
                            x2_seq=x2_seq,
                            dep2_sec=trip2.board_dep_sec,
                            arr2_sec=arr2_sec,
                            dep2_text=trip2.board_dep_text,
                            arr2_text=arr2_text,
                            wait1_sec=wait1_sec,
                            elapsed_sec=arr2_sec - r1.dep1_sec,
                        )
                        if _insert_label_pruned(labels_r2[x2_id], lbl2, config, is_round2=True):
                            budget.mark_truncated("label_cap_reached")
                        if expansions >= config.max_candidate_expansions:
                            budget.mark_truncated("expansion_cap_reached")
                            expansion_capped = True
                            break
                    if expansion_capped:
                        break
                if expansion_capped:
                    break

            del r2_target_arrs

            if time.monotonic() >= budget.soft_deadline:
                budget.mark_truncated("soft_time_budget")
                raise TimeoutError("Round 2 exceeded soft time budget")

            # Round 3: Second Transfer (X2) -> Destination
            p3_groups: dict[tuple[str, int, int], list[_Round2Label]] = defaultdict(list)
            for x2_id, r2_list in labels_r2.items():
                if not r2_list:
                    continue
                for p3_id, x2_seq, dest_seq in x2_to_p3.get(x2_id, ()):
                    p3_groups[(p3_id, x2_seq, dest_seq)].extend(r2_list)

            ordered_p3_keys = sorted(p3_groups.keys())
            p3_cands = [
                (
                    p3_id,
                    x2_seq,
                    dest_seq,
                    min(l.arr2_sec for l in p3_groups[(p3_id, x2_seq, dest_seq)]) + min_wait_sec,
                    max(l.arr2_sec for l in p3_groups[(p3_id, x2_seq, dest_seq)]) + max_wait_sec,
                )
                for p3_id, x2_seq, dest_seq in ordered_p3_keys
            ]

            r3_trips = _fetch_leg3_trips_batched(conn, p3_cands, day_col, budget)

            for trip3 in r3_trips:
                mask3 = topo.service_masks.get(trip3.service_id, 0)
                if mask3 == 0:
                    continue
                matching_r2s = p3_groups.get((trip3.pattern_id, trip3.x2_seq, trip3.dest_seq), ())
                for r2 in matching_r2s:
                    if day_col is None and (r2.service_mask12 & mask3) == 0:
                        continue
                    wait2_sec = trip3.x2_dep_sec - r2.arr2_sec
                    if not (min_wait_sec <= wait2_sec <= max_wait_sec):
                        continue
                    complete_journeys.append(
                        _assemble_journey(r2, trip3, wait2_sec, orig_stop, dest_stop, topo)
                    )

            deduped = _deduplicate_and_sort(complete_journeys)
            return _build_response(
                orig_stop, dest_stop, deduped, limit, day_col, dep_after_str,
                min_transfer_minutes, max_transfer_minutes,
                completed=True, truncated=budget.truncated,
                reasons=sorted(budget.reasons), config=config,
            )

        except TimeoutError:
            if complete_journeys:
                deduped = _deduplicate_and_sort(complete_journeys)
                return _build_response(
                    orig_stop, dest_stop, deduped, limit, day_col, dep_after_str,
                    min_transfer_minutes, max_transfer_minutes,
                    completed=False, truncated=True,
                    reasons=sorted(budget.reasons), config=config,
                )
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="Two-transfer route search timed out before completing evaluation.",
            )
        except sqlite3.OperationalError as exc:
            if budget.timed_out or "interrupted" in str(exc).lower():
                budget.mark_truncated("execution_timeout")
                if complete_journeys:
                    deduped = _deduplicate_and_sort(complete_journeys)
                    return _build_response(
                        orig_stop, dest_stop, deduped, limit, day_col, dep_after_str,
                        min_transfer_minutes, max_transfer_minutes,
                        completed=False, truncated=True,
                        reasons=sorted(budget.reasons), config=config,
                    )
                raise HTTPException(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    detail="Two-transfer route search timed out during database query.",
                )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database query error while searching two-transfer routes.",
            )
        except sqlite3.Error:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Database error while searching two-transfer routes.",
            )
        finally:
            conn.set_progress_handler(None, 0)
