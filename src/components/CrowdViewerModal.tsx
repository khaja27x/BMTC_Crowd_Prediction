import { useEffect, useState } from 'react'
import { Bus, Shuffle, Users, X } from 'lucide-react'
import high1Img from '../assets/crowd/high1.png.jpeg'
import high2Img from '../assets/crowd/high2.png.jpeg'
import medium1Img from '../assets/crowd/medium1.png.jpeg'
import medium2Img from '../assets/crowd/medium2.png.jpeg'
import low1Img from '../assets/crowd/low1.png.jpeg'
import low2Img from '../assets/crowd/low2.png.jpeg'
import type {
  CrowdLevel,
  CrowdPredictionResponse,
  JourneyIntelligenceResponse,
  RankedJourney,
} from '../types/journey'

const CROWD_IMAGES: Record<CrowdLevel, readonly [string, string]> = {
  HIGH: [high1Img, high2Img],
  MEDIUM: [medium1Img, medium2Img],
  LOW: [low1Img, low2Img],
}

interface CrowdViewerModalProps {
  journey: RankedJourney | null
  data: JourneyIntelligenceResponse | null
  onClose: () => void
}

function getCrowdBadgeClass(level: CrowdLevel): string {
  switch (level) {
    case 'LOW':
      return 'bg-emerald-100 text-emerald-800 border-emerald-300'
    case 'MEDIUM':
      return 'bg-amber-100 text-amber-800 border-amber-300'
    case 'HIGH':
      return 'bg-rose-100 text-rose-800 border-rose-300'
  }
}

function isCrowdLevel(value?: string | null): value is CrowdLevel {
  return value === 'LOW' || value === 'MEDIUM' || value === 'HIGH'
}

function getLegCrowds(
  journey: RankedJourney,
  data: JourneyIntelligenceResponse,
): CrowdPredictionResponse[] {
  if (journey.journey_type === 'DIRECT') {
    const item = data.direct_journeys[journey.source_index]
    return item?.leg_crowd ? [item.leg_crowd] : []
  }
  if (journey.journey_type === 'ONE_TRANSFER') {
    const item = data.one_transfer_journeys[journey.source_index]
    if (!item) return []
    return [item.leg1_crowd, item.leg2_crowd].filter(
      (c): c is CrowdPredictionResponse => Boolean(c),
    )
  }
  const item = data.two_transfer_journeys[journey.source_index]
  if (!item) return []
  return [item.leg1_crowd, item.leg2_crowd, item.leg3_crowd].filter(
    (c): c is CrowdPredictionResponse => Boolean(c),
  )
}

