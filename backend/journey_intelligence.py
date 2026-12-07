"""Isolated Journey Intelligence API combining route search, crowd, and reliability estimates."""

from contextlib import contextmanager
import sqlite3
from typing import Any, Literal, Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, field_validator

from backend.crowd_prediction import CrowdPredictionResponse, predict_crowd_baseline
from backend.database import get_db_connection
from backend.journey_ranking import RankedJourney, rank_journeys
from backend.reliability_prediction import (
    ReliabilityEstimateResponse,
    estimate_direct_route_reliability,
    estimate_transfer_option_reliability,
    estimate_two_transfer_option_reliability,
)
from backend.routes import (
    DirectRouteOption,
    ScheduledTrip,
    TransferOption,
    get_direct_routes,
    get_transfer_routes,
)
from backend.route_sources import provider as route_data_provider
from backend.schemas import StopDetail, VALID_DAYS, parse_gtfs_time_to_seconds
from backend.topology import TopologyCache, get_topology_cache
from backend.two_transfer import TwoTransferOption, search_two_transfer_routes

JourneyMode = Literal["direct", "one_transfer", "two_transfer"]
EnrichmentStatus = Literal["complete", "partial", "unavailable"]

INTELLIGENCE_DISCLAIMER = (
    "Crowd and reliability metrics are static GTFS schedule-based heuristic estimates "
    "(not real-time occupancy, live traffic, or historical bus delay observations). "
    "Original route results and ordering are preserved unchanged."
)

router = APIRouter(prefix="/api/journey", tags=["Journey Intelligence"])


class JourneyIntelligenceRequest(BaseModel):
    """Request payload for combined journey search + crowd + reliability enrichment."""

    from_stop_id: str = Field(..., description="BMTC origin stop ID")
    to_stop_id: str = Field(..., description="BMTC destination stop ID")
    day: Optional[str] = Field(None, description="Optional weekday filter: monday through sunday")
    departure_after: Optional[str] = Field(None, description="Optional earliest departure (HH:MM or HH:MM:SS)")
    modes: list[JourneyMode] = Field(
        default_factory=lambda: ["direct", "one_transfer", "two_transfer"],
        description="Journey modes to evaluate",
    )
    min_transfer_minutes: int = Field(5, ge=1, le=120)
    max_transfer_minutes: int = Field(45, ge=1, le=240)
    limit_per_mode: int = Field(5, ge=1, le=10)

    @field_validator("modes")
    @classmethod
    def _validate_modes(cls, value: list[JourneyMode]) -> list[JourneyMode]:
        if not value:
            raise ValueError("At least one journey mode must be specified.")
        deduped: list[JourneyMode] = []
        for mode in value:
            if mode not in deduped:
                deduped.append(mode)
        return deduped


class EnrichedDirectJourney(BaseModel):
    option: DirectRouteOption
    trip: ScheduledTrip
    leg_crowd: Optional[CrowdPredictionResponse] = None
    reliability: Optional[ReliabilityEstimateResponse] = None
    enrichment_status: EnrichmentStatus


class EnrichedTransferJourney(BaseModel):
    option: TransferOption
    leg1_crowd: Optional[CrowdPredictionResponse] = None
    leg2_crowd: Optional[CrowdPredictionResponse] = None
    reliability: Optional[ReliabilityEstimateResponse] = None
    enrichment_status: EnrichmentStatus


class EnrichedTwoTransferJourney(BaseModel):
    option: TwoTransferOption
    leg1_crowd: Optional[CrowdPredictionResponse] = None
    leg2_crowd: Optional[CrowdPredictionResponse] = None
    leg3_crowd: Optional[CrowdPredictionResponse] = None
    reliability: Optional[ReliabilityEstimateResponse] = None
    enrichment_status: EnrichmentStatus


