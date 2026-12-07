"""FastAPI application entrypoint for BMTC Reliability and Crowd Prediction API."""

import os
import sqlite3
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.database import get_db_connection, get_db_file_size, check_db_exists
from backend.journey_intelligence import router as journey_intelligence_router
from backend.routes import router as routes_router
from backend.route_sources import provider as route_data_provider

app = FastAPI(
    title="AI-Based BMTC Reliability and Crowd Prediction System API",
    description="Backend API providing schedule search and reliability metrics for BMTC transit.",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Restricted CORS configuration for local React/Vite development frontend
_DEFAULT_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
_env_origins = os.getenv("BMTC_CORS_ORIGINS", "").strip()
ORIGINS = (
    [o.strip() for o in _env_origins.split(",") if o.strip()]
    if _env_origins
    else _DEFAULT_ORIGINS
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class HealthResponse(BaseModel):
    status: str
    database_status: str
    database_file_size_bytes: int
    total_stops: int
    total_routes: int


class RouteDataSourceStatus(BaseModel):
    provider: str
    enabled: bool
    available: bool
    fetched_at: str | None = None
    cache_ttl_seconds: int
    reference: str
    fallback: str
    last_error: str | None = None


@app.get(
    "/api/health",
    response_model=HealthResponse,
    summary="Service Health Check",
    description="Verifies API status and read-only connectivity to the BMTC GTFS database.",
    tags=["System"],
)
def get_health() -> HealthResponse:
    """Verify database accessibility read-only and return system health metrics."""
    if not check_db_exists():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Transit database is not initialized or file is missing.",
        )
    try:
        file_size = get_db_file_size()
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) AS count FROM stops;")
            stops_count = int(cursor.fetchone()["count"])
            cursor.execute("SELECT COUNT(*) AS count FROM routes;")
            routes_count = int(cursor.fetchone()["count"])

        return HealthResponse(
            status="ok",
            database_status="connected_read_only",
            database_file_size_bytes=file_size,
            total_stops=stops_count,
            total_routes=routes_count,
        )
    except sqlite3.Error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to perform read-only query on transit database.",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal service health check failure.",
        )


@app.get(
    "/api/route-data/source",
    response_model=RouteDataSourceStatus,
    summary="Route data source and fallback status",
    tags=["System"],
)
def get_route_data_source_status() -> RouteDataSourceStatus:
    """Report provider configuration without making an upstream request."""
    return RouteDataSourceStatus(**route_data_provider.status())


app.include_router(routes_router)
app.include_router(journey_intelligence_router)

