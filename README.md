# AI-Based BMTC Reliability and Crowd Prediction System

An offline-first Bengaluru Metropolitan Transport Corporation (BMTC) transit planner that combines schedule-aware multi-transfer route search with GTFS-based crowd estimation, schedule reliability scoring, multi-criteria AI journey ranking, and an interactive React + TypeScript web interface.

> **Important Note on Estimates:** All crowd levels (`LOW`, `MEDIUM`, `HIGH`), occupancy ratios, and reliability scores returned by the production API are **static GTFS schedule-based heuristic estimates**—they are **not** real-time passenger counts, live GPS bus locations, or historical delay observations.

---

## Problem Statement

Commuters in Bengaluru frequently rely on multi-leg BMTC bus journeys across thousands of stops and routes, yet standard timetable lookups rarely surface expected crowding, transfer vulnerability, or a unified way to compare direct vs. transfer options.

## Objectives

1. **Multi-Mode GTFS Routing:** Support fast direct, 1-transfer, and bounded 2-transfer bus journey searches across BMTC's static GTFS network.
2. **Estimated Crowd Prediction:** Classify each journey leg into `LOW`, `MEDIUM`, or `HIGH` estimated crowd levels using schedule, time-of-day, weekday, and stop-connectivity heuristics.
3. **Schedule Reliability & Transfer-Risk Estimation:** Quantify schedule exposure and transfer buffer vulnerability (`HIGH`, `MODERATE`, `LOW`).
4. **AI Journey Ranking:** Score and rank all candidate journeys on a 0–100 scale and highlight the `BEST JOURNEY` while preserving original route-search order.
5. **Accessible Web Experience:** Provide stop autocomplete, route catalog browsing, side-by-side journey comparison, and an interactive crowd visualization viewer.

---

## Key Features

- **Journey Planner (`Plan Journey`):** Autocomplete across `10,128` BMTC stops (`public/data/stops_search.json`), swap button, keyboard navigation, day/time filters, and `Direct` / `1-Transfer` / `2-Transfer` mode toggles.
- **Journey Comparison & `BEST JOURNEY`:** Ranked journey cards, comparison table, expandable per-factor scoring breakdown, and schedule-based disclaimers.
- **Interactive Crowd Image Viewer:** Click any journey card or comparison row to inspect its estimated crowd visualization (`LOW`, `MEDIUM`, `HIGH`), shuffle between two local category views, and view API-derived occupancy estimates.
- **BMTC Routes Catalog (`Routes`):** Searchable, paginated catalog of all `5,063` BMTC routes with terminal stops, pattern counts, and service descriptions.
- **Project Documentation (`About`):** Built-in explanation of methodology, architecture, tech stack, and limitations.

---

## Architecture & Technology Stack

- **Frontend:** React `19.3.1`, TypeScript `~7.0.2`, Vite `8.3.6`, Tailwind CSS `4.3.5`, `lucide-react`, `oxlint`
- **Backend:** Python `3.13.3`, FastAPI `0.162.0`, Uvicorn `0.30.6`, Pydantic `2.9.2`
- **Database:** Read-only SQLite (`data/processed/bmtc_gtfs.db`, `393.14` MB) built from BMTC GTFS feeds (`scripts/process_gtfs.py`)
- **Isolated ML Prototype (Offline Experiment):** `scikit-learn` (`HistGradientBoostingClassifier`, `RandomForestClassifier`) and `joblib` in `backend/ml_experiments/`

### Folder Structure

```text
bmtc/
├── backend/
│   ├── main.py                    # FastAPI entrypoint, CORS, /api/health
│   ├── database.py                # Read-only SQLite connection manager
│   ├── schemas.py                 # Shared GTFS time & stop schemas
│   ├── topology.py                # In-memory TopologyCache for patterns & service masks
│   ├── routes.py                  # /api/routes, /direct, /transfer, /two-transfer
│   ├── two_transfer.py            # Bounded 3-round 2-transfer search engine
│   ├── crowd_prediction.py        # Stage 4A GTFS crowd baseline (LOW/MEDIUM/HIGH)
│   ├── reliability_prediction.py  # Stage 5A schedule reliability & transfer-risk estimator
│   ├── journey_ranking.py         # Phase 6 weighted multi-criteria journey ranker
│   ├── journey_intelligence.py    # POST /api/journey/intelligence orchestrator
│   └── ml_experiments/            # Isolated Stage 4B synthetic ML training & artifacts
├── src/
│   ├── App.tsx                    # Main app shell, navbar, Hero, Plan Journey form
│   ├── api/journeyApi.ts          # Typed fetch client for intelligence & routes catalog
│   ├── types/journey.ts           # TypeScript request/response contracts
│   ├── components/
│   │   ├── JourneyResults.tsx     # Comparison table, ranked cards, breakdown, legend
│   │   ├── CrowdViewerModal.tsx   # Interactive crowd image modal + shuffle
│   │   ├── CrowdLegend.tsx        # LOW / MEDIUM / HIGH visual legend
│   │   ├── RoutesPage.tsx         # Searchable BMTC route catalog view
│   │   └── AboutPage.tsx          # System methodology & limitations page
│   └── assets/crowd/              # Six local crowd visualization images
├── scripts/
│   ├── process_gtfs.py            # Builds bmtc_gtfs.db & stops_search.json from GTFS
│   └── generate_synthetic_crowd_dataset.py
├── scratch/                       # Focused backend unit & integration test suites
├── docs/API.md                    # Complete endpoint reference
├── requirements.txt               # Python backend dependencies
└── .env.example                   # Environment variable template
```