class TwoTransferMetadata(BaseModel):
    returned_options_count: int
    total_matched_before_limit: Optional[int] = None
    total_count_is_exact: bool
    search_completed: bool
    search_truncated: bool
    truncation_reasons: list[str]
    search_horizon_minutes: int
    filter_departure_after: str
    timed_out: bool = False
    error_detail: Optional[str] = None


class JourneyIntelligenceResponse(BaseModel):
    from_stop: StopDetail
    to_stop: StopDetail
    filter_day: Optional[str] = None
    filter_departure_after: Optional[str] = None
    requested_modes: list[JourneyMode]
    direct_journeys: list[EnrichedDirectJourney]
    one_transfer_journeys: list[EnrichedTransferJourney]
    two_transfer_journeys: list[EnrichedTwoTransferJourney]
    two_transfer_metadata: Optional[TwoTransferMetadata] = None
    ranked_journeys: list[RankedJourney] = []
    best_journey: Optional[RankedJourney] = None
    ranking_method: str = "weighted_multi_criteria_v1"
    is_estimated: Literal[True] = True
    estimations_disclaimer: str = INTELLIGENCE_DISCLAIMER
    route_data_source: dict[str, Any]


def _compute_enrichment_status(items: list[Optional[Any]]) -> EnrichmentStatus:
    present = sum(1 for item in items if item is not None)
    if present == len(items):
        return "complete"
    if present == 0:
        return "unavailable"
    return "partial"


def _safe_crowd_lookup(
    stop_id: str,
    departure_time: str,
    day_col: Optional[str],
    route_id: Optional[str],
    topology: TopologyCache,
    conn_factory: Any,
    crowd_cache: dict[tuple[str, str, Optional[str], Optional[str]], CrowdPredictionResponse],
) -> Optional[CrowdPredictionResponse]:
    """Lookup crowd estimate with request-local deduplication and graceful fallback."""
    cache_key = (stop_id, departure_time, day_col, route_id)
    if cache_key in crowd_cache:
        return crowd_cache[cache_key]
    try:
        res = predict_crowd_baseline(
            stop_id=stop_id,
            departure_time=departure_time,
            day=day_col,
            route_id=route_id,
            topology=topology,
            conn_factory=conn_factory,
        )
        crowd_cache[cache_key] = res
        return res
    except Exception:
        return None


def _safe_reliability_call(fn: Any, *args: Any, **kwargs: Any) -> Optional[ReliabilityEstimateResponse]:
    try:
        return fn(*args, **kwargs)
    except Exception:
        return None


