#!/usr/bin/env python3
"""
BMTC GTFS Preprocessing & SQLite Database Generator
Phase 3 - Step 7

Author: BMTC Project Team
Python Standard Library Only
"""

import os
import sys
import csv
import json
import sqlite3
import time
import hashlib
import re
import gzip
from collections import defaultdict

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.getenv(
    "BMTC_GTFS_RAW_DIR",
    os.path.join(PROJECT_ROOT, "data", "raw", "bmtc_gtfs"),
)
PROCESSED_DIR = os.getenv(
    "BMTC_PROCESSED_DIR",
    os.path.join(PROJECT_ROOT, "data", "processed"),
)
DB_PATH = os.path.join(PROCESSED_DIR, "bmtc_gtfs.db")
STOPS_JSON_PATH = os.path.join(PROCESSED_DIR, "stops_search.json")
ANOMALY_LOG_PATH = os.path.join(PROCESSED_DIR, "anomalies_log.md")

TIME_RE = re.compile(r"^(\d{1,2}):(\d{2}):(\d{2})$")

def time_to_seconds(t_str):
    """Convert GTFS HH:MM:SS string to integer seconds from service-day midnight."""
    m = TIME_RE.match(t_str.strip())
    if not m:
        raise ValueError(f"Invalid time format: '{t_str}'")
    h, mins, secs = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if mins >= 60 or secs >= 60 or h < 0:
        raise ValueError(f"Time out of range: '{t_str}'")
    return h * 3600 + mins * 60 + secs

def preflight_checks():
    print("=== TASK 1: Preflight Checks ===")
    required_files = ["routes.txt", "stops.txt", "trips.txt", "stop_times.txt", "calendar.txt"]
    for rf in required_files:
        p = os.path.join(RAW_DIR, rf)
        if not os.path.exists(p):
            raise FileNotFoundError(f"Missing required GTFS file: {p}")
        print(f"  [OK] Found {rf} ({os.path.getsize(p):,} bytes)")
    
    os.makedirs(PROCESSED_DIR, exist_ok=True)
    if os.path.exists(DB_PATH):
        print(f"  [NOTE] Removing previous database for clean build: {DB_PATH}")
        os.remove(DB_PATH)
    print("  [OK] Output directory verified:", PROCESSED_DIR)

