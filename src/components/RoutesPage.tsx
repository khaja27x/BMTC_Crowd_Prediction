import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import {
  AlertTriangle,
  Bus,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
  Users,
  X,
} from 'lucide-react'
import { fetchRouteCrowdEstimate, fetchRoutesCatalog, JourneyApiError } from '../api/journeyApi'
import type { CrowdLevel, CrowdPredictionResponse, RouteCatalogResponse } from '../types/journey'
import high1Img from '../assets/crowd/high1.png.jpeg'
import high2Img from '../assets/crowd/high2.png.jpeg'
import medium1Img from '../assets/crowd/medium1.png.jpeg'
import medium2Img from '../assets/crowd/medium2.png.jpeg'
import low1Img from '../assets/crowd/low1.png.jpeg'
import low2Img from '../assets/crowd/low2.png.jpeg'

const PAGE_SIZE = 24
const CROWD_IMAGES: Record<CrowdLevel, readonly [string, string]> = {
  HIGH: [high1Img, high2Img],
  MEDIUM: [medium1Img, medium2Img],
  LOW: [low1Img, low2Img],
}

interface StopSearchItem {
  stop_id: string
  stop_name: string
  stop_lat: number
  stop_lon: number
}

export default function RoutesPage() {
  const [searchInput, setSearchInput] = useState('')
  const [appliedQuery, setAppliedQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [retryToken, setRetryToken] = useState(0)
  const [data, setData] = useState<RouteCatalogResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [stops, setStops] = useState<StopSearchItem[]>([])
  const [suggestionsOpen, setSuggestionsOpen] = useState(false)
  const [highlightedIndex, setHighlightedIndex] = useState(-1)
  const searchContainerRef = useRef<HTMLDivElement>(null)
  const [expandedRouteId, setExpandedRouteId] = useState<string | null>(null)
  const [crowdEstimates, setCrowdEstimates] = useState<Record<string, CrowdPredictionResponse>>({})
  const [loadingCrowdRouteId, setLoadingCrowdRouteId] = useState<string | null>(null)
  const [crowdError, setCrowdError] = useState<string | null>(null)

  useEffect(() => {
    if (!expandedRouteId) return
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') setExpandedRouteId(null)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [expandedRouteId])

  useEffect(() => {
    fetch('/data/stops_search.json')
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`)
        return response.json() as Promise<StopSearchItem[]>
      })
      .then(setStops)
      .catch((err: unknown) => {
        console.error('Failed to load BMTC stop suggestions:', err)
      })
  }, [])

  useEffect(() => {
    const onPointerDown = (event: MouseEvent | TouchEvent) => {
      if (!searchContainerRef.current?.contains(event.target as Node)) {
        setSuggestionsOpen(false)
      }
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('touchstart', onPointerDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('touchstart', onPointerDown)
    }
  }, [])

  const stopSuggestions = useMemo(() => {
    const query = searchInput.trim().toLocaleLowerCase()
    if (query.length < 2) return []
    const prefix: StopSearchItem[] = []
    const contains: StopSearchItem[] = []
    const seen = new Set<string>()
    for (const stop of stops) {
      const name = stop.stop_name.trim()
      const key = name.toLocaleLowerCase()
      if (!name || seen.has(key) || !key.includes(query)) continue
      seen.add(key)
      ;(key.startsWith(query) ? prefix : contains).push(stop)
      if (prefix.length + contains.length >= 8) break
    }
    return [...prefix, ...contains].slice(0, 8)
  }, [searchInput, stops])

  useEffect(() => {
    const controller = new AbortController()
    fetchRoutesCatalog({
      q: appliedQuery,
      limit: PAGE_SIZE,
      offset,
      signal: controller.signal,
    })
      .then((res) => {
        if (controller.signal.aborted) return
        setData(res)
        setError(null)
        setIsLoading(false)
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return
        const msg =
          err instanceof JourneyApiError
            ? err.message
            : 'Unable to load BMTC routes.'
        setError(msg)
        setIsLoading(false)
      })
    return () => controller.abort()
  }, [appliedQuery, offset, retryToken])

  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault()
    setSuggestionsOpen(false)
    setIsLoading(true)
    setError(null)
    setOffset(0)
    setAppliedQuery(searchInput.trim())
    setRetryToken((prev) => prev + 1)
  }

  const selectStopSuggestion = (stop: StopSearchItem) => {
    setSearchInput(stop.stop_name)
    setSuggestionsOpen(false)
    setHighlightedIndex(-1)
    setIsLoading(true)
    setError(null)
    setOffset(0)
    setAppliedQuery(stop.stop_name)
    setRetryToken((prev) => prev + 1)
  }

  const handleSearchKeyDown = (event: ReactKeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Escape') {
      setSuggestionsOpen(false)
      setHighlightedIndex(-1)
      return
    }
    if (!suggestionsOpen || stopSuggestions.length === 0) return
    if (event.key === 'ArrowDown') {
      event.preventDefault()
      setHighlightedIndex((index) => (index + 1) % stopSuggestions.length)
    } else if (event.key === 'ArrowUp') {
      event.preventDefault()
      setHighlightedIndex((index) => (index <= 0 ? stopSuggestions.length - 1 : index - 1))
    } else if (event.key === 'Enter' && highlightedIndex >= 0) {
      event.preventDefault()
      selectStopSuggestion(stopSuggestions[highlightedIndex])
    }
  }

  const handleClear = () => {
    setSearchInput('')
    setIsLoading(true)
    setError(null)
    setOffset(0)
    setAppliedQuery('')
    setRetryToken((prev) => prev + 1)
  }

  const toggleRouteCrowd = async (routeId: string) => {
    if (expandedRouteId === routeId) {
      setExpandedRouteId(null)
      setCrowdError(null)
      return
    }
    setExpandedRouteId(routeId)
    setCrowdError(null)
    if (crowdEstimates[routeId]) return

    const now = new Date()
    const serviceDays = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday']
    const departureTime = `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`
    setLoadingCrowdRouteId(routeId)
    try {
      const estimate = await fetchRouteCrowdEstimate(
        routeId,
        departureTime,
        serviceDays[now.getDay()],
      )
      setCrowdEstimates((current) => ({ ...current, [routeId]: estimate }))
    } catch (err) {
      setCrowdError(
        err instanceof JourneyApiError && err.status === 404
          ? 'Crowd estimate endpoint is missing from the running backend. Restart the FastAPI server, then try again.'
          : err instanceof JourneyApiError ? err.message : 'Unable to load the crowd estimate.',
      )
    } finally {
      setLoadingCrowdRouteId((current) => current === routeId ? null : current)
    }
  }

  const total = data?.total_routes ?? 0
  const startItem = total === 0 ? 0 : offset + 1
  const endItem = Math.min(offset + PAGE_SIZE, total)
  const hasPrev = offset > 0
  const hasNext = offset + PAGE_SIZE < total

  return (
    <main className="relative z-20 flex-1 max-w-6xl mx-auto w-full px-4 sm:px-8 py-6 sm:py-10">
      <div className="rounded-3xl bg-[#F5F5F0]/95 backdrop-blur-xl border border-white/80 shadow-[0_12px_40px_rgba(0,0,0,0.08)] p-5 sm:p-8 text-left">
        {/* Header */}
        <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#13845B]/10 text-[#13845B] text-xs font-bold">
              <Bus className="w-3.5 h-3.5" />
              GTFS Route Catalog
            </span>
            <h1 className="mt-2 text-2xl sm:text-3xl font-bold text-[#1D2523] tracking-tight">
              BMTC Bus Routes
            </h1>
            <p className="mt-1 text-xs sm:text-sm text-slate-600">
              Browse available BMTC bus routes, terminal stops, service types,
              and pattern coverage from the GTFS dataset.
            </p>
          </div>

          {/* Search Bar */}
          <form
            onSubmit={handleSearchSubmit}
            className="flex items-center gap-2 w-full md:w-96"
          >
            <div ref={searchContainerRef} className="relative flex-1">
            <div className="flex items-center rounded-full bg-white border border-slate-300 focus-within:border-[#13845B] focus-within:ring-2 focus-within:ring-[#13845B]/20 px-3.5 py-2 shadow-sm">
              <Search className="w-4 h-4 text-slate-400 shrink-0" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value)
                  setHighlightedIndex(-1)
                  setSuggestionsOpen(true)
                }}
                onFocus={() => setSuggestionsOpen(true)}
                onKeyDown={handleSearchKeyDown}
                placeholder="Search route or stop (e.g. 335-G, Majestic)"
                aria-label="Search BMTC routes"
                aria-autocomplete="list"
                aria-expanded={suggestionsOpen && stopSuggestions.length > 0}
                aria-controls="route-stop-suggestions"
                role="combobox"
                className="w-full pl-2 bg-transparent text-xs sm:text-sm text-[#1D2523] placeholder:text-slate-400 focus:outline-none"
              />
              {searchInput && (
                <button
                  type="button"
                  onClick={handleClear}
                  aria-label="Clear route search"
                  className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            {suggestionsOpen && stopSuggestions.length > 0 && (
              <ul
                id="route-stop-suggestions"
                role="listbox"
                className="absolute left-0 right-0 top-full z-50 mt-2 max-h-64 overflow-y-auto rounded-2xl border border-slate-200 bg-white p-1.5 shadow-xl"
              >
                {stopSuggestions.map((stop, index) => (
                  <li key={stop.stop_id} role="option" aria-selected={highlightedIndex === index}>
                    <button
                      type="button"
                      onMouseEnter={() => setHighlightedIndex(index)}
                      onClick={() => selectStopSuggestion(stop)}
                      className={`w-full rounded-xl px-3 py-2 text-left text-xs sm:text-sm text-[#1D2523] hover:bg-emerald-50 ${highlightedIndex === index ? 'bg-emerald-50' : ''}`}
                    >
                      <span className="flex items-center gap-2">
                        <MapPin className="h-4 w-4 shrink-0 text-[#13845B]" />
                        {stop.stop_name}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            </div>
            <button
              type="submit"
              className="px-4 py-2 rounded-full text-xs sm:text-sm font-semibold bg-[#13845B] text-white hover:bg-[#0f6c4a] transition-colors cursor-pointer shrink-0"
            >
              Filter
            </button>
          </form>
        </div>

        {/* Status Bar */}
        {!isLoading && !error && data && (
          <div className="mt-5 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 border-b border-slate-200 pb-3">
            <span>
              Showing <strong className="text-[#1D2523]">{startItem}</strong>–
              <strong className="text-[#1D2523]">{endItem}</strong> of{' '}
              <strong className="text-[#1D2523]">
                {total.toLocaleString()}
              </strong>{' '}
              routes
              {appliedQuery ? ` matching "${appliedQuery}"` : ''}
            </span>
          </div>
        )}

        {/* Loading State */}
        {isLoading && (
          <div className="py-16 text-center">
            <Loader2 className="w-7 h-7 animate-spin text-[#13845B] mx-auto" />
            <p className="mt-3 text-sm font-semibold text-[#1D2523]">
              Loading BMTC routes from GTFS catalog...
            </p>
          </div>
        )}

        {/* Error State */}
        {!isLoading && error && (
          <div
            role="alert"
            className="mt-6 rounded-2xl bg-rose-50 border border-rose-200 p-5 flex items-start gap-3"
          >
            <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
            <div>
              <h2 className="text-sm font-bold text-rose-900">
                Unable to Load Routes
              </h2>
              <p className="mt-1 text-xs sm:text-sm text-rose-800">{error}</p>
              <button
                type="button"
                onClick={() => {
                  setIsLoading(true)
                  setError(null)
                  setRetryToken((prev) => prev + 1)
                }}
                className="mt-3 inline-flex items-center gap-1.5 px-4 py-1.5 rounded-full text-xs font-semibold bg-[#13845B] text-white hover:bg-[#0f6c4a] cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Retry</span>
              </button>
            </div>
          </div>
        )}

        {/* Empty State */}
        {!isLoading && !error && data && data.routes.length === 0 && (
          <div className="py-14 text-center">
            <p className="text-base font-bold text-[#1D2523]">
              No matching BMTC routes found
            </p>
            <p className="mt-1 text-xs sm:text-sm text-slate-600">
              Try searching a different route number (like 335-G or V-500) or
              stop name.
            </p>
            {appliedQuery && (
              <button
                type="button"
                onClick={handleClear}
                className="mt-3 px-4 py-1.5 rounded-full text-xs font-semibold bg-[#1D2523] text-[#F5F5F0] cursor-pointer"
              >
                Reset Filter
              </button>
            )}
          </div>
        )}

        {/* Route Cards Grid */}
        {!isLoading && !error && data && data.routes.length > 0 && (
          <>
            <div className="mt-5 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
              {data.routes.map((route) => {
                const isExpanded = expandedRouteId === route.route_id
                const estimate = crowdEstimates[route.route_id]
                const routeImageIndex = Array.from(route.route_id).reduce(
                  (sum, char) => sum + char.charCodeAt(0),
                  0,
                ) % 2
                return (
                <div key={route.route_id}>
                <button
                  type="button"
                  aria-expanded={isExpanded}
                  onClick={() => void toggleRouteCrowd(route.route_id)}
                  className={`flex min-h-[330px] w-full flex-col rounded-2xl bg-white border p-4 shadow-sm hover:border-[#13845B]/50 transition-all text-left cursor-pointer ${isExpanded ? 'border-[#13845B]/60 bg-emerald-50/70' : 'border-slate-200/90'}`}
                >
                  {isExpanded ? (
                    <div className="flex w-full flex-1 flex-col">
                      <div className="flex items-start justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 rounded-full bg-[#13845B] px-2.5 py-1 text-xs font-bold text-white">
                          <Bus className="h-3.5 w-3.5" />
                          {route.route_short_name}
                        </span>
                        <span className="text-[11px] font-semibold text-slate-500">Crowd estimate</span>
                      </div>
                      {loadingCrowdRouteId === route.route_id && (
                        <div className="flex flex-1 items-center justify-center gap-2 text-sm font-medium text-slate-600">
                          <Loader2 className="h-4 w-4 animate-spin text-[#13845B]" />
                          Estimating crowd…
                        </div>
                      )}
                      {crowdError && loadingCrowdRouteId !== route.route_id && (
                        <p role="alert" className="mt-4 text-sm text-rose-700">{crowdError}</p>
                      )}
                      {estimate && (
                        <>
                          <div className="mt-3 flex items-center justify-between gap-2">
                            <div className="flex items-center gap-1.5 text-sm font-bold text-[#1D2523]">
                              <Users className="h-4 w-4 text-[#13845B]" />
                              {estimate.crowd_level} crowd
                            </div>
                            <span className="rounded-full bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700">
                              {Math.round(estimate.occupancy_ratio_estimate * 100)}% est.
                            </span>
                          </div>
                          <img
                            src={CROWD_IMAGES[estimate.crowd_level][routeImageIndex]}
                            alt={`Estimated ${estimate.crowd_level.toLowerCase()} crowd for BMTC route ${route.route_short_name}`}
                            className="mt-3 h-40 w-full rounded-xl border border-white object-cover"
                          />
                          <p className="mt-2 line-clamp-2 text-[11px] text-slate-600">
                            {estimate.stop_name} · {estimate.departure_time} · schedule-based estimate
                          </p>
                        </>
                      )}
                      <div className="mt-auto flex items-center gap-1.5 border-t border-slate-200/70 pt-2.5 text-[11px] font-semibold text-[#13845B]">
                        <X className="h-3.5 w-3.5" /> Click to return to route
                      </div>
                    </div>
                  ) : (
                    <>
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#13845B] text-white text-xs font-bold">
                        <Bus className="w-3.5 h-3.5" />
                        {route.route_short_name}
                      </span>
                      <span className="text-[11px] font-semibold text-slate-500">
                        {route.pattern_count} pattern
                        {route.pattern_count === 1 ? '' : 's'}
                        {route.max_stops ? ` • ${route.max_stops} stops` : ''}
                      </span>
                    </div>

                    <h2 className="mt-2.5 text-sm font-bold text-[#1D2523] leading-snug">
                      {route.route_long_name}
                    </h2>

                    {(route.start_stop_name || route.end_stop_name) && (
                      <div className="mt-2.5 space-y-1 text-xs text-slate-600">
                        {route.start_stop_name && (
                          <div className="flex items-center gap-1.5 truncate">
                            <MapPin className="w-3.5 h-3.5 text-[#13845B] shrink-0" />
                            <span className="truncate">
                              Start: {route.start_stop_name}
                            </span>
                          </div>
                        )}
                        {route.end_stop_name && (
                          <div className="flex items-center gap-1.5 truncate">
                            <MapPin className="w-3.5 h-3.5 text-rose-500 shrink-0" />
                            <span className="truncate">
                              End: {route.end_stop_name}
                            </span>
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {route.route_desc && (
                    <div className="mt-3 pt-2.5 border-t border-slate-100 text-[11px] font-medium text-slate-500">
                      {route.route_desc}
                    </div>
                  )}
                  <div className="mt-3 flex items-center gap-1.5 border-t border-slate-100 pt-2.5 text-[11px] font-semibold text-[#13845B]">
                    <Users className="h-3.5 w-3.5" />
                    View estimated crowd
                    <ChevronDown className="ml-auto h-4 w-4" />
                  </div>
                    </>
                  )}
                </button>
                </div>
                )
              })}
            </div>

            {/* Pagination */}
            <div className="mt-6 flex items-center justify-between gap-3 pt-4 border-t border-slate-200">
              <button
                type="button"
                disabled={!hasPrev}
                onClick={() => {
                  setIsLoading(true)
                  setError(null)
                  setOffset((prev) => Math.max(0, prev - PAGE_SIZE))
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold bg-white border border-slate-300 text-[#1D2523] hover:bg-slate-50 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
              >
                <ChevronLeft className="w-4 h-4" />
                <span>Previous</span>
              </button>

              <button
                type="button"
                disabled={!hasNext}
                onClick={() => {
                  setIsLoading(true)
                  setError(null)
                  setOffset((prev) => prev + PAGE_SIZE)
                }}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-semibold bg-[#1D2523] text-[#F5F5F0] hover:bg-slate-800 disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer"
              >
                <span>Next</span>
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </>
        )}
      </div>
    </main>
  )
}
