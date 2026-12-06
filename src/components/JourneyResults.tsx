import { useState } from 'react'
import {
  AlertTriangle,
  Award,
  Bus,
  ChevronDown,
  ChevronUp,
  Clock,
  Info,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Users,
} from 'lucide-react'
import type {
  JourneyIntelligenceResponse,
  JourneyTypeLabel,
  RankedJourney,
} from '../types/journey'
import CrowdLegend from './CrowdLegend'
import CrowdViewerModal from './CrowdViewerModal'

interface JourneyResultsProps {
  data: JourneyIntelligenceResponse | null
  isLoading: boolean
  error: string | null
  onRetry: () => void
}

function getCrowdBadgeClass(level?: string | null): string {
  switch (level) {
    case 'LOW':
      return 'bg-emerald-100 text-emerald-800 border-emerald-300'
    case 'MEDIUM':
      return 'bg-amber-100 text-amber-800 border-amber-300'
    case 'HIGH':
      return 'bg-rose-100 text-rose-800 border-rose-300'
    default:
      return 'bg-slate-100 text-slate-600 border-slate-300'
  }
}

function getReliabilityBadgeClass(level?: string | null): string {
  switch (level) {
    case 'HIGH':
      return 'bg-emerald-100 text-emerald-800 border-emerald-300'
    case 'MODERATE':
      return 'bg-amber-100 text-amber-800 border-amber-300'
    case 'LOW':
      return 'bg-rose-100 text-rose-800 border-rose-300'
    default:
      return 'bg-slate-100 text-slate-600 border-slate-300'
  }
}

function formatJourneyType(type: JourneyTypeLabel): string {
  switch (type) {
    case 'DIRECT':
      return 'DIRECT'
    case 'ONE_TRANSFER':
      return 'ONE_TRANSFER'
    case 'TWO_TRANSFER':
      return 'TWO_TRANSFER'
  }
}

function getTransferStopsSummary(
  ranked: RankedJourney,
  data: JourneyIntelligenceResponse,
): string | null {
  if (ranked.journey_type === 'ONE_TRANSFER') {
    const item = data.one_transfer_journeys[ranked.source_index]
    if (!item) return null
    return `Transfer at ${item.option.transfer_stop.stop_name}`
  }
  if (ranked.journey_type === 'TWO_TRANSFER') {
    const item = data.two_transfer_journeys[ranked.source_index]
    if (!item) return null
    return `Transfers at ${item.option.first_transfer_stop.stop_name} -> ${item.option.second_transfer_stop.stop_name}`
  }
  return null
}