def generate_stops_search_json():
    print("\n=== TASK 3: Generating Stops Search JSON ===")
    t0 = time.time()
    stops_file = os.path.join(RAW_DIR, "stops.txt")
    stops_list = []
    seen_stop_ids = set()
    duplicate_stops = []

    with open(stops_file, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            sid = r["stop_id"]
            if sid in seen_stop_ids:
                duplicate_stops.append(sid)
                continue
            seen_stop_ids.add(sid)
            stops_list.append({
                "stop_id": sid,
                "stop_name": r["stop_name"].strip(),
                "stop_lat": float(r["stop_lat"]),
                "stop_lon": float(r["stop_lon"])
            })

    # Write uncompressed JSON
    json_bytes = json.dumps(stops_list, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(STOPS_JSON_PATH, "wb") as f:
        f.write(json_bytes)
        
    raw_size = len(json_bytes)
    # Measure actual gzip compression
    gzipped_bytes = gzip.compress(json_bytes, compresslevel=9)
    gz_size = len(gzipped_bytes)
    
    print(f"  [OK] Processed {len(stops_list):,} unique stops in {time.time() - t0:.2f}s")
    print(f"  [OK] Uncompressed JSON size: {raw_size:,} bytes ({raw_size / 1024:.1f} KB)")
    print(f"  [OK] Measured Gzip size: {gz_size:,} bytes ({gz_size / 1024:.1f} KB, {gz_size / raw_size * 100:.1f}%)")
    if duplicate_stops:
        print(f"  [WARNING] Found duplicate stop IDs: {len(duplicate_stops)}")
        
    return len(stops_list), raw_size, gz_size

def process_database():
    print("\n=== TASKS 4, 5, 6, 7 & 8: Database Generation, Patterns, Times & Indexes ===")
    t0 = time.time()
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # Optimizations for fast bulk insertion
    cur.execute("PRAGMA synchronous = OFF;")
    cur.execute("PRAGMA journal_mode = MEMORY;")
    cur.execute("PRAGMA cache_size = 100000;")
    cur.execute("PRAGMA foreign_keys = OFF;") # turned on after bulk load

    print("  Creating database schema...")
    cur.executescript("""
    CREATE TABLE routes (
        route_id TEXT PRIMARY KEY,
        route_short_name TEXT NOT NULL,
        route_long_name TEXT,
        route_desc TEXT
    );

    CREATE TABLE stops (
        stop_id TEXT PRIMARY KEY,
        stop_name TEXT NOT NULL,
        stop_lat REAL NOT NULL,
        stop_lon REAL NOT NULL
    );

    CREATE TABLE calendar (
        service_id TEXT PRIMARY KEY,
        monday INTEGER NOT NULL,
        tuesday INTEGER NOT NULL,
        wednesday INTEGER NOT NULL,
        thursday INTEGER NOT NULL,
        friday INTEGER NOT NULL,
        saturday INTEGER NOT NULL,
        sunday INTEGER NOT NULL,
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL
    );

    CREATE TABLE trip_patterns (
        pattern_id TEXT PRIMARY KEY,
        route_id TEXT NOT NULL,
        direction_id INTEGER NOT NULL,
        origin_stop_id TEXT NOT NULL,
        destination_stop_id TEXT NOT NULL,
        stop_count INTEGER NOT NULL,
        FOREIGN KEY (route_id) REFERENCES routes(route_id),
        FOREIGN KEY (origin_stop_id) REFERENCES stops(stop_id),
        FOREIGN KEY (destination_stop_id) REFERENCES stops(stop_id)
    );

    CREATE TABLE pattern_stops (
        pattern_id TEXT NOT NULL,
        stop_id TEXT NOT NULL,
        stop_sequence INTEGER NOT NULL,
        PRIMARY KEY (pattern_id, stop_sequence),
        FOREIGN KEY (pattern_id) REFERENCES trip_patterns(pattern_id),
        FOREIGN KEY (stop_id) REFERENCES stops(stop_id)
    );

    CREATE TABLE trips (
        trip_id TEXT PRIMARY KEY,
        route_id TEXT NOT NULL,
        service_id TEXT NOT NULL,
        direction_id INTEGER NOT NULL,
        shape_id TEXT,
        trip_headsign TEXT,
        pattern_id TEXT NOT NULL,
        FOREIGN KEY (route_id) REFERENCES routes(route_id),
        FOREIGN KEY (service_id) REFERENCES calendar(service_id),
        FOREIGN KEY (pattern_id) REFERENCES trip_patterns(pattern_id)
    );

    CREATE TABLE stop_times (
        trip_id TEXT NOT NULL,
        stop_id TEXT NOT NULL,
        stop_sequence INTEGER NOT NULL,
        arrival_seconds INTEGER NOT NULL,
        departure_seconds INTEGER NOT NULL,
        arrival_time_text TEXT NOT NULL,
        departure_time_text TEXT NOT NULL,
        PRIMARY KEY (trip_id, stop_sequence),
        FOREIGN KEY (trip_id) REFERENCES trips(trip_id),
        FOREIGN KEY (stop_id) REFERENCES stops(stop_id)
    );
    """)
    conn.commit()

    # 1. Ingest routes
    print("  Ingesting routes.txt...")
    routes_rows = []
    with open(os.path.join(RAW_DIR, "routes.txt"), "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            routes_rows.append((
                r["route_id"],
                r.get("route_short_name", "").strip(),
                r.get("route_long_name", "").strip(),
                r.get("route_desc", "").strip()
            ))
    cur.executemany("INSERT INTO routes VALUES (?, ?, ?, ?)", routes_rows)
    conn.commit()
    print(f"    Inserted {len(routes_rows):,} routes.")

    # 2. Ingest stops
    print("  Ingesting stops.txt...")
    stops_rows = []
    with open(os.path.join(RAW_DIR, "stops.txt"), "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            stops_rows.append((
                r["stop_id"],
                r["stop_name"].strip(),
                float(r["stop_lat"]),
                float(r["stop_lon"])
            ))
    cur.executemany("INSERT INTO stops VALUES (?, ?, ?, ?)", stops_rows)
    conn.commit()
    print(f"    Inserted {len(stops_rows):,} stops.")

    # 3. Ingest calendar
    print("  Ingesting calendar.txt...")
    calendar_rows = []
    with open(os.path.join(RAW_DIR, "calendar.txt"), "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            calendar_rows.append((
                r["service_id"],
                int(r["monday"]),
                int(r["tuesday"]),
                int(r["wednesday"]),
                int(r["thursday"]),
                int(r["friday"]),
                int(r["saturday"]),
                int(r["sunday"]),
                r["start_date"].strip(),
                r["end_date"].strip()
            ))
    cur.executemany("INSERT INTO calendar VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", calendar_rows)
    conn.commit()
    print(f"    Inserted {len(calendar_rows):,} calendar service records.")

    # 4. Load trips metadata
    print("  Loading trips.txt metadata...")
    trips_meta = {} # trip_id -> dict
    with open(os.path.join(RAW_DIR, "trips.txt"), "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            tid = r["trip_id"]
            trips_meta[tid] = {
                "route_id": r["route_id"],
                "service_id": r["service_id"],
                "direction_id": int(r.get("direction_id", 0)),
                "shape_id": r.get("shape_id", "").strip(),
                "trip_headsign": r.get("trip_headsign", "").strip()
            }
    print(f"    Loaded {len(trips_meta):,} trips metadata.")

    # 5. First pass of stop_times: collect ordered stop sequence per trip
    print("  Pass 1: Streaming stop_times.txt to discover exact Trip Patterns...")
    p1_t0 = time.time()
    trip_ordered_stops = defaultdict(list) # trip_id -> list of (seq, stop_id)
    
    with open(os.path.join(RAW_DIR, "stop_times.txt"), "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            tid = r["trip_id"]
            seq = int(r["stop_sequence"])
            sid = r["stop_id"]
            trip_ordered_stops[tid].append((seq, sid))

    print(f"    Pass 1 collected {len(trip_ordered_stops):,} trips in {time.time() - p1_t0:.2f}s.")

    # Sort each trip's stops by sequence just in case
    # Task 5: Group trips only when route_id, direction_id, and ordered stop_id sequence match exactly
    pattern_registry = {} # (route_id, direction_id, stop_ids_tuple) -> pattern_id
    pattern_data = {} # pattern_id -> dict
    trip_to_pattern = {}
    
    for tid, t_meta in trips_meta.items():
        stops_pairs = trip_ordered_stops[tid]
        stops_pairs.sort(key=lambda x: x[0])
        stop_ids_tuple = tuple(s[1] for s in stops_pairs)
        
        rid = t_meta["route_id"]
        did = t_meta["direction_id"]
        pattern_key = (rid, did, stop_ids_tuple)
        
        if pattern_key not in pattern_registry:
            # Deterministic pattern ID
            hash_input = f"{rid}|{did}|{','.join(stop_ids_tuple)}".encode("utf-8")
            pat_hash = hashlib.sha256(hash_input).hexdigest()[:12]
            clean_rid = rid.replace("BMTC:", "").replace(" ", "_")
            pat_id = f"PAT_{clean_rid}_{did}_{pat_hash}"
            pattern_registry[pattern_key] = pat_id
            
            pattern_data[pat_id] = {
                "route_id": rid,
                "direction_id": did,
                "origin_stop_id": stop_ids_tuple[0] if stop_ids_tuple else "",
                "destination_stop_id": stop_ids_tuple[-1] if stop_ids_tuple else "",
                "stop_count": len(stop_ids_tuple),
                "stops": stops_pairs # preserves actual sequence numbers and stop_ids
            }
            
        pat_id = pattern_registry[pattern_key]
        trip_to_pattern[tid] = pat_id

    print(f"  Clustered {len(trips_meta):,} trips into {len(pattern_data):,} deterministic Trip Patterns.")

    # Insert trip_patterns and pattern_stops
    print("  Inserting trip_patterns and pattern_stops...")
    pat_rows = []
    pat_stop_rows = []
    for pid, p in pattern_data.items():
        pat_rows.append((
            pid,
            p["route_id"],
            p["direction_id"],
            p["origin_stop_id"],
            p["destination_stop_id"],
            p["stop_count"]
        ))
        for seq, sid in p["stops"]:
            pat_stop_rows.append((pid, sid, seq))

    cur.executemany("INSERT INTO trip_patterns VALUES (?, ?, ?, ?, ?, ?)", pat_rows)
    cur.executemany("INSERT INTO pattern_stops VALUES (?, ?, ?)", pat_stop_rows)
    conn.commit()
    print(f"    Inserted {len(pat_rows):,} trip_patterns and {len(pat_stop_rows):,} pattern_stops.")

    # Insert trips
    print("  Inserting trips...")
    trips_rows = []
    for tid, t_meta in trips_meta.items():
        trips_rows.append((
            tid,
            t_meta["route_id"],
            t_meta["service_id"],
            t_meta["direction_id"],
            t_meta["shape_id"],
            t_meta["trip_headsign"],
            trip_to_pattern[tid]
        ))
    cur.executemany("INSERT INTO trips VALUES (?, ?, ?, ?, ?, ?, ?)", trips_rows)
    conn.commit()
    print(f"    Inserted {len(trips_rows):,} trips.")

    # 6. Pass 2: Stream stop_times.txt into SQLite with time conversion & preserve anomaly
    print("  Pass 2: Streaming stop_times.txt into database with time conversion...")
    p2_t0 = time.time()
    batch = []
    total_st = 0
    time_validation_errors = 0
    anomaly_confirmed = False

    with open(os.path.join(RAW_DIR, "stop_times.txt"), "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for r in reader:
            tid = r["trip_id"]
            sid = r["stop_id"]
            seq = int(r["stop_sequence"])
            arr_text = r["arrival_time"].strip()
            dep_text = r["departure_time"].strip()
            
            try:
                arr_secs = time_to_seconds(arr_text)
                dep_secs = time_to_seconds(dep_text)
            except Exception as e:
                time_validation_errors += 1
                arr_secs = 0
                dep_secs = 0
                
            # Check for the known Step 5 anomaly
            if tid == "hJYufdtS:PEDqepFq" and sid == "gh4zphcq" and seq in (10, 11):
                anomaly_confirmed = True

            batch.append((tid, sid, seq, arr_secs, dep_secs, arr_text, dep_text))
            total_st += 1
            
            if len(batch) >= 50000:
                cur.executemany("INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)", batch)
                conn.commit()
                batch.clear()
                print(f"    ... {total_st:,} rows inserted")

    if batch:
        cur.executemany("INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, ?, ?)", batch)
        conn.commit()
        batch.clear()

    print(f"  Inserted {total_st:,} stop_times in {time.time() - p2_t0:.2f}s.")
    print(f"  Time validation errors: {time_validation_errors}")
    print(f"  Duplicate stop anomaly confirmed preserved in stop_times: {anomaly_confirmed}")

    # 7. Create database indexes
    print("\n  Creating database indexes (Task 8)...")
    idx_t0 = time.time()
    indexes = [
        "CREATE INDEX idx_trips_route_id ON trips(route_id);",
        "CREATE INDEX idx_trips_service_id ON trips(service_id);",
        "CREATE INDEX idx_trips_pattern_id ON trips(pattern_id);",
        "CREATE INDEX idx_pattern_stops_stop_id ON pattern_stops(stop_id);",
        "CREATE INDEX idx_pattern_stops_pattern_id ON pattern_stops(pattern_id);",
        "CREATE INDEX idx_pattern_stops_lookup ON pattern_stops(stop_id, pattern_id, stop_sequence);",
        "CREATE INDEX idx_trip_patterns_route_id ON trip_patterns(route_id);",
        "CREATE INDEX idx_stop_times_trip_id ON stop_times(trip_id);",
        "CREATE INDEX idx_stop_times_stop_sequence ON stop_times(stop_sequence);",
        "CREATE INDEX idx_stop_times_stop_id ON stop_times(stop_id);"
    ]
    for idx_sql in indexes:
        cur.execute(idx_sql)
    conn.commit()
    print(f"  Created all 10 indexes in {time.time() - idx_t0:.2f}s.")

    # Vacuum and optimize
    print("  Running PRAGMA optimize & vacuum...")
    cur.execute("PRAGMA optimize;")
    conn.commit()
    conn.close()

    db_size_bytes = os.path.getsize(DB_PATH)
    print(f"\n  [OK] Database complete: {DB_PATH}")
    print(f"  [OK] Final SQLite DB size: {db_size_bytes:,} bytes ({db_size_bytes / (1024*1024):.2f} MB)")
    
    # Write anomaly log
    write_anomaly_log(anomaly_confirmed)
    
    return {
        "db_size_bytes": db_size_bytes,
        "db_size_mb": round(db_size_bytes / (1024*1024), 2),
        "total_routes": len(routes_rows),
        "total_stops": len(stops_rows),
        "total_calendar": len(calendar_rows),
        "total_trips": len(trips_rows),
        "total_patterns": len(pattern_data),
        "total_pattern_stops": len(pat_stop_rows),
        "total_stop_times": total_st,
        "indexes_created": len(indexes),
        "patterns_summary": summarize_patterns(pattern_data, trips_meta, trip_to_pattern)
    }

def write_anomaly_log(confirmed):
    status_str = "CONFIRMED PRESERVED in SQLite Database" if confirmed else "UNCONFIRMED"
    content = f"""# Data Quality Anomaly Log: BMTC GTFS

**File:** `data/raw/bmtc_gtfs/stop_times.txt`  
**Logged Date:** 2026-11-24  
**Status:** Preserved Intact Without Silent Deletion

---

## 1. Anomaly Description: Consecutive Duplicate Stop Ping

During Phase 3 Step 5 validation, an isolated duplicate consecutive stop ping was identified in a single trip. In accordance with strict data preservation rules, **both records were retained in `stop_times` and `pattern_stops` without modification**.

### Exact Record Details
* **Trip ID:** `hJYufdtS:PEDqepFq`
* **Stop ID:** `gh4zphcq`
* **Recorded Stop Sequences:** `10` and `11`
* **Arrival / Departure Time:** `08:49:12`
* **Shape Distance Traveled:** `5177.313m` (seq 10) vs `5177.323m` (seq 11)
* **Preservation Status:** {status_str}

### Ingestion & Processing Policy
1. **Raw Layer:** Original GTFS source files in `data/raw/` remain 100% unaltered.
2. **Processed Database:** Both sequence 10 and sequence 11 exist in table `stop_times` and `pattern_stops`.
3. **Application Display Rule:** When journey planning results are rendered in future UI steps, display logic can filter consecutive identical stops dynamically at query time without altering the underlying data.
"""
    with open(ANOMALY_LOG_PATH, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"  [OK] Anomaly log written to: {ANOMALY_LOG_PATH}")

def summarize_patterns(pattern_data, trips_meta, trip_to_pattern):
    trips_per_pattern = defaultdict(int)
    for tid, pid in trip_to_pattern.items():
        trips_per_pattern[pid] += 1
        
    patterns_per_route = defaultdict(int)
    for pid, p in pattern_data.items():
        patterns_per_route[p["route_id"]] += 1
        
    counts = list(trips_per_pattern.values())
    p_sizes = [p["stop_count"] for p in pattern_data.values()]
    r_counts = list(patterns_per_route.values())
    
    return {
        "unique_patterns_count": len(pattern_data),
        "min_trips_per_pattern": min(counts) if counts else 0,
        "max_trips_per_pattern": max(counts) if counts else 0,
        "avg_trips_per_pattern": round(sum(counts)/len(counts), 2) if counts else 0,
        "min_pattern_stops": min(p_sizes) if p_sizes else 0,
        "max_pattern_stops": max(p_sizes) if p_sizes else 0,
        "min_patterns_per_route": min(r_counts) if r_counts else 0,
        "max_patterns_per_route": max(r_counts) if r_counts else 0,
        "avg_patterns_per_route": round(sum(r_counts)/len(r_counts), 2) if r_counts else 0,
    }

def verify_integrity():
    print("\n=== TASK 9: Database Integrity Verification ===")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON;")

    # Check 1: Trips -> Routes
    cur.execute("SELECT count(*) FROM trips WHERE route_id NOT IN (SELECT route_id FROM routes)")
    trips_invalid_routes = cur.fetchone()[0]

    # Check 2: Trips -> Trip Patterns
    cur.execute("SELECT count(*) FROM trips WHERE pattern_id NOT IN (SELECT pattern_id FROM trip_patterns)")
    trips_invalid_patterns = cur.fetchone()[0]

    # Check 3: Pattern Stops -> Stops
    cur.execute("SELECT count(*) FROM pattern_stops WHERE stop_id NOT IN (SELECT stop_id FROM stops)")
    p_stops_invalid = cur.fetchone()[0]

    # Check 4: Stop Times -> Trips
    cur.execute("SELECT count(*) FROM stop_times WHERE trip_id NOT IN (SELECT trip_id FROM trips)")
    st_invalid_trips = cur.fetchone()[0]

    # Check 5: Stop Times -> Stops
    cur.execute("SELECT count(*) FROM stop_times WHERE stop_id NOT IN (SELECT stop_id FROM stops)")
    st_invalid_stops = cur.fetchone()[0]

    # Check 6: Overnight times preservation (H >= 24)
    cur.execute("SELECT count(*), min(departure_seconds), max(departure_seconds) FROM stop_times WHERE departure_seconds >= 86400")
    overnight_count, min_overnight, max_overnight = cur.fetchone()

    # Check 7: Duplicate anomaly verification
    cur.execute("SELECT count(*) FROM stop_times WHERE trip_id = 'hJYufdtS:PEDqepFq' AND stop_id = 'gh4zphcq'")
    anomaly_rows = cur.fetchone()[0]

    conn.close()

    results = {
        "trips_referencing_invalid_routes": trips_invalid_routes,
        "trips_referencing_invalid_patterns": trips_invalid_patterns,
        "pattern_stops_referencing_invalid_stops": p_stops_invalid,
        "stop_times_referencing_invalid_trips": st_invalid_trips,
        "stop_times_referencing_invalid_stops": st_invalid_stops,
        "overnight_records_count": overnight_count,
        "max_overnight_seconds": max_overnight,
        "max_overnight_hours": round(max_overnight / 3600, 2) if max_overnight else None,
        "anomaly_duplicate_stop_rows_in_db": anomaly_rows
    }
    
    for k, v in results.items():
        print(f"  {k}: {v}")
        
    return results

def run_benchmarks():
    print("\n=== TASK 10: Corridor Benchmarks ===")
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    corridors = [
        {
            "name": "Majestic -> Whitefield",
            "orig_id": "5zunAhWl",
            "dest_id": "Bv2Ha4s7"
        },
        {
            "name": "Silk Board -> Hebbal",
            "orig_id": "qg3wD8Qt",
            "dest_id": "Ao1qentb"
        },
        {
            "name": "Banashankari -> ITPL",
            "orig_id": "3GQJEct5",
            "dest_id": "7NXqKVZS"
        }
    ]

    benchmark_results = []

    for c in corridors:
        total_t0 = time.perf_counter()

        # Step 1: Resolve stops
        t_resolve_0 = time.perf_counter()
        cur.execute("SELECT stop_id, stop_name FROM stops WHERE stop_id = ?", (c["orig_id"],))
        origins = cur.fetchall()
        cur.execute("SELECT stop_id, stop_name FROM stops WHERE stop_id = ?", (c["dest_id"],))
        destinations = cur.fetchall()
        t_resolve = (time.perf_counter() - t_resolve_0) * 1000

        if not origins or not destinations:
            benchmark_results.append({
                "corridor": c["name"],
                "status": "UNRESOLVED",
                "origin_found": len(origins),
                "dest_found": len(destinations)
            })
            continue

        orig_id = origins[0][0]
        orig_name = origins[0][1]
        dest_id = destinations[0][0]
        dest_name = destinations[0][1]

        # Step 2: Direct pattern matching
        sql_pattern = """
        SELECT p.route_id, r.route_short_name, p.pattern_id, p.direction_id,
               ps_from.stop_sequence AS from_seq,
               ps_to.stop_sequence AS to_seq
        FROM pattern_stops ps_from
        JOIN pattern_stops ps_to 
          ON ps_from.pattern_id = ps_to.pattern_id
        JOIN trip_patterns p 
          ON p.pattern_id = ps_from.pattern_id
        JOIN routes r
          ON r.route_id = p.route_id
        WHERE ps_from.stop_id = ?
          AND ps_to.stop_id = ?
          AND ps_from.stop_sequence < ps_to.stop_sequence;
        """
        t_sql_0 = time.perf_counter()
        cur.execute(sql_pattern, (orig_id, dest_id))
        matching_patterns = cur.fetchall()
        t_sql_patterns = (time.perf_counter() - t_sql_0) * 1000

        # Step 3: Scheduled trips for first matching pattern
        trips_found = 0
        scheduled_sample = None
        t_sql_trips = 0.0
        
        if matching_patterns:
            sample_pattern = matching_patterns[0]
            pid = sample_pattern[2]
            f_seq = sample_pattern[4]
            t_seq = sample_pattern[5]
            
            sql_trips = """
            SELECT t.trip_id, st_from.departure_time_text, st_to.arrival_time_text,
                   (st_to.arrival_seconds - st_from.departure_seconds) / 60 AS duration_minutes
            FROM trips t
            JOIN stop_times st_from 
              ON st_from.trip_id = t.trip_id AND st_from.stop_sequence = ?
            JOIN stop_times st_to 
              ON st_to.trip_id = t.trip_id AND st_to.stop_sequence = ?
            WHERE t.pattern_id = ?
            ORDER BY st_from.departure_seconds ASC
            LIMIT 5;
            """
            t_trips_0 = time.perf_counter()
            cur.execute(sql_trips, (f_seq, t_seq, pid))
            sample_trips = cur.fetchall()
            t_sql_trips = (time.perf_counter() - t_trips_0) * 1000
            trips_found = len(sample_trips)
            if sample_trips:
                scheduled_sample = {
                    "departure": sample_trips[0][1],
                    "arrival": sample_trips[0][2],
                    "duration_mins": sample_trips[0][3]
                }

        total_elapsed = (time.perf_counter() - total_t0) * 1000

        distinct_routes = sorted(list(set(row[1] for row in matching_patterns)))
        res_entry = {
            "corridor": c["name"],
            "origin_matched": f"{orig_name} ({orig_id})",
            "dest_matched": f"{dest_name} ({dest_id})",
            "direct_routes_count": len(distinct_routes),
            "direct_routes_sample": distinct_routes[:8],
            "patterns_matched": len(matching_patterns),
            "scheduled_trips_sample": scheduled_sample,
            "latency_stop_resolution_ms": round(t_resolve, 2),
            "latency_pattern_match_sql_ms": round(t_sql_patterns, 2),
            "latency_trip_lookup_sql_ms": round(t_sql_trips, 2),
            "total_sql_latency_ms": round(t_sql_patterns + t_sql_trips, 2),
            "total_end_to_end_ms": round(total_elapsed, 2)
        }
        benchmark_results.append(res_entry)
        print(f"\n  [BENCHMARK] {c['name']}")
        print(f"    Resolved Origin: {orig_name}")
        print(f"    Resolved Destination: {dest_name}")
        print(f"    Direct Routes: {len(distinct_routes)} {distinct_routes[:6]}")
        print(f"    Pattern Match SQL: {t_sql_patterns:.2f} ms")
        print(f"    Trip Lookup SQL: {t_sql_trips:.2f} ms")
        print(f"    Total End-to-End Latency: {total_elapsed:.2f} ms")

    conn.close()
    return benchmark_results

def main():
    print("=" * 60)
    print("BMTC GTFS Preprocessing & SQLite Generation Pipeline")
    print("=" * 60)
    total_start = time.time()
    
    preflight_checks()
    stops_count, raw_json_sz, gz_json_sz = generate_stops_search_json()
    db_metrics = process_database()
    integrity_results = verify_integrity()
    benchmarks = run_benchmarks()
    
    total_duration = time.time() - total_start
    print("\n" + "=" * 60)
    print(f"ALL PIPELINE TASKS COMPLETED IN {total_duration:.2f} SECONDS")
    print("=" * 60)

    # Save summary report artifact
    report_artifact = {
        "pipeline_duration_seconds": round(total_duration, 2),
        "stops_search_json": {
            "path": STOPS_JSON_PATH,
            "count": stops_count,
            "raw_size_bytes": raw_json_sz,
            "raw_size_kb": round(raw_json_sz / 1024, 2),
            "gzip_size_bytes": gz_json_sz,
            "gzip_size_kb": round(gz_json_sz / 1024, 2),
            "compression_ratio_pct": round(gz_json_sz / raw_json_sz * 100, 2)
        },
        "database": db_metrics,
        "integrity": integrity_results,
        "benchmarks": benchmarks
    }
    
    summary_path = os.path.join(PROCESSED_DIR, "step7_summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(report_artifact, f, indent=2)
    print("Summary written to:", summary_path)

if __name__ == "__main__":
    main()
