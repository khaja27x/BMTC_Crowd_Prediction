# BMTC API Documentation

Base URL (local development): `http://127.0.0.1:8000`
Interactive OpenAPI docs: `GET /docs` and `GET /redoc`

---

## 1. Health Check

- **Method & URL:** `GET /api/health`
- **Parameters:** None
- **Response (`200 OK`):**
  ```json
  {
    "status": "ok",
    "database_status": "connected_read_only",
    "database_file_size_bytes": 412241920,
    "total_stops": 10128,
    "total_routes": 5063
  }
  ```
- **Error Responses:**
  - `503 Service Unavailable`: GTFS database file missing or read-only query failed.
  - `500 Internal Server Error`: Unexpected health-check error.

---

## 2. BMTC Routes Catalog

- **Method & URL:** `GET /api/routes`
- **Query Parameters:**
  - `q` (`string`, optional): Case-insensitive substring filter on `route_short_name`, `route_long_name`, or `route_desc`.
  - `limit` (`int`, optional, default `24`, range `1..100`): Page size.
  - `offset` (`int`, optional, default `0`, `>= 0`): Pagination offset.
- **Response (`200 OK`):**
  ```json
  {
    "total_routes": 5063,
    "limit": 24,
    "offset": 0,
    "routes": [
      {
        "route_id": "BMTC:78a8efcbaaa1",
        "route_short_name": "104",
        "route_long_name": "Kempegowda Bus Station(Majestic/KBS) ⇔ Sadashivanagara",
        "route_desc": "Mobile ticketing; Ordinary",
        "start_stop_name": "Kempegowda Bus Station(Majestic/KBS)",
        "end_stop_name": "Sadashivanagara",
        "pattern_count": 2,
        "max_stops": 11
      }
    ]
  }
  ```
- **Error Responses:**
  - `422 Unprocessable Content`: Invalid `limit` or `offset` bounds.
  - `500 Internal Server Error`: SQLite query error.

---

## 3. Direct Route Search

- **Method & URL:** `GET /api/routes/direct`
- **Query Parameters:**
  - `from_stop_id` (`string`, required)
  - `to_stop_id` (`string`, required)
  - `day` (`string`, optional): `monday`..`sunday`
  - `departure_after` (`string`, optional): `HH:MM` or `HH:MM:SS` (supports overnight `>=24:00:00`)
  - `trip_limit_per_route` (`int`, optional, default `5`, range `1..25`)
- **Error Responses:** `400` (same/empty stop), `404` (stop not found), `422` (invalid `day`, `departure_after`, or bounds), `500` (DB error).

---

## 4. One-Transfer Route Search

- **Method & URL:** `GET /api/routes/transfer`
- **Query Parameters:**
  - `from_stop_id` (`string`, required)
  - `to_stop_id` (`string`, required)
  - `day` (`string`, optional): `monday`..`sunday`
  - `departure_after` (`string`, optional): `HH:MM` or `HH:MM:SS`
  - `min_transfer_minutes` (`int`, optional, default `5`, range `1..120`)
  - `max_transfer_minutes` (`int`, optional, default `45`, range `1..240`)
  - `limit` (`int`, optional, default `5`, range `1..20`)
- **Error Responses:** `400`, `404`, `422` (`min_transfer_minutes > max_transfer_minutes` or invalid fields), `500`.

---

## 5. Two-Transfer Route Search

- **Method & URL:** `GET /api/routes/two-transfer`
- **Query Parameters:**
  - `from_stop_id` (`string`, required)
  - `to_stop_id` (`string`, required)
  - `day` (`string`, optional): `monday`..`sunday`
  - `departure_after` (`string`, optional, default `06:00:00`): `HH:MM` or `HH:MM:SS`
  - `min_transfer_minutes` (`int`, optional, default `5`, range `1..120`)
  - `max_transfer_minutes` (`int`, optional, default `45`, range `1..240`)
  - `limit` (`int`, optional, default `5`, range `1..10`)
- **Error Responses:** `400`, `404`, `422`, `504 Gateway Timeout` (bounded execution timeout exceeded), `500`.

---

## 6. Combined Journey Intelligence & AI Ranking

- **Method & URL:** `POST /api/journey/intelligence`
- **Request Body (`application/json`):**
  ```json
  {
    "from_stop_id": "5zunAhWl",
    "to_stop_id": "Bv2Ha4s7",
    "day": "monday",
    "departure_after": "08:00",
    "modes": ["direct", "one_transfer", "two_transfer"],
    "min_transfer_minutes": 5,
    "max_transfer_minutes": 45,
    "limit_per_mode": 5
  }
  ```
- **Response (`200 OK`, abbreviated):**
  ```json
  {
    "from_stop": {
      "stop_id": "5zunAhWl",
      "stop_name": "Kempegowda Bus Station(Majestic/KBS)",
      "stop_lat": 12.97675,
      "stop_lon": 77.57129
    },
    "to_stop": {
      "stop_id": "Bv2Ha4s7",
      "stop_name": "White field Bus Stand",
      "stop_lat": 12.97014,
      "stop_lon": 77.74999
    },
    "filter_day": "monday",
    "filter_departure_after": "08:00",
    "requested_modes": ["direct", "one_transfer"],
    "direct_journeys": ["..."],
    "one_transfer_journeys": ["..."],
    "two_transfer_journeys": [],
    "two_transfer_metadata": null,
    "ranked_journeys": [
      {
        "rank": 1,
        "overall_score": 64.75,
        "journey_type": "DIRECT",
        "source_index": 1,
        "route_summary": "335-G",
        "departure_time": "12:30:59",
        "arrival_time": "13:30:19",
        "total_duration_minutes": 59.3,
        "recommendation_label": "BEST JOURNEY",
        "best_journey": true,
        "scoring_breakdown": {
          "duration_minutes": 59.3,
          "duration_score": 1.0,
          "crowd_level_summary": "HIGH",
          "crowd_score": 0.31,
          "reliability_level": "LOW",
          "reliability_score": 0.28,
          "num_transfers": 0,
          "transfers_score": 1.0,
          "transfer_wait_minutes": 0.0,
          "transfer_wait_score": 1.0,
          "weights_used": {
            "duration": 0.35,
            "crowd": 0.25,
            "reliability": 0.25,
            "transfers": 0.1,
            "transfer_wait": 0.05
          },
          "active_weight_total": 1.0,
          "missing_metrics": []
        }
      }
    ],
    "best_journey": { "rank": 1, "recommendation_label": "BEST JOURNEY" },
    "ranking_method": "weighted_multi_criteria_v1",
    "is_estimated": true,
    "estimations_disclaimer": "Crowd and reliability metrics are static GTFS schedule-based heuristic estimates (not real-time occupancy, live traffic, or historical bus delay observations). Original route results and ordering are preserved unchanged."
  }
  ```
- **Error Responses:**
  - `400 Bad Request`: Empty or identical origin/destination stop IDs.
  - `404 Not Found`: Origin or destination `stop_id` not found in GTFS dataset.
  - `422 Unprocessable Content`: Invalid `day`, `departure_after`, empty `modes`, or `min_transfer_minutes > max_transfer_minutes`.
  - `504 Gateway Timeout`: `two_transfer`-only search timed out (for multi-mode requests, `two_transfer_metadata.timed_out = true` and other modes are preserved).
