# Data Quality Anomaly Log: BMTC GTFS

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
* **Preservation Status:** CONFIRMED PRESERVED in SQLite Database

### Ingestion & Processing Policy
1. **Raw Layer:** Original GTFS source files in `data/raw/` remain 100% unaltered.
2. **Processed Database:** Both sequence 10 and sequence 11 exist in table `stop_times` and `pattern_stops`.
3. **Application Display Rule:** When journey planning results are rendered in future UI steps, display logic can filter consecutive identical stops dynamically at query time without altering the underlying data.