function JourneyCard({
  ranked,
  data,
  onSelect,
}: {
  ranked: RankedJourney
  data: JourneyIntelligenceResponse
  onSelect: () => void
}) {
  const [expanded, setExpanded] = useState(false)
  const { scoring_breakdown: sb } = ranked
  const transferSummary = getTransferStopsSummary(ranked, data)

  return (
    <article
      role="button"
      tabIndex={0}
      onClick={onSelect}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onSelect()
        }
      }}
      aria-label={`View crowd visualization for ${ranked.route_summary}`}
      className={`rounded-2xl p-4 sm:p-5 border transition-all text-left shadow-sm cursor-pointer hover:shadow-md focus:outline-none focus:ring-2 focus:ring-[#13845B]/40 ${
        ranked.best_journey
          ? 'bg-[#F5F5F0] border-[#13845B] ring-2 ring-[#13845B]/20'
          : 'bg-[#F5F5F0]/95 border-slate-200/90 hover:border-[#13845B]/60'
      }`}
    >
      {/* Top Row: Rank, Recommendation, Type & Score */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center justify-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#1D2523] text-white">
            #{ranked.rank}
          </span>
          {ranked.best_journey ? (
            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-bold bg-[#13845B] text-white">
              <Award className="w-3.5 h-3.5" />
              {ranked.recommendation_label}
            </span>
          ) : (
            <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-white text-[#1D2523] border border-slate-300">
              {ranked.recommendation_label}
            </span>
          )}
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-white text-slate-700 border border-slate-200">
            {formatJourneyType(ranked.journey_type)}
          </span>
        </div>

        <div className="flex items-baseline gap-1 text-[#1D2523]">
          <span className="text-[11px] uppercase tracking-wider font-semibold text-slate-500">
            Score
          </span>
          <span className="text-lg font-extrabold text-[#13845B]">
            {ranked.overall_score.toFixed(1)}
          </span>
          <span className="text-xs text-slate-500">/100</span>
        </div>
      </div>

      {/* Route Summary & Timing */}
      <div className="mt-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-2 text-[#1D2523] font-bold text-base sm:text-lg">
            <Bus className="w-4 h-4 text-[#13845B] shrink-0" />
            <span>{ranked.route_summary}</span>
          </div>
          {transferSummary && (
            <p className="mt-0.5 text-xs text-slate-600 font-medium">
              {transferSummary}
            </p>
          )}
        </div>

        <div className="flex items-center gap-3 text-xs sm:text-sm font-semibold text-[#1D2523] bg-white/80 px-3 py-1.5 rounded-xl border border-slate-200/80 self-start sm:self-auto">
          <span>{ranked.departure_time}</span>
          <span className="text-slate-400">→</span>
          <span>{ranked.arrival_time}</span>
        </div>
      </div>

      {/* Key Metrics Grid */}
      <div className="mt-3.5 grid grid-cols-2 sm:grid-cols-4 gap-2.5">
        <div className="rounded-xl bg-white/85 border border-slate-200/80 px-3 py-2">
          <div className="flex items-center gap-1 text-[11px] font-semibold text-slate-500 uppercase">
            <Clock className="w-3.5 h-3.5 text-[#13845B]" />
            <span>Duration</span>
          </div>
          <div className="mt-0.5 text-sm font-bold text-[#1D2523]">
            {ranked.total_duration_minutes.toFixed(1)} min
          </div>
        </div>

        <div className="rounded-xl bg-white/85 border border-slate-200/80 px-3 py-2">
          <div className="text-[11px] font-semibold text-slate-500 uppercase">
            Transfers
          </div>
          <div className="mt-0.5 text-sm font-bold text-[#1D2523]">
            {sb.num_transfers}
            {sb.num_transfers > 0 && (
              <span className="ml-1.5 text-xs font-medium text-slate-600">
                (wait {sb.transfer_wait_minutes.toFixed(1)}m)
              </span>
            )}
          </div>
        </div>

        <div className="rounded-xl bg-white/85 border border-slate-200/80 px-3 py-2">
          <div className="flex items-center gap-1 text-[11px] font-semibold text-slate-500 uppercase">
            <Users className="w-3.5 h-3.5 text-[#13845B]" />
            <span>Est. Crowd</span>
          </div>
          <div className="mt-1">
            <span
              className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-bold border ${getCrowdBadgeClass(
                sb.crowd_level_summary,
              )}`}
            >
              {sb.crowd_level_summary ?? 'UNAVAILABLE'}
            </span>
          </div>
        </div>

        <div className="rounded-xl bg-white/85 border border-slate-200/80 px-3 py-2">
          <div className="flex items-center gap-1 text-[11px] font-semibold text-slate-500 uppercase">
            <ShieldCheck className="w-3.5 h-3.5 text-[#13845B]" />
            <span>Est. Reliability</span>
          </div>
          <div className="mt-1">
            <span
              className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-bold border ${getReliabilityBadgeClass(
                sb.reliability_level,
              )}`}
            >
              {sb.reliability_level ?? 'UNAVAILABLE'}
            </span>
          </div>
        </div>
      </div>

      {/* Expandable Scoring Breakdown */}
      <div className="mt-3 pt-2.5 border-t border-slate-200/80">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              setExpanded((prev) => !prev)
            }}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#13845B] hover:underline cursor-pointer"
          >
          {expanded ? (
            <>
              <ChevronUp className="w-3.5 h-3.5" />
              <span>Hide scoring breakdown</span>
            </>
          ) : (
            <>
              <ChevronDown className="w-3.5 h-3.5" />
              <span>View scoring breakdown</span>
            </>
          )}
          </button>
          <span className="text-[11px] font-semibold text-[#13845B]">
            Click card for crowd visual →
          </span>
        </div>

        {expanded && (
          <div className="mt-2.5 grid grid-cols-2 sm:grid-cols-5 gap-2 text-xs bg-white/90 rounded-xl p-3 border border-slate-200/80">
            <div>
              <span className="text-slate-500 block">
                Duration ({Math.round(sb.weights_used.duration * 100)}%)
              </span>
              <span className="font-bold text-[#1D2523]">
                {(sb.duration_score * 100).toFixed(0)}/100
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">
                Crowd ({Math.round(sb.weights_used.crowd * 100)}%)
              </span>
              <span className="font-bold text-[#1D2523]">
                {sb.crowd_score !== null && sb.crowd_score !== undefined
                  ? `${(sb.crowd_score * 100).toFixed(0)}/100`
                  : 'N/A'}
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">
                Reliability ({Math.round(sb.weights_used.reliability * 100)}%)
              </span>
              <span className="font-bold text-[#1D2523]">
                {sb.reliability_score !== null &&
                sb.reliability_score !== undefined
                  ? `${(sb.reliability_score * 100).toFixed(0)}/100`
                  : 'N/A'}
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">
                Transfers ({Math.round(sb.weights_used.transfers * 100)}%)
              </span>
              <span className="font-bold text-[#1D2523]">
                {(sb.transfers_score * 100).toFixed(0)}/100
              </span>
            </div>
            <div>
              <span className="text-slate-500 block">
                Wait ({Math.round(sb.weights_used.transfer_wait * 100)}%)
              </span>
              <span className="font-bold text-[#1D2523]">
                {(sb.transfer_wait_score * 100).toFixed(0)}/100
              </span>
            </div>
          </div>
        )}
      </div>
    </article>
  )
}

