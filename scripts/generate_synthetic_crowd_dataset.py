"""Standalone generator for a clearly labeled synthetic BMTC crowd classification dataset.

Reads only from the read-only GTFS SQLite database (data/processed/bmtc_gtfs.db).
Generated labels (LOW, MEDIUM, HIGH, VERY_HIGH) are simulated from GTFS-derived
features using documented heuristic rules + seeded noise, and do NOT represent
actual BMTC passenger counts or real-world occupancy observations.
"""

import csv
from pathlib import Path
import random
import sys
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.database import get_db_connection
from backend.topology import get_topology_cache

OUTPUT_PATH = PROJECT_ROOT / "data" / "processed" / "synthetic_crowd_dataset.csv"
SEED = 42
TARGET_TRIPS = 1500
MAX_STOPS_PER_TRIP = 6
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _classify_time_period(norm_sec: int) -> tuple[str, float]:
    hour_float = norm_sec / 3600.0
    if 8.0 <= hour_float < 10.5:
        return "MORNING_PEAK", 0.38
    if 17.5 <= hour_float < 20.5:
        return "EVENING_PEAK", 0.38
    if (
        (7.0 <= hour_float < 8.0)
        or (10.5 <= hour_float < 11.5)
        or (16.5 <= hour_float < 17.5)
        or (20.5 <= hour_float < 21.5)
    ):
        return "SHOULDER", 0.24
    if 11.5 <= hour_float < 16.5:
        return "MIDDAY", 0.18
    return "OFF_PEAK", 0.06


def _simulated_crowd_label(
    time_weight: float,
    day_of_week: str,
    stop_pats: int,
    progress_ratio: float,
    route_pats: int,
    rng: random.Random,
) -> str:
    day_w = 0.02 if day_of_week == "sunday" else (0.07 if day_of_week == "saturday" else 0.14)
    stop_w = 0.20 if stop_pats >= 100 else (0.12 if stop_pats >= 20 else 0.05)
    prog_w = 0.12 if 0.25 <= progress_ratio <= 0.75 else 0.04
    route_w = 0.08 if route_pats >= 4 else 0.03
    score = time_weight + day_w + stop_w + prog_w + route_w + rng.gauss(0.0, 0.05)

    if score >= 0.78:
        return "VERY_HIGH"
    if score >= 0.60:
        return "HIGH"
    if score >= 0.40:
        return "MEDIUM"
    return "LOW"


def generate_dataset(output_path: Path = OUTPUT_PATH) -> None:
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing dataset: {output_path}")

    rng = random.Random(SEED)
    topo = get_topology_cache()

    route_pattern_counts: dict[str, int] = {}
    for pm in topo.pattern_meta.values():
        route_pattern_counts[pm.route_id] = route_pattern_counts.get(pm.route_id, 0) + 1

    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT t.trip_id, t.route_id, t.pattern_id, t.service_id, t.direction_id, tp.stop_count
            FROM trips t
            JOIN trip_patterns tp ON t.pattern_id = tp.pattern_id
            ORDER BY t.trip_id ASC;
            """
        )
        all_trips = cur.fetchall()
        sampled_trips = rng.sample(all_trips, min(TARGET_TRIPS, len(all_trips)))

        trip_info_map = {row["trip_id"]: row for row in sampled_trips}
        trip_ids = sorted(trip_info_map.keys())

        # Fetch stop_times in bounded batches of 200 trips
        stop_times_by_trip: dict[str, list[tuple[str, int, int]]] = {tid: [] for tid in trip_ids}
        for idx in range(0, len(trip_ids), 200):
            batch = trip_ids[idx : idx + 200]
            placeholders = ", ".join("?" for _ in batch)
            cur.execute(
                f"""
                SELECT trip_id, stop_id, stop_sequence, departure_seconds
                FROM stop_times
                WHERE trip_id IN ({placeholders})
                ORDER BY trip_id ASC, stop_sequence ASC;
                """,
                batch,
            )
            for row in cur.fetchall():
                stop_times_by_trip[row["trip_id"]].append(
                    (row["stop_id"], row["stop_sequence"], row["departure_seconds"])
                )

    fieldnames = [
        "trip_id",
        "route_id",
        "pattern_id",
        "direction_id",
        "stop_id",
        "stop_sequence",
        "pattern_stop_count",
        "stop_progress_ratio",
        "day_of_week",
        "is_weekend",
        "departure_seconds",
        "hour_of_day",
        "time_period",
        "stop_connectivity_patterns",
        "route_pattern_count",
        "is_synthetic",
        "synthetic_crowd_level",
    ]

    rows_written = 0
    class_counts: dict[str, int] = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "VERY_HIGH": 0}

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for tid in trip_ids:
            t_row = trip_info_map[tid]
            st_list = stop_times_by_trip[tid]
            if not st_list:
                continue

            mask = topo.service_masks.get(t_row["service_id"], 0)
            active_days = [WEEKDAYS[i] for i in range(7) if mask & (1 << i)]
            if not active_days:
                continue
            day_of_week = rng.choice(active_days)
            is_weekend = 1 if day_of_week in ("saturday", "sunday") else 0

            # Sample up to MAX_STOPS_PER_TRIP stops along the trip
            if len(st_list) > MAX_STOPS_PER_TRIP:
                chosen_stops = sorted(rng.sample(st_list, MAX_STOPS_PER_TRIP), key=lambda x: x[1])
            else:
                chosen_stops = st_list

            pat_stop_count = max(1, int(t_row["stop_count"]))
            route_pats = route_pattern_counts.get(t_row["route_id"], 1)

            for stop_id, stop_seq, dep_sec in chosen_stops:
                norm_sec = dep_sec % 86400
                hour_of_day = norm_sec // 3600
                time_period, time_w = _classify_time_period(norm_sec)
                stop_pats = len({p for p, _ in topo.stop_to_patterns.get(stop_id, ())})
                progress_ratio = round(min(1.0, stop_seq / pat_stop_count), 3)

                label = _simulated_crowd_label(
                    time_w, day_of_week, stop_pats, progress_ratio, route_pats, rng
                )
                class_counts[label] += 1
                rows_written += 1

                writer.writerow(
                    {
                        "trip_id": tid,
                        "route_id": t_row["route_id"],
                        "pattern_id": t_row["pattern_id"],
                        "direction_id": t_row["direction_id"],
                        "stop_id": stop_id,
                        "stop_sequence": stop_seq,
                        "pattern_stop_count": pat_stop_count,
                        "stop_progress_ratio": progress_ratio,
                        "day_of_week": day_of_week,
                        "is_weekend": is_weekend,
                        "departure_seconds": dep_sec,
                        "hour_of_day": hour_of_day,
                        "time_period": time_period,
                        "stop_connectivity_patterns": stop_pats,
                        "route_pattern_count": route_pats,
                        "is_synthetic": 1,
                        "synthetic_crowd_level": label,
                    }
                )

    print(f"Generated: {output_path}")
    print(f"Total rows: {rows_written}")
    print(f"Distinct trips: {len(trip_ids)}")
    print(f"Class distribution: {class_counts}")


if __name__ == "__main__":
    generate_dataset()
