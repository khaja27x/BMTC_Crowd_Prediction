export type JourneyMode = 'direct' | 'one_transfer' | 'two_transfer'

export type JourneyTypeLabel = 'DIRECT' | 'ONE_TRANSFER' | 'TWO_TRANSFER'

export type CrowdLevel = 'LOW' | 'MEDIUM' | 'HIGH'

export type ReliabilityLevel = 'HIGH' | 'MODERATE' | 'LOW'

export type EnrichmentStatus = 'complete' | 'partial' | 'unavailable'

export interface StopDetail {
  stop_id: string
  stop_name: string
  stop_lat: number
  stop_lon: number
}

export interface JourneyIntelligenceRequest {
  from_stop_id: string
  to_stop_id: string
  day?: string | null
  departure_after?: string | null
  modes: JourneyMode[]
  min_transfer_minutes?: number
  max_transfer_minutes?: number
  limit_per_mode?: number
}

export interface CrowdPredictionResponse {
  stop_id: string
  stop_name: string
  route_id?: string | null
  day?: string | null
  departure_time: string
  crowd_level: CrowdLevel
  occupancy_ratio_estimate: number
  visual_tier_index: number
  is_estimated: true
  prediction_method: string
  disclaimer: string
}

export interface ReliabilityEstimateResponse {
  journey_type: JourneyTypeLabel
  day?: string | null
  risk_score_estimate: number
  reliability_score_estimate: number
  reliability_level: ReliabilityLevel
  risk_factors: string[]
  is_estimated: true
  prediction_method: string
  disclaimer: string
}

export interface ScheduledTrip {
  trip_id: string
  service_id: string
  trip_headsign?: string | null
  raw_departure_time: string
  normalized_departure_time: string
  departure_day_offset: number
  raw_arrival_time: string
  normalized_arrival_time: string
  arrival_day_offset: number
  duration_minutes: number
}

export interface DirectRouteOption {
  route_id: string
  route_short_name: string
  route_long_name: string
  pattern_id: string
  direction_id?: number | null
  trips: ScheduledTrip[]
}

export interface TransferLeg {
  route_id: string
  route_short_name: string
  route_long_name: string
  pattern_id: string
  trip_id: string
  service_id: string
  trip_headsign?: string | null
  raw_departure_time: string
  normalized_departure_time: string
  departure_day_offset: number
  raw_arrival_time: string
  normalized_arrival_time: string
  arrival_day_offset: number
  duration_minutes: number
  source_sequence: number
  destination_sequence: number
}

export interface TransferOption {
  transfer_stop: StopDetail
  leg1: TransferLeg
  leg2: TransferLeg
  transfer_wait_minutes: number
  total_journey_minutes: number
}

export interface TwoTransferOption {
  first_transfer_stop: StopDetail
  second_transfer_stop: StopDetail
  leg1: TransferLeg
  leg2: TransferLeg
  leg3: TransferLeg
  first_transfer_wait_minutes: number
  second_transfer_wait_minutes: number
  total_journey_minutes: number
}

export interface EnrichedDirectJourney {
  option: DirectRouteOption
  trip: ScheduledTrip
  leg_crowd?: CrowdPredictionResponse | null
  reliability?: ReliabilityEstimateResponse | null
  enrichment_status: EnrichmentStatus
}

export interface EnrichedTransferJourney {
  option: TransferOption
  leg1_crowd?: CrowdPredictionResponse | null
  leg2_crowd?: CrowdPredictionResponse | null
  reliability?: ReliabilityEstimateResponse | null
  enrichment_status: EnrichmentStatus
}

export interface EnrichedTwoTransferJourney {
  option: TwoTransferOption
  leg1_crowd?: CrowdPredictionResponse | null
  leg2_crowd?: CrowdPredictionResponse | null
  leg3_crowd?: CrowdPredictionResponse | null
  reliability?: ReliabilityEstimateResponse | null
  enrichment_status: EnrichmentStatus
}

export interface TwoTransferMetadata {
  returned_options_count: number
  total_matched_before_limit?: number | null
  total_count_is_exact: boolean
  search_completed: boolean
  search_truncated: boolean
  truncation_reasons: string[]
  search_horizon_minutes: number
  filter_departure_after: string
  timed_out: boolean
  error_detail?: string | null
}

export interface RankingWeights {
  duration: number
  crowd: number
  reliability: number
  transfers: number
  transfer_wait: number
}

export interface ScoringBreakdown {
  duration_minutes: number
  duration_score: number
  crowd_level_summary?: string | null
  crowd_score?: number | null
  reliability_level?: string | null
  reliability_score?: number | null
  num_transfers: number
  transfers_score: number
  transfer_wait_minutes: number
  transfer_wait_score: number
  weights_used: RankingWeights
  active_weight_total: number
  missing_metrics: string[]
}

export interface RankedJourney {
  rank: number
  overall_score: number
  journey_type: JourneyTypeLabel
  source_index: number
  route_summary: string
  departure_time: string
  arrival_time: string
  total_duration_minutes: number
  recommendation_label: string
  best_journey: boolean
  scoring_breakdown: ScoringBreakdown
}

export interface JourneyIntelligenceResponse {
  from_stop: StopDetail
  to_stop: StopDetail
  filter_day?: string | null
  filter_departure_after?: string | null
  requested_modes: JourneyMode[]
  direct_journeys: EnrichedDirectJourney[]
  one_transfer_journeys: EnrichedTransferJourney[]
  two_transfer_journeys: EnrichedTwoTransferJourney[]
  two_transfer_metadata?: TwoTransferMetadata | null
  ranked_journeys: RankedJourney[]
  best_journey?: RankedJourney | null
  ranking_method: string
  is_estimated: true
  estimations_disclaimer: string
  route_data_source?: RouteDataSourceStatus
}

export interface RouteDataSourceStatus {
  provider: string
  enabled: boolean
  available: boolean
  fetched_at?: string | null
  cache_ttl_seconds: number
  reference: string
  fallback: string
  last_error?: string | null
}

export interface RouteCatalogItem {
  route_id: string
  route_short_name: string
  route_long_name: string
  route_desc?: string | null
  start_stop_name?: string | null
  end_stop_name?: string | null
  pattern_count: number
  max_stops?: number | null
}

export interface RouteCatalogResponse {
  total_routes: number
  limit: number
  offset: number
  routes: RouteCatalogItem[]
}
