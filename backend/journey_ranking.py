"""Transparent, deterministic multi-criteria journey ranking for BMTC.

Combines static GTFS schedule duration, estimated crowd level, schedule-based
reliability, number of transfers, and transfer waiting time into a normalized
0-100 score. Does NOT modify route-search ordering or invent missing metrics.
"""

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, model_validator

JourneyTypeLabel = Literal["DIRECT", "ONE_TRANSFER", "TWO_TRANSFER"]

_JOURNEY_TYPE_ORDER: dict[JourneyTypeLabel, int] = {
    "DIRECT": 0,
    "ONE_TRANSFER": 1,
    "TWO_TRANSFER": 2,
}


class RankingWeights(BaseModel):
    """Configurable weights for multi-criteria journey ranking."""

    duration: float = Field(0.35, ge=0.0, le=1.0)
    crowd: float = Field(0.25, ge=0.0, le=1.0)
    reliability: float = Field(0.25, ge=0.0, le=1.0)
    transfers: float = Field(0.10, ge=0.0, le=1.0)
    transfer_wait: float = Field(0.05, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_positive_sum(self) -> "RankingWeights":
        total = self.duration + self.crowd + self.reliability + self.transfers + self.transfer_wait
        if total <= 0.0:
            raise ValueError("At least one ranking weight must be positive.")
        return self


class ScoringBreakdown(BaseModel):
    """Per-factor normalized scores (0.0-1.0, higher is better) and weights."""

    duration_minutes: float
    duration_score: float = Field(..., ge=0.0, le=1.0)
    crowd_level_summary: Optional[str] = None
    crowd_score: Optional[float] = Field(None, ge=0.0, le=1.0)
    reliability_level: Optional[str] = None
    reliability_score: Optional[float] = Field(None, ge=0.0, le=1.0)
    num_transfers: int = Field(..., ge=0, le=2)
    transfers_score: float = Field(..., ge=0.0, le=1.0)
    transfer_wait_minutes: float = Field(..., ge=0.0)
    transfer_wait_score: float = Field(..., ge=0.0, le=1.0)
    weights_used: RankingWeights
    active_weight_total: float = Field(..., gt=0.0)
    missing_metrics: list[str] = Field(default_factory=list)


class RankedJourney(BaseModel):
    """Ranked journey summary with recommendation label and scoring breakdown."""

    rank: int = Field(..., ge=1)
    overall_score: float = Field(..., ge=0.0, le=100.0)
    journey_type: JourneyTypeLabel
    source_index: int = Field(..., ge=0)
    route_summary: str
    departure_time: str
    arrival_time: str
    total_duration_minutes: float = Field(..., ge=0.0)
    recommendation_label: str
    best_journey: bool
    scoring_breakdown: ScoringBreakdown


class _CandidateRecord:
    """Internal normalized representation of a direct, 1-transfer, or 2-transfer journey."""

    __slots__ = (
        "journey_type",
        "source_index",
        "route_summary",
        "departure_time",
        "arrival_time",
        "duration_minutes",
        "num_transfers",
        "transfer_wait_minutes",
        "crowd_score",
        "crowd_level_summary",
        "reliability_score",
        "reliability_level",
    )

    def __init__(
        self,
        *,
        journey_type: JourneyTypeLabel,
        source_index: int,
        route_summary: str,
        departure_time: str,
        arrival_time: str,
        duration_minutes: float,
        num_transfers: int,
        transfer_wait_minutes: float,
        crowd_score: Optional[float],
        crowd_level_summary: Optional[str],
        reliability_score: Optional[float],
        reliability_level: Optional[str],
    ) -> None:
        self.journey_type = journey_type
        self.source_index = source_index
        self.route_summary = route_summary
        self.departure_time = departure_time
        self.arrival_time = arrival_time
        self.duration_minutes = float(duration_minutes)
        self.num_transfers = num_transfers
        self.transfer_wait_minutes = float(transfer_wait_minutes)
        self.crowd_score = crowd_score
        self.crowd_level_summary = crowd_level_summary
        self.reliability_score = reliability_score
        self.reliability_level = reliability_level


def _summarize_crowd(crowds: list[Optional[Any]]) -> tuple[Optional[float], Optional[str]]:
    """Compute average comfort score (1 - occupancy_ratio) and dominant crowd label."""
    valid = [c for c in crowds if c is not None]
    if not valid:
        return None, None
    avg_comfort = sum(1.0 - float(c.occupancy_ratio_estimate) for c in valid) / len(valid)
    avg_comfort = max(0.0, min(1.0, round(avg_comfort, 4)))
    tier_rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
    worst_label = max(valid, key=lambda c: tier_rank.get(c.crowd_level, 1)).crowd_level
    return avg_comfort, worst_label


def _extract_reliability(reliability: Optional[Any]) -> tuple[Optional[float], Optional[str]]:
    """Extract normalized reliability score (0-1) and level without inventing missing data."""
    if reliability is None:
        return None, None
    score = max(0.0, min(1.0, float(reliability.reliability_score_estimate)))
    return round(score, 4), str(reliability.reliability_level)


def _extract_candidates(
    direct_journeys: list[Any],
    one_transfer_journeys: list[Any],
    two_transfer_journeys: list[Any],
) -> list[_CandidateRecord]:
    candidates: list[_CandidateRecord] = []

    for idx, item in enumerate(direct_journeys):
        crowd_score, crowd_label = _summarize_crowd([item.leg_crowd])
        rel_score, rel_label = _extract_reliability(item.reliability)
        candidates.append(
            _CandidateRecord(
                journey_type="DIRECT",
                source_index=idx,
                route_summary=item.option.route_short_name,
                departure_time=item.trip.raw_departure_time,
                arrival_time=item.trip.raw_arrival_time,
                duration_minutes=item.trip.duration_minutes,
                num_transfers=0,
                transfer_wait_minutes=0.0,
                crowd_score=crowd_score,
                crowd_level_summary=crowd_label,
                reliability_score=rel_score,
                reliability_level=rel_label,
            )
        )

    for idx, item in enumerate(one_transfer_journeys):
        crowd_score, crowd_label = _summarize_crowd([item.leg1_crowd, item.leg2_crowd])
        rel_score, rel_label = _extract_reliability(item.reliability)
        opt = item.option
        candidates.append(
            _CandidateRecord(
                journey_type="ONE_TRANSFER",
                source_index=idx,
                route_summary=f"{opt.leg1.route_short_name} -> {opt.leg2.route_short_name}",
                departure_time=opt.leg1.raw_departure_time,
                arrival_time=opt.leg2.raw_arrival_time,
                duration_minutes=opt.total_journey_minutes,
                num_transfers=1,
                transfer_wait_minutes=opt.transfer_wait_minutes,
                crowd_score=crowd_score,
                crowd_level_summary=crowd_label,
                reliability_score=rel_score,
                reliability_level=rel_label,
            )
        )

    for idx, item in enumerate(two_transfer_journeys):
        crowd_score, crowd_label = _summarize_crowd(
            [item.leg1_crowd, item.leg2_crowd, item.leg3_crowd]
        )
        rel_score, rel_label = _extract_reliability(item.reliability)
        opt = item.option
        candidates.append(
            _CandidateRecord(
                journey_type="TWO_TRANSFER",
                source_index=idx,
                route_summary=(
                    f"{opt.leg1.route_short_name} -> "
                    f"{opt.leg2.route_short_name} -> "
                    f"{opt.leg3.route_short_name}"
                ),
                departure_time=opt.leg1.raw_departure_time,
                arrival_time=opt.leg3.raw_arrival_time,
                duration_minutes=opt.total_journey_minutes,
                num_transfers=2,
                transfer_wait_minutes=(
                    opt.first_transfer_wait_minutes + opt.second_transfer_wait_minutes
                ),
                crowd_score=crowd_score,
                crowd_level_summary=crowd_label,
                reliability_score=rel_score,
                reliability_level=rel_label,
            )
        )

    return candidates


def rank_journeys(
    direct_journeys: list[Any],
    one_transfer_journeys: list[Any],
    two_transfer_journeys: list[Any],
    *,
    weights: Optional[RankingWeights] = None,
) -> tuple[list[RankedJourney], Optional[RankedJourney]]:
    """Score and rank all available journeys deterministically.

    Returns `(ranked_journeys, best_journey)`. Returns `([], None)` when empty.
    """
    active_weights = weights if weights is not None else RankingWeights()
    candidates = _extract_candidates(
        direct_journeys, one_transfer_journeys, two_transfer_journeys
    )
    if not candidates:
        return [], None

    durations = [c.duration_minutes for c in candidates]
    min_dur = min(durations)
    max_dur = max(durations)
    dur_span = max_dur - min_dur

    waits = [c.transfer_wait_minutes for c in candidates]
    max_wait = max(waits)

    scored_rows: list[tuple[tuple[Any, ...], _CandidateRecord, float, ScoringBreakdown]] = []

    for c in candidates:
        duration_score = (
            1.0 if dur_span <= 0.0 else max(0.0, min(1.0, 1.0 - (c.duration_minutes - min_dur) / dur_span))
        )
        transfers_score = max(0.0, min(1.0, 1.0 - 0.5 * c.num_transfers))
        wait_score = (
            1.0 if max_wait <= 0.0 else max(0.0, min(1.0, 1.0 - c.transfer_wait_minutes / max_wait))
        )

        weighted_sum = (
            active_weights.duration * duration_score
            + active_weights.transfers * transfers_score
            + active_weights.transfer_wait * wait_score
        )
        active_weight_total = (
            active_weights.duration + active_weights.transfers + active_weights.transfer_wait
        )
        missing_metrics: list[str] = []

        if c.crowd_score is not None:
            weighted_sum += active_weights.crowd * c.crowd_score
            active_weight_total += active_weights.crowd
        else:
            missing_metrics.append("crowd")

        if c.reliability_score is not None:
            weighted_sum += active_weights.reliability * c.reliability_score
            active_weight_total += active_weights.reliability
        else:
            missing_metrics.append("reliability")

        overall_score = round((weighted_sum / active_weight_total) * 100.0, 2) if active_weight_total > 0.0 else 0.0

        breakdown = ScoringBreakdown(
            duration_minutes=round(c.duration_minutes, 2),
            duration_score=round(duration_score, 4),
            crowd_level_summary=c.crowd_level_summary,
            crowd_score=c.crowd_score,
            reliability_level=c.reliability_level,
            reliability_score=c.reliability_score,
            num_transfers=c.num_transfers,
            transfers_score=round(transfers_score, 4),
            transfer_wait_minutes=round(c.transfer_wait_minutes, 2),
            transfer_wait_score=round(wait_score, 4),
            weights_used=active_weights,
            active_weight_total=round(active_weight_total, 4),
            missing_metrics=missing_metrics,
        )

        sort_key = (
            -overall_score,
            round(c.duration_minutes, 4),
            c.num_transfers,
            round(c.transfer_wait_minutes, 4),
            _JOURNEY_TYPE_ORDER[c.journey_type],
            c.source_index,
        )
        scored_rows.append((sort_key, c, overall_score, breakdown))

    scored_rows.sort(key=lambda row: row[0])

    ranked: list[RankedJourney] = []
    for rank_idx, (_, c, overall_score, breakdown) in enumerate(scored_rows, start=1):
        is_best = rank_idx == 1
        if is_best:
            rec_label = "BEST JOURNEY"
        elif rank_idx <= 3 and overall_score >= 60.0:
            rec_label = "RECOMMENDED"
        else:
            rec_label = "ALTERNATIVE"

        ranked.append(
            RankedJourney(
                rank=rank_idx,
                overall_score=overall_score,
                journey_type=c.journey_type,
                source_index=c.source_index,
                route_summary=c.route_summary,
                departure_time=c.departure_time,
                arrival_time=c.arrival_time,
                total_duration_minutes=round(c.duration_minutes, 2),
                recommendation_label=rec_label,
                best_journey=is_best,
                scoring_breakdown=breakdown,
            )
        )

    return ranked, ranked[0]