def compute_journey_intelligence(
    request: JourneyIntelligenceRequest,
    *,
    topology: Optional[TopologyCache] = None,
    conn_factory: Any = get_db_connection,
) -> JourneyIntelligenceResponse:
    """Orchestrate route search and non-destructive crowd + reliability enrichment."""
    orig_id = request.from_stop_id.strip()
    dest_id = request.to_stop_id.strip()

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
    if request.min_transfer_minutes > request.max_transfer_minutes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"min_transfer_minutes ({request.min_transfer_minutes}) cannot exceed "
                f"max_transfer_minutes ({request.max_transfer_minutes})."
            ),
        )

    day_col: Optional[str] = None
    if request.day is not None and request.day.strip():
        cleaned_day = request.day.strip().lower()
        if cleaned_day not in VALID_DAYS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid day parameter '{request.day}'. Must be one of: {', '.join(sorted(VALID_DAYS))}.",
            )
        day_col = cleaned_day

    dep_after_str: Optional[str] = None
    if request.departure_after is not None and request.departure_after.strip():
        dep_after_str = request.departure_after.strip()
        try:
            parse_gtfs_time_to_seconds(dep_after_str)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            )

    topo = topology if topology is not None else get_topology_cache(conn_factory=conn_factory)
    orig_info = topo.stop_meta.get(orig_id)
    if orig_info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Origin stop ID '{orig_id}' not found in BMTC dataset.",
        )
    dest_info = topo.stop_meta.get(dest_id)
    if dest_info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Destination stop ID '{dest_id}' not found in BMTC dataset.",
        )

    from_stop = StopDetail(
        stop_id=orig_info.stop_id,
        stop_name=orig_info.stop_name,
        stop_lat=orig_info.stop_lat,
        stop_lon=orig_info.stop_lon,
    )
    to_stop = StopDetail(
        stop_id=dest_info.stop_id,
        stop_name=dest_info.stop_name,
        stop_lat=dest_info.stop_lat,
        stop_lon=dest_info.stop_lon,
    )

    direct_journeys: list[EnrichedDirectJourney] = []
    one_transfer_journeys: list[EnrichedTransferJourney] = []
    two_transfer_journeys: list[EnrichedTwoTransferJourney] = []
    two_transfer_meta: Optional[TwoTransferMetadata] = None

    crowd_cache: dict[tuple[str, str, Optional[str], Optional[str]], CrowdPredictionResponse] = {}

    # Open one read-only SQLite connection for the duration of the request;
    # estimators and search_two_transfer_routes yield from shared_cf without closing it.
    with conn_factory() as shared_conn:

        @contextmanager
        def shared_cf():
            yield shared_conn

        # 1. Direct mode
        if "direct" in request.modes:
            direct_res = get_direct_routes(
                from_stop_id=orig_id,
                to_stop_id=dest_id,
                day=day_col,
                departure_after=dep_after_str,
                trip_limit_per_route=request.limit_per_mode,
            )
            for opt in direct_res.options:
                for trip in opt.trips:
                    if len(direct_journeys) >= request.limit_per_mode:
                        break
                    leg_crowd = _safe_crowd_lookup(
                        orig_id, trip.raw_departure_time, day_col, opt.route_id, topo, shared_cf, crowd_cache
                    )
                    rel = _safe_reliability_call(
                        estimate_direct_route_reliability,
                        opt,
                        trip,
                        orig_id,
                        dest_id,
                        day=day_col,
                        topology=topo,
                        conn_factory=shared_cf,
                    )
                    direct_journeys.append(
                        EnrichedDirectJourney(
                            option=opt,
                            trip=trip,
                            leg_crowd=leg_crowd,
                            reliability=rel,
                            enrichment_status=_compute_enrichment_status([leg_crowd, rel]),
                        )
                    )
                if len(direct_journeys) >= request.limit_per_mode:
                    break

        # 2. One-transfer mode
        if "one_transfer" in request.modes:
            transfer_res = get_transfer_routes(
                from_stop_id=orig_id,
                to_stop_id=dest_id,
                day=day_col,
                departure_after=dep_after_str,
                min_transfer_minutes=request.min_transfer_minutes,
                max_transfer_minutes=request.max_transfer_minutes,
                limit=request.limit_per_mode,
            )
            for opt in transfer_res.options:
                c1 = _safe_crowd_lookup(
                    orig_id, opt.leg1.raw_departure_time, day_col, opt.leg1.route_id, topo, shared_cf, crowd_cache
                )
                c2 = _safe_crowd_lookup(
                    opt.transfer_stop.stop_id,
                    opt.leg2.raw_departure_time,
                    day_col,
                    opt.leg2.route_id,
                    topo,
                    shared_cf,
                    crowd_cache,
                )
                rel = _safe_reliability_call(
                    estimate_transfer_option_reliability,
                    opt,
                    orig_id,
                    dest_id,
                    day=day_col,
                    topology=topo,
                    conn_factory=shared_cf,
                )
                one_transfer_journeys.append(
                    EnrichedTransferJourney(
                        option=opt,
                        leg1_crowd=c1,
                        leg2_crowd=c2,
                        reliability=rel,
                        enrichment_status=_compute_enrichment_status([c1, c2, rel]),
                    )
                )

        # 3. Two-transfer mode
        if "two_transfer" in request.modes:
            try:
                two_res = search_two_transfer_routes(
                    from_stop_id=orig_id,
                    to_stop_id=dest_id,
                    day=day_col,
                    departure_after=dep_after_str,
                    min_transfer_minutes=request.min_transfer_minutes,
                    max_transfer_minutes=request.max_transfer_minutes,
                    limit=request.limit_per_mode,
                    topology=topo,
                    conn_factory=shared_cf,
                )
                two_transfer_meta = TwoTransferMetadata(
                    returned_options_count=two_res.returned_options_count,
                    total_matched_before_limit=two_res.total_matched_before_limit,
                    total_count_is_exact=two_res.total_count_is_exact,
                    search_completed=two_res.search_completed,
                    search_truncated=two_res.search_truncated,
                    truncation_reasons=two_res.truncation_reasons,
                    search_horizon_minutes=two_res.search_horizon_minutes,
                    filter_departure_after=two_res.filter_departure_after,
                )
                for opt in two_res.options:
                    c1 = _safe_crowd_lookup(
                        orig_id, opt.leg1.raw_departure_time, day_col, opt.leg1.route_id, topo, shared_cf, crowd_cache
                    )
                    c2 = _safe_crowd_lookup(
                        opt.first_transfer_stop.stop_id,
                        opt.leg2.raw_departure_time,
                        day_col,
                        opt.leg2.route_id,
                        topo,
                        shared_cf,
                        crowd_cache,
                    )
                    c3 = _safe_crowd_lookup(
                        opt.second_transfer_stop.stop_id,
                        opt.leg3.raw_departure_time,
                        day_col,
                        opt.leg3.route_id,
                        topo,
                        shared_cf,
                        crowd_cache,
                    )
                    rel = _safe_reliability_call(
                        estimate_two_transfer_option_reliability,
                        opt,
                        orig_id,
                        dest_id,
                        day=day_col,
                        topology=topo,
                        conn_factory=shared_cf,
                    )
                    two_transfer_journeys.append(
                        EnrichedTwoTransferJourney(
                            option=opt,
                            leg1_crowd=c1,
                            leg2_crowd=c2,
                            leg3_crowd=c3,
                            reliability=rel,
                            enrichment_status=_compute_enrichment_status([c1, c2, c3, rel]),
                        )
                    )
            except HTTPException as exc:
                if exc.status_code == status.HTTP_504_GATEWAY_TIMEOUT and len(request.modes) > 1:
                    two_transfer_meta = TwoTransferMetadata(
                        returned_options_count=0,
                        total_matched_before_limit=None,
                        total_count_is_exact=False,
                        search_completed=False,
                        search_truncated=True,
                        truncation_reasons=["execution_timeout"],
                        search_horizon_minutes=180,
                        filter_departure_after=dep_after_str or "06:00:00",
                        timed_out=True,
                        error_detail="Two-transfer search timed out; other requested modes preserved.",
                    )
                else:
                    raise

    ranked_journeys, best_journey = rank_journeys(
        direct_journeys, one_transfer_journeys, two_transfer_journeys
    )

    return JourneyIntelligenceResponse(
        from_stop=from_stop,
        to_stop=to_stop,
        filter_day=day_col,
        filter_departure_after=dep_after_str,
        requested_modes=request.modes,
        direct_journeys=direct_journeys,
        one_transfer_journeys=one_transfer_journeys,
        two_transfer_journeys=two_transfer_journeys,
        two_transfer_metadata=two_transfer_meta,
        ranked_journeys=ranked_journeys,
        best_journey=best_journey,
        route_data_source=route_data_provider.status(),
    )


@router.post(
    "/intelligence",
    response_model=JourneyIntelligenceResponse,
    summary="Combined BMTC Journey Search with Crowd & Reliability Estimates",
    description=(
        "Executes requested direct, one-transfer, and two-transfer route searches and enriches "
        "each journey with static GTFS-based estimated crowd and reliability metrics."
    ),
)
def post_journey_intelligence(request: JourneyIntelligenceRequest) -> JourneyIntelligenceResponse:
    """Return combined route options enriched with estimated crowd and reliability metrics."""
    return compute_journey_intelligence(request)