export default function JourneyResults({
  data,
  isLoading,
  error,
  onRetry,
}: JourneyResultsProps) {
  const [selectedJourney, setSelectedJourney] = useState<RankedJourney | null>(
    null,
  )
  if (isLoading) {
    return (
      <section
        aria-live="polite"
        className="mt-6 w-full rounded-3xl bg-[#F5F5F0]/95 border border-white/80 p-6 sm:p-8 shadow-lg text-center"
      >
        <Loader2 className="w-7 h-7 animate-spin text-[#13845B] mx-auto" />
        <p className="mt-3 text-sm sm:text-base font-semibold text-[#1D2523]">
          Searching BMTC routes and computing crowd & reliability estimates...
        </p>
        <p className="mt-1 text-xs text-slate-600">
          Evaluating direct, one-transfer, and two-transfer connections.
        </p>
      </section>
    )
  }

  if (error) {
    return (
      <section
        role="alert"
        className="mt-6 w-full rounded-3xl bg-rose-50/95 border border-rose-200 p-5 sm:p-6 shadow-md text-left"
      >
        <div className="flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
          <div className="flex-1">
            <h2 className="text-sm sm:text-base font-bold text-rose-900">
              Unable to Fetch Journey Results
            </h2>
            <p className="mt-1 text-xs sm:text-sm text-rose-800">{error}</p>
            <button
              type="button"
              onClick={onRetry}
              className="mt-3 inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs sm:text-sm font-semibold bg-[#13845B] text-white hover:bg-[#0f6c4a] transition-colors cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              <span>Retry Search</span>
            </button>
          </div>
        </div>
      </section>
    )
  }

  if (!data) {
    return null
  }

  if (data.ranked_journeys.length === 0) {
    return (
      <section className="mt-6 w-full rounded-3xl bg-[#F5F5F0]/95 border border-white/80 p-6 shadow-md text-center">
        <h2 className="text-base font-bold text-[#1D2523]">
          No Matching Journeys Found
        </h2>
        <p className="mt-1.5 text-xs sm:text-sm text-slate-600">
          No scheduled BMTC journeys matched{' '}
          <span className="font-semibold text-[#1D2523]">
            {data.from_stop.stop_name}
          </span>{' '}
          →{' '}
          <span className="font-semibold text-[#1D2523]">
            {data.to_stop.stop_name}
          </span>{' '}
          for the selected day, departure time, and modes.
        </p>
        <p className="mt-2 text-[11px] text-slate-500">
          {data.estimations_disclaimer}
        </p>
      </section>
    )
  }

  return (
    <section className="mt-6 w-full space-y-4 text-left">
      {/* Results Summary Header */}
      <div className="rounded-2xl bg-[#F5F5F0]/95 border border-white/80 px-4 py-3.5 shadow-sm flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 className="text-sm sm:text-base font-bold text-[#1D2523]">
            {data.from_stop.stop_name} → {data.to_stop.stop_name}
          </h2>
          <p className="text-xs text-slate-600">
            Found {data.ranked_journeys.length} ranked option
            {data.ranked_journeys.length === 1 ? '' : 's'} (Direct:{' '}
            {data.direct_journeys.length}, 1-Transfer:{' '}
            {data.one_transfer_journeys.length}, 2-Transfer:{' '}
            {data.two_transfer_journeys.length})
          </p>
        </div>
        {data.best_journey && (
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#13845B]/10 border border-[#13845B]/30 text-[#13845B] text-xs font-bold self-start sm:self-auto">
            <Award className="w-3.5 h-3.5" />
            <span>
              Best: {data.best_journey.route_summary} (
              {data.best_journey.overall_score.toFixed(1)}/100)
            </span>
          </div>
        )}
      </div>

      {/* Two-transfer timeout / truncation notice if applicable */}
      {data.two_transfer_metadata?.timed_out && (
        <div className="rounded-2xl bg-amber-50/95 border border-amber-200 px-4 py-3 text-xs text-amber-900 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <span>
            Two-transfer search timed out; direct and one-transfer results are
            still shown above.
          </span>
        </div>
      )}

      {/* Journey Comparison Table */}
      <div className="rounded-2xl bg-[#F5F5F0]/95 border border-white/80 p-4 shadow-sm">
        <div className="flex items-center justify-between gap-2 mb-3">
          <h3 className="text-sm sm:text-base font-bold text-[#1D2523]">
            Journey Comparison
          </h3>
          <span className="text-[11px] font-medium text-slate-500">
            Click any row to open crowd viewer
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left border-collapse min-w-[620px]">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wider text-slate-500">
                <th className="py-2 pr-3 font-semibold">Journey</th>
                <th className="py-2 px-2 font-semibold">Duration</th>
                <th className="py-2 px-2 font-semibold">Est. Crowd</th>
                <th className="py-2 px-2 font-semibold">Est. Reliability</th>
                <th className="py-2 px-2 font-semibold">Transfers</th>
                <th className="py-2 px-2 font-semibold">Wait</th>
                <th className="py-2 pl-2 text-right font-semibold">Score</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200/70">
              {data.ranked_journeys.map((ranked) => {
                const sb = ranked.scoring_breakdown
                return (
                  <tr
                    key={`cmp-${ranked.journey_type}-${ranked.source_index}-${ranked.rank}`}
                    onClick={() => setSelectedJourney(ranked)}
                    className={`cursor-pointer transition-colors ${
                      ranked.best_journey
                        ? 'bg-[#13845B]/10 hover:bg-[#13845B]/15 font-semibold'
                        : 'hover:bg-white/80'
                    }`}
                  >
                    <td className="py-2.5 pr-3 text-[#1D2523]">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-bold">#{ranked.rank}</span>
                        <span className="font-bold">{ranked.route_summary}</span>
                        {ranked.best_journey && (
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#13845B] text-white">
                            BEST JOURNEY
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="py-2.5 px-2 text-[#1D2523]">
                      {ranked.total_duration_minutes.toFixed(1)} min
                    </td>
                    <td className="py-2.5 px-2">
                      <span
                        className={`inline-flex px-2 py-0.5 rounded-full text-[11px] font-bold border ${getCrowdBadgeClass(
                          sb.crowd_level_summary,
                        )}`}
                      >
                        {sb.crowd_level_summary ?? 'UNAVAILABLE'}
                      </span>
                    </td>
                    <td className="py-2.5 px-2">
                      <span
                        className={`inline-flex px-2 py-0.5 rounded-full text-[11px] font-bold border ${getReliabilityBadgeClass(
                          sb.reliability_level,
                        )}`}
                      >
                        {sb.reliability_level ?? 'UNAVAILABLE'}
                      </span>
                    </td>
                    <td className="py-2.5 px-2 text-[#1D2523]">
                      {sb.num_transfers}
                    </td>
                    <td className="py-2.5 px-2 text-slate-600">
                      {sb.num_transfers > 0
                        ? `${sb.transfer_wait_minutes.toFixed(1)}m`
                        : '—'}
                    </td>
                    <td className="py-2.5 pl-2 text-right font-extrabold text-[#13845B]">
                      {ranked.overall_score.toFixed(1)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Ranked Journey Cards */}
      <div className="space-y-3">
        {data.ranked_journeys.map((ranked) => (
          <JourneyCard
            key={`${ranked.journey_type}-${ranked.source_index}-${ranked.rank}`}
            ranked={ranked}
            data={data}
            onSelect={() => setSelectedJourney(ranked)}
          />
        ))}
      </div>

      {/* Schedule-based Disclaimer */}
      <div className="rounded-2xl bg-[#F5F5F0]/90 border border-slate-200/90 px-4 py-3 text-xs text-slate-600 flex items-start gap-2">
        <Info className="w-4 h-4 text-[#13845B] shrink-0 mt-0.5" />
        <span>
          <strong>Schedule-Based Estimates:</strong>{' '}
          {data.estimations_disclaimer}
        </span>
      </div>

      <CrowdLegend />

      {selectedJourney && (
        <CrowdViewerModal
          key={`${selectedJourney.journey_type}-${selectedJourney.source_index}-${selectedJourney.rank}`}
          journey={selectedJourney}
          data={data}
          onClose={() => setSelectedJourney(null)}
        />
      )}
    </section>
  )
}
