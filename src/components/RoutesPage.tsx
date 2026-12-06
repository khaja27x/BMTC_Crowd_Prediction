import { useEffect, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  Bus,
  ChevronLeft,
  ChevronRight,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
  X,
} from 'lucide-react'
import { fetchRoutesCatalog, JourneyApiError } from '../api/journeyApi'
import type { RouteCatalogResponse } from '../types/journey'

const PAGE_SIZE = 24

export default function RoutesPage() {
  const [searchInput, setSearchInput] = useState('')
  const [appliedQuery, setAppliedQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [retryToken, setRetryToken] = useState(0)
  const [data, setData] = useState<RouteCatalogResponse | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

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
    setIsLoading(true)
    setError(null)
    setOffset(0)
    setAppliedQuery(searchInput.trim())
    setRetryToken((prev) => prev + 1)
  }

  const handleClear = () => {
    setSearchInput('')
    setIsLoading(true)
    setError(null)
    setOffset(0)
    setAppliedQuery('')
    setRetryToken((prev) => prev + 1)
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
            <div className="relative flex-1 flex items-center rounded-full bg-white border border-slate-300 focus-within:border-[#13845B] focus-within:ring-2 focus-within:ring-[#13845B]/20 px-3.5 py-2 shadow-sm">
              <Search className="w-4 h-4 text-slate-400 shrink-0" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search route (e.g. 335-G, 500, Majestic)"
                aria-label="Search BMTC routes"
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
              {data.routes.map((route) => (
                <article
                  key={route.route_id}
                  className="rounded-2xl bg-white border border-slate-200/90 p-4 shadow-sm hover:border-[#13845B]/50 transition-all flex flex-col justify-between"
                >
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
                </article>
              ))}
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
