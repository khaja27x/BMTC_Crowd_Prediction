import { useState } from 'react'
import {
  AlertTriangle,
  Bus,
  Clock,
  Loader2,
  RefreshCw,
} from 'lucide-react'
import type {
  JourneyIntelligenceResponse,
  JourneyTypeLabel,
  RankedJourney,
} from '../types/journey'
import CrowdViewerModal from './CrowdViewerModal'

interface JourneyResultsProps {
  data: JourneyIntelligenceResponse | null
  isLoading: boolean
  error: string | null
  onRetry: () => void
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

function JourneyCard({
  ranked,
  onSelect,
}: {
  ranked: RankedJourney
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-label={`View estimated crowd for bus route ${ranked.route_summary}`}
      className="w-full rounded-2xl border border-slate-200/90 bg-[#F5F5F0]/95 p-4 sm:p-5 text-left shadow-sm transition hover:border-[#13845B]/60 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-[#13845B]/40"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-2 text-base font-bold text-[#1D2523] sm:text-lg">
          <Bus className="h-5 w-5 shrink-0 text-[#13845B]" />
          {ranked.route_summary}
        </span>
        <span className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-600">
          {formatJourneyType(ranked.journey_type).replace('_', ' ')}
        </span>
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
          <Clock className="h-4 w-4 text-[#13845B]" />
          <span>{ranked.departure_time}</span>
          <span className="text-slate-400">→</span>
          <span>{ranked.arrival_time}</span>
          <span className="text-xs font-normal text-slate-500">
            ({ranked.total_duration_minutes.toFixed(1)} min, scheduled estimate)
          </span>
        </div>
        <span className="text-xs font-semibold text-[#13845B]">
          View crowd estimate →
        </span>
      </div>
    </button>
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

  const seenRoutes = new Set<string>()
  const routeChoices = data.ranked_journeys.filter((journey) => {
    const key = `${journey.journey_type}:${journey.route_summary.toLowerCase()}`
    if (seenRoutes.has(key)) return false
    seenRoutes.add(key)
    return true
  }).map((journey) => ({
    journey,
  })).sort((a, b) => {
    const toSeconds = (time: string) => {
      const [hours = 0, minutes = 0, seconds = 0] = time.split(':').map(Number)
      return hours * 3600 + minutes * 60 + seconds
    }
    return toSeconds(a.journey.departure_time) - toSeconds(b.journey.departure_time)
  }).map(({ journey }, index) => ({
    journey,
    imageIndex: (index % 2) as 0 | 1,
  }))

  return (
    <section className="mt-6 w-full space-y-4 text-left">
      {/* Results Summary Header */}
      <div className="rounded-2xl bg-[#F5F5F0]/95 border border-white/80 px-4 py-3.5 shadow-sm flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <h2 className="text-sm sm:text-base font-bold text-[#1D2523]">
            {data.from_stop.stop_name} → {data.to_stop.stop_name}
          </h2>
          <p className="text-xs text-slate-600">
            {routeChoices.length} matching bus route
            {routeChoices.length === 1 ? '' : 's'}
          </p>
        </div>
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

      <div className="flex items-center justify-between gap-2 px-1">
        <h3 className="text-sm sm:text-base font-bold text-[#1D2523]">
          Buses for this journey
        </h3>
        <span className="text-[11px] font-medium text-slate-600">
          Select a bus to view its estimated crowd
        </span>
      </div>

      {/* Matching bus routes */}
      <div className="space-y-3">
        {routeChoices.map(({ journey: ranked }) => (
          <JourneyCard
            key={`${ranked.journey_type}-${ranked.source_index}-${ranked.rank}`}
            ranked={ranked}
          onSelect={() => setSelectedJourney(ranked)}
          />
        ))}
      </div>

      {selectedJourney && (
        <CrowdViewerModal
          key={`${selectedJourney.journey_type}-${selectedJourney.source_index}-${selectedJourney.rank}`}
          journey={selectedJourney}
          imageIndex={routeChoices.find(({ journey }) => journey === selectedJourney)?.imageIndex ?? 0}
          data={data}
          onClose={() => setSelectedJourney(null)}
        />
      )}
    </section>
  )
}