---

## Installation & Startup

### Prerequisites
- Python `3.11+` (tested on `3.13.3`)
- Node.js `18+` and `npm`
- GTFS database at `data/processed/bmtc_gtfs.db` (generated via `python scripts/process_gtfs.py` if raw GTFS files are present in `data/raw/bmtc_gtfs/`)

### 1. Backend Setup
```powershell
pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend Setup
```powershell
npm install
copy .env.example .env
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/` (or `http://localhost:5173/`) in your browser. Interactive Swagger docs are available at `http://127.0.0.1:8000/docs`.

---

## Database & GTFS Information

- **Source:** Static BMTC GTFS feed processed by `scripts/process_gtfs.py`.
- **Verified Counts (`data/processed/step7_summary.json`):** `10,128` stops, `5,063` routes, `69,642` trips, `8,878` unique trip patterns, `275,859` pattern stops, `2,238,693` stop times, `61` calendar rows.
- **Safety:** `backend/database.py` opens SQLite strictly in read-only mode (`?mode=ro` and `PRAGMA query_only = ON;`).

---

## Methodology

### Crowd Prediction (`backend/crowd_prediction.py`)
- Uses static GTFS heuristics: peak time-of-day window (`MORNING_PEAK`, `EVENING_PEAK`, `SHOULDER`, `MIDDAY`, `OFF_PEAK`), weekday vs. weekend weight, stop pattern connectivity, and scheduled trip frequency near the departure window.
- Outputs `LOW`, `MEDIUM`, or `HIGH`, `occupancy_ratio_estimate` (`0.0`–`1.0`), `visual_tier_index` (`0`–`2`), `is_estimated: true`, and an explicit disclaimer.
- *(Note: `backend/ml_experiments/train_crowd_model.py` contains a separate offline `HistGradientBoostingClassifier` prototype trained on synthetic data (`accuracy=0.7583`, `macro_f1=0.7466`); it is not connected to the API or validated on real passenger counts.)*

### Schedule Reliability (`backend/reliability_prediction.py`)
- Evaluates scheduled duration, intermediate stop count, peak-hour departure, weekday effect, hub connectivity degree, and transfer wait buffer / next-bus headway to produce `risk_score_estimate`, `reliability_score_estimate`, `reliability_level` (`HIGH`, `MODERATE`, `LOW`), and `risk_factors`.

### AI Journey Ranking (`backend/journey_ranking.py`)
- Combines normalized metrics into a deterministic `0–100` `overall_score` using default weights:
  - **Travel duration:** `35%`
  - **Estimated crowd:** `25%`
  - **Schedule reliability:** `25%`
  - **Number of transfers:** `10%`
  - **Transfer waiting time:** `5%`
- Missing crowd or reliability metrics are never fabricated; active weights re-normalize over available metrics.
- Rank `#1` is marked `BEST JOURNEY` (`best_journey: true`).

---

## API Documentation

See [docs/API.md](docs/API.md) for full endpoint schemas, parameters, request/response examples, and error responses.

---

## Limitations & Future Improvements

### Limitations
- No real-time GTFS-RT vehicle positions, live traffic, or actual passenger-counter ground truth.
- Heavy 2-transfer corridors can occasionally hit the bounded search timeout (`HTTP 504` when `two_transfer`-only, or partial fallback when combined with other modes).
- Frontend automated unit/E2E tests are not yet configured in `package.json`.

### Future Improvements
- Integrate live GTFS-RT / GPS telemetry and real APC (Automated Passenger Counter) data to calibrate crowd and delay models.
- Add user-configurable ranking weights in the UI.
- Add Vitest / Playwright automated frontend tests.