export default function CrowdViewerModal({
  journey,
  data,
  onClose,
}: CrowdViewerModalProps) {
  const [imageIndex, setImageIndex] = useState<0 | 1>(() =>
    Math.random() < 0.5 ? 0 : 1,
  )

  // Close on Escape key
  useEffect(() => {
    if (!journey) return
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [journey, onClose])

  if (!journey || !data) {
    return null
  }

  const rawLevel = journey.scoring_breakdown.crowd_level_summary
  const crowdLevel = isCrowdLevel(rawLevel) ? rawLevel : null
  const legCrowds = getLegCrowds(journey, data)

  const avgOccupancyPct =
    legCrowds.length > 0
      ? Math.round(
          (legCrowds.reduce((sum, c) => sum + c.occupancy_ratio_estimate, 0) /
            legCrowds.length) *
            100,
        )
      : null

  const currentImage = crowdLevel ? CROWD_IMAGES[crowdLevel][imageIndex] : null

  const handleShuffle = () => {
    if (!crowdLevel) return
    setImageIndex((prev) => (prev === 0 ? 1 : 0))
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="crowd-viewer-title"
      className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6 bg-[#1D2523]/75 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="relative w-full max-w-2xl rounded-3xl bg-[#F5F5F0] text-[#1D2523] border border-[#13845B]/30 shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-3 px-5 py-4 bg-[#1D2523] text-[#F5F5F0]">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Bus className="w-5 h-5 text-[#13845B] shrink-0" />
              <h2
                id="crowd-viewer-title"
                className="text-base sm:text-lg font-bold truncate"
              >
                {journey.route_summary}
              </h2>
            </div>
            <p className="mt-0.5 text-xs text-[#F5F5F0]/75">
              {journey.journey_type} • {journey.departure_time} →{' '}
              {journey.arrival_time} ({journey.total_duration_minutes.toFixed(1)}{' '}
              min)
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close crowd viewer"
            className="p-2 rounded-full text-[#F5F5F0]/80 hover:text-white hover:bg-white/10 transition-colors cursor-pointer shrink-0"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 sm:p-6 space-y-4">
          {/* Crowd Badge + Estimated Occupancy */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Users className="w-4 h-4 text-[#13845B]" />
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-600">
                Estimated Crowd:
              </span>
              {crowdLevel ? (
                <span
                  data-testid="viewer-crowd-badge"
                  className={`inline-flex items-center px-3 py-0.5 rounded-full text-xs font-bold border ${getCrowdBadgeClass(
                    crowdLevel,
                  )}`}
                >
                  {crowdLevel}
                </span>
              ) : (
                <span className="inline-flex items-center px-3 py-0.5 rounded-full text-xs font-bold border bg-slate-100 text-slate-600 border-slate-300">
                  UNAVAILABLE
                </span>
              )}
            </div>

            {avgOccupancyPct !== null && (
              <div
                data-testid="viewer-occupancy"
                className="text-xs sm:text-sm font-semibold text-[#1D2523] bg-white px-3 py-1 rounded-full border border-slate-200"
              >
                Est. Occupancy:{' '}
                <span className="text-[#13845B] font-bold">
                  {avgOccupancyPct}%
                </span>
              </div>
            )}
          </div>

          {/* Visualization Image */}
          {currentImage && crowdLevel ? (
            <div className="rounded-2xl bg-white border border-slate-200 p-2 sm:p-3 flex flex-col items-center">
              <img
                data-testid="viewer-crowd-image"
                data-variant={`${crowdLevel.toLowerCase()}${imageIndex + 1}`}
                src={currentImage}
                alt={`Estimated ${crowdLevel} crowd visualization for ${journey.route_summary} (view ${imageIndex + 1})`}
                className="w-full max-h-[50vh] object-contain rounded-xl"
              />
              <span className="mt-2 text-[11px] font-medium text-slate-500">
                Visualization {imageIndex + 1} of 2 ({crowdLevel} crowd level)
              </span>
            </div>
          ) : (
            <div className="rounded-2xl bg-white border border-slate-200 p-8 text-center text-sm text-slate-600">
              Crowd estimate is unavailable for this journey. No occupancy
              visualization can be displayed.
            </div>
          )}

          {/* Footer Controls & Disclaimer */}
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pt-1">
            <p className="text-[11px] text-slate-600 leading-snug max-w-md">
              Schedule-based heuristic estimate from static GTFS data; not
              real-time passenger counts.
            </p>

            <div className="flex items-center gap-2 self-end sm:self-auto">
              {crowdLevel && (
                <button
                  type="button"
                  onClick={handleShuffle}
                  aria-label="Shuffle crowd visualization image"
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs sm:text-sm font-semibold bg-[#13845B] text-white hover:bg-[#0f6c4a] transition-colors cursor-pointer shadow-sm"
                >
                  <Shuffle className="w-4 h-4" />
                  <span>Shuffle</span>
                </button>
              )}
              <button
                type="button"
                onClick={onClose}
                aria-label="Close modal"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs sm:text-sm font-semibold bg-[#1D2523] text-[#F5F5F0] hover:bg-slate-800 transition-colors cursor-pointer"
              >
                <span>Close</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
