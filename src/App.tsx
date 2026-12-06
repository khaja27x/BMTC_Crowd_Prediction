import { useState, useEffect, useRef, type FormEvent, type KeyboardEvent } from 'react'
import {
  Home,
  Map,
  Bus,
  Info,
  ArrowRight,
  Network,
  Users,
  Clock,
  Route,
  Menu,
  X,
  ArrowUpDown,
  MapPin,
  Search,
  AlertCircle,
  CheckCircle2,
  Loader2,
} from 'lucide-react'
import bmtcHeroBg from './assets/bmtc-hero-bg.png'
import bmtcBusLogo from './assets/bmtc-bus-logo.png'
import { JourneyApiError, searchJourneyIntelligence } from './api/journeyApi'
import AboutPage from './components/AboutPage'
import JourneyResults from './components/JourneyResults'
import RoutesPage from './components/RoutesPage'
import type {
  JourneyIntelligenceResponse,
  JourneyMode,
} from './types/journey'

interface Stop {
  stop_id: string
  stop_name: string
  stop_lat: number
  stop_lon: number
}

export default function App() {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [activeNav, setActiveNav] = useState('Home')
  
  // BMTC stops dataset loaded from public/data/stops_search.json
  const [stops, setStops] = useState<Stop[]>([])
  
  // Journey planner input states
  const [fromLocation, setFromLocation] = useState('')
  const [toLocation, setToLocation] = useState('')
  const [selectedFromStop, setSelectedFromStop] = useState<Stop | null>(null)
  const [selectedToStop, setSelectedToStop] = useState<Stop | null>(null)
  
  // Autocomplete dropdown states
  const [fromDropdownOpen, setFromDropdownOpen] = useState(false)
  const [toDropdownOpen, setToDropdownOpen] = useState(false)
  const [fromHighlightedIndex, setFromHighlightedIndex] = useState(-1)
  const [toHighlightedIndex, setToHighlightedIndex] = useState(-1)
  
  // Form submission and validation states
  const [validationError, setValidationError] = useState<string | null>(null)
  const [selectedDay, setSelectedDay] = useState<string>('monday')
  const [departureAfter, setDepartureAfter] = useState<string>('08:00')
  const [selectedModes, setSelectedModes] = useState<JourneyMode[]>([
    'direct',
    'one_transfer',
    'two_transfer',
  ])
  const [isLoading, setIsLoading] = useState(false)
  const [apiError, setApiError] = useState<string | null>(null)
  const [journeyResult, setJourneyResult] =
    useState<JourneyIntelligenceResponse | null>(null)

  // Refs for click outside handling
  const fromContainerRef = useRef<HTMLDivElement>(null)
  const toContainerRef = useRef<HTMLDivElement>(null)
  const searchAbortRef = useRef<AbortController | null>(null)

  // Fetch stops dataset on mount
  useEffect(() => {
    fetch('/data/stops_search.json')
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.json()
      })
      .then((data: Stop[]) => {
        setStops(data)
      })
      .catch((err) => {
        console.error('Failed to load BMTC stops dataset:', err)
      })
  }, [])

  // Close dropdowns when clicking outside
  useEffect(() => {
    const handlePointerDown = (e: MouseEvent | TouchEvent) => {
      const target = e.target as Node
      if (fromContainerRef.current && !fromContainerRef.current.contains(target)) {
        setFromDropdownOpen(false)
      }
      if (toContainerRef.current && !toContainerRef.current.contains(target)) {
        setToDropdownOpen(false)
      }
    }
    document.addEventListener('mousedown', handlePointerDown)
    document.addEventListener('touchstart', handlePointerDown)
    return () => {
      document.removeEventListener('mousedown', handlePointerDown)
      document.removeEventListener('touchstart', handlePointerDown)
    }
  }, [])

  // Case-insensitive filtering prioritizing prefix matches, deduplicating stop names
  const getFilteredStops = (query: string): Stop[] => {
    const q = query.trim().toLowerCase()
    if (!q) return []

    const prefixMatches: Stop[] = []
    const containsMatches: Stop[] = []
    const seenNames = new Set<string>()

    for (let i = 0; i < stops.length; i++) {
      const s = stops[i]
      const nameLower = s.stop_name.toLowerCase()
      if (seenNames.has(nameLower)) continue

      if (nameLower.startsWith(q)) {
        seenNames.add(nameLower)
        prefixMatches.push(s)
        if (prefixMatches.length >= 8) break
      } else if (nameLower.includes(q)) {
        seenNames.add(nameLower)
        if (containsMatches.length < 8) {
          containsMatches.push(s)
        }
      }
    }

    return [...prefixMatches, ...containsMatches].slice(0, 8)
  }

  const fromSuggestions = getFilteredStops(fromLocation)
  const toSuggestions = getFilteredStops(toLocation)

  const selectFromStop = (stop: Stop) => {
    setFromLocation(stop.stop_name)
    setSelectedFromStop(stop)
    setFromDropdownOpen(false)
    setFromHighlightedIndex(-1)
    setValidationError(null)
    setApiError(null)
  }

  const selectToStop = (stop: Stop) => {
    setToLocation(stop.stop_name)
    setSelectedToStop(stop)
    setToDropdownOpen(false)
    setToHighlightedIndex(-1)
    setValidationError(null)
    setApiError(null)
  }

  const handleFromKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!fromDropdownOpen || fromSuggestions.length === 0) {
      if (e.key === 'ArrowDown' && fromLocation.trim()) {
        setFromDropdownOpen(true)
        e.preventDefault()
      }
      return
    }

    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setFromHighlightedIndex((prev) => (prev < fromSuggestions.length - 1 ? prev + 1 : 0))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setFromHighlightedIndex((prev) => (prev > 0 ? prev - 1 : fromSuggestions.length - 1))
    } else if (e.key === 'Enter') {
      if (fromHighlightedIndex >= 0 && fromHighlightedIndex < fromSuggestions.length) {
        e.preventDefault()
        selectFromStop(fromSuggestions[fromHighlightedIndex])
      }
    } else if (e.key === 'Escape') {
      e.preventDefault()
      setFromDropdownOpen(false)
    }
  }

  const handleToKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!toDropdownOpen || toSuggestions.length === 0) {
      if (e.key === 'ArrowDown' && toLocation.trim()) {
        setToDropdownOpen(true)
        e.preventDefault()
      }
      return
    }

    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setToHighlightedIndex((prev) => (prev < toSuggestions.length - 1 ? prev + 1 : 0))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setToHighlightedIndex((prev) => (prev > 0 ? prev - 1 : toSuggestions.length - 1))
    } else if (e.key === 'Enter') {
      if (toHighlightedIndex >= 0 && toHighlightedIndex < toSuggestions.length) {
        e.preventDefault()
        selectToStop(toSuggestions[toHighlightedIndex])
      }
    } else if (e.key === 'Escape') {
      e.preventDefault()
      setToDropdownOpen(false)
    }
  }

  const handleSwap = () => {
    const tempLoc = fromLocation
    const tempStop = selectedFromStop
    setFromLocation(toLocation)
    setSelectedFromStop(selectedToStop)
    setToLocation(tempLoc)
    setSelectedToStop(tempStop)
    setValidationError(null)
    setApiError(null)
    setJourneyResult(null)
    setFromDropdownOpen(false)
    setToDropdownOpen(false)
  }

  const toggleMode = (mode: JourneyMode) => {
    setSelectedModes((prev) => {
      if (prev.includes(mode)) {
        if (prev.length === 1) return prev
        return prev.filter((m) => m !== mode)
      }
      return [...prev, mode]
    })
  }

  const executeSearch = async () => {
    if (isLoading) return
    const trimmedFrom = fromLocation.trim()
    const trimmedTo = toLocation.trim()

    if (!trimmedFrom || !trimmedTo) {
      setValidationError('Please enter both starting location and destination.')
      setJourneyResult(null)
      return
    }

    if (!selectedFromStop) {
      setValidationError(
        `"${trimmedFrom}" is not a recognized BMTC stop. Please select a valid starting location from the suggestions.`,
      )
      setJourneyResult(null)
      return
    }

    if (!selectedToStop) {
      setValidationError(
        `"${trimmedTo}" is not a recognized BMTC stop. Please select a valid destination from the suggestions.`,
      )
      setJourneyResult(null)
      return
    }

    if (
      selectedFromStop.stop_id === selectedToStop.stop_id ||
      selectedFromStop.stop_name.toLowerCase() ===
        selectedToStop.stop_name.toLowerCase()
    ) {
      setValidationError(
        'Starting location and destination cannot be the same stop.',
      )
      setJourneyResult(null)
      return
    }

    setValidationError(null)
    setApiError(null)
    setIsLoading(true)

    searchAbortRef.current?.abort()
    const controller = new AbortController()
    searchAbortRef.current = controller

    try {
      const response = await searchJourneyIntelligence(
        {
          from_stop_id: selectedFromStop.stop_id,
          to_stop_id: selectedToStop.stop_id,
          day: selectedDay || null,
          departure_after: departureAfter.trim() || null,
          modes: selectedModes,
          min_transfer_minutes: 5,
          max_transfer_minutes: 45,
          limit_per_mode: 5,
        },
        { signal: controller.signal },
      )
      setJourneyResult(response)
    } catch (err) {
      const msg =
        err instanceof JourneyApiError
          ? err.message
          : 'Unexpected error while fetching BMTC journeys.'
      setApiError(msg)
      setJourneyResult(null)
    } finally {
      setIsLoading(false)
    }
  }

  const handleSearch = (e: FormEvent) => {
    e.preventDefault()
    void executeSearch()
  }

  const navItems = [
    { name: 'Home', icon: Home },
    { name: 'Plan Journey', icon: Map },
    { name: 'Routes', icon: Bus },
    { name: 'About', icon: Info },
  ]

  const featureCards = [
    {
      title: 'BMTC Buses',
      subtitle: '',
      icon: Bus,
      badgeBg: 'bg-sky-400',
      badgeShadow: 'shadow-sky-400/30',
      cardBg: 'bg-white/20 hover:bg-sky-400/15',
      glowShadow: 'shadow-[0_4px_20px_rgba(56,189,248,0.22)]',
      borderGlow: 'border-white/50 hover:border-sky-300/60',
      textAccent: 'text-sky-100',
    },
    {
      title: 'Real-time',
      subtitle: 'Crowd Prediction',
      icon: Users,
      badgeBg: 'bg-emerald-500',
      badgeShadow: 'shadow-emerald-500/30',
      cardBg: 'bg-white/20 hover:bg-emerald-500/15',
      glowShadow: 'shadow-[0_4px_20px_rgba(16,185,129,0.22)]',
      borderGlow: 'border-white/50 hover:border-emerald-300/60',
      textAccent: 'text-emerald-100',
    },
    {
      title: 'Bus Reliability',
      subtitle: 'Schedule & reliability insights',
      icon: Clock,
      badgeBg: 'bg-violet-600',
      badgeShadow: 'shadow-violet-600/30',
      cardBg: 'bg-white/20 hover:bg-violet-600/15',
      glowShadow: 'shadow-[0_4px_20px_rgba(147,51,234,0.22)]',
      borderGlow: 'border-white/50 hover:border-violet-300/60',
      textAccent: 'text-purple-100',
    },
    {
      title: 'Route Planning',
      subtitle: 'Journey planning',
      icon: Route,
      badgeBg: 'bg-amber-500',
      badgeShadow: 'shadow-amber-500/30',
      cardBg: 'bg-white/20 hover:bg-amber-500/15',
      glowShadow: 'shadow-[0_4px_20px_rgba(245,158,11,0.22)]',
      borderGlow: 'border-white/50 hover:border-amber-300/60',
      textAccent: 'text-amber-100',
    },
  ]

  return (
    <div className="relative min-h-screen w-full flex flex-col justify-between overflow-x-hidden select-none bg-slate-900 font-sans">
      {/* Background Hero Layer */}
      <div className="absolute inset-0 z-0 overflow-hidden">
        <img
          src={bmtcHeroBg}
          alt="BMTC bus in front of Vidhana Soudha, Bengaluru"
          className="w-full h-full object-cover object-right lg:object-center pointer-events-none"
        />

        {/* Soft, natural gradient overlay: seamless fade from left to center with zero hard borders */}
        <div className="absolute inset-0 bg-gradient-to-r from-white/75 via-white/30 to-transparent pointer-events-none" />

        {/* Subtle diffuse atmospheric sunlight glow centered behind headline */}
        <div className="absolute top-[18%] left-[8%] w-[480px] h-[340px] rounded-full bg-white/30 blur-3xl pointer-events-none" />
      </div>

      {/* Floating Glass Navbar */}
      <header className="relative z-30 pt-3 sm:pt-5 px-3 sm:px-6 max-w-7xl mx-auto w-full">
        <div className="relative flex items-center justify-between px-3.5 sm:px-6 py-2.5 sm:py-3 rounded-full bg-white/50 backdrop-blur-xl border border-white/65 shadow-[0_8px_32px_rgba(0,0,0,0.06)] transition-all">
          {/* Left: New Bus Logo & BMTC Branding (Clickable to return Home) */}
          <div className="flex items-center">
            <button
              type="button"
              onClick={() => {
                setActiveNav('Home')
                setMobileMenuOpen(false)
              }}
              className="flex items-center gap-2.5 sm:gap-3 cursor-pointer text-left focus:outline-none group"
              aria-label="Return to BMTC homepage"
            >
              <img
                src={bmtcBusLogo}
                alt="BMTC Bus Logo"
                className="h-6 sm:h-7.5 w-auto object-contain shrink-0 transition-transform group-hover:scale-105"
              />
              <div className="flex flex-col text-left">
                <span className="text-slate-900 font-bold text-base sm:text-lg leading-tight tracking-tight">
                  BMTC
                </span>
                <span className="text-slate-600 font-medium text-[10px] sm:text-[11px] leading-tight hidden xs:inline-block">
                  Bus reliability & crowd prediction
                </span>
              </div>
            </button>
            {/* Subtle Divider */}
            <div className="hidden lg:block h-6 w-px bg-slate-300/60 ml-3 mr-1" />
          </div>

          {/* Center: Desktop Navigation Links */}
          <nav className="hidden md:flex items-center gap-1 lg:gap-2">
            {navItems.map((item) => {
              const Icon = item.icon
              const isActive = activeNav === item.name
              return (
                <button
                  key={item.name}
                  type="button"
                  onClick={() => setActiveNav(item.name)}
                  className={`flex items-center gap-2 px-3.5 py-1.5 rounded-full text-sm font-medium transition-all duration-200 cursor-pointer ${
                    isActive
                      ? 'bg-sky-100/80 border border-sky-300/50 text-blue-600 shadow-[0_2px_8px_rgba(37,99,235,0.12)] font-semibold'
                      : 'text-slate-700 hover:text-blue-600 hover:bg-white/40'
                  }`}
                >
                  <Icon
                    className={`w-4 h-4 ${isActive ? 'text-blue-600' : 'text-slate-600'}`}
                  />
                  <span>{item.name}</span>
                </button>
              )
            })}
          </nav>

          {/* Right: CTA & Mobile Hamburger */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="cursor-pointer group flex items-center gap-1.5 px-4 sm:px-5 py-2 sm:py-2.5 rounded-full text-xs sm:text-sm font-semibold text-white bg-gradient-to-r from-sky-400 to-blue-600 hover:from-sky-500 hover:to-blue-700 shadow-[0_4px_16px_rgba(37,99,235,0.35)] hover:shadow-[0_6px_20px_rgba(37,99,235,0.5)] transition-all active:scale-95"
            >
              <span>Get Started</span>
              <ArrowRight className="w-3.5 h-3.5 transition-transform group-hover:translate-x-0.5" />
            </button>

            {/* Mobile Hamburger Button */}
            <button
              type="button"
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
              className="md:hidden p-2 rounded-full text-slate-700 hover:text-slate-900 hover:bg-white/50 transition-colors cursor-pointer"
              aria-label="Toggle navigation menu"
            >
              {mobileMenuOpen ? (
                <X className="w-5 h-5" />
              ) : (
                <Menu className="w-5 h-5" />
              )}
            </button>
          </div>
        </div>

        {/* Mobile Navigation Dropdown */}
        {mobileMenuOpen && (
          <div className="md:hidden mt-2 p-3 rounded-2xl bg-white/80 backdrop-blur-2xl border border-white/70 shadow-xl flex flex-col gap-1 animate-in fade-in slide-in-from-top-2 duration-200">
            {navItems.map((item) => {
              const Icon = item.icon
              const isActive = activeNav === item.name
              return (
                <button
                  key={item.name}
                  type="button"
                  onClick={() => {
                    setActiveNav(item.name)
                    setMobileMenuOpen(false)
                  }}
                  className={`flex items-center gap-3 px-4 py-2.5 rounded-xl text-sm font-medium transition-all text-left ${
                    isActive
                      ? 'bg-sky-100/90 text-blue-600 font-semibold'
                      : 'text-slate-700 hover:bg-white/50'
                  }`}
                >
                  <Icon
                    className={`w-4 h-4 ${isActive ? 'text-blue-600' : 'text-slate-500'}`}
                  />
                  <span>{item.name}</span>
                </button>
              )
            })}
          </div>
        )}
      </header>

      {activeNav === 'Routes' ? (
        <RoutesPage />
      ) : activeNav === 'About' ? (
        <AboutPage />
      ) : activeNav === 'Plan Journey' ? (
        /* Journey Planner Form View */
        <main className="relative z-20 flex-1 flex flex-col justify-center items-center max-w-7xl mx-auto w-full px-4 sm:px-8 py-8 sm:py-14">
          <div className="max-w-lg w-full p-6 sm:p-9 rounded-3xl bg-white/60 backdrop-blur-xl border border-white/70 shadow-[0_12px_40px_rgba(0,0,0,0.08)] animate-in fade-in zoom-in-95 duration-200">
            <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 tracking-tight text-center">
              Plan Your Journey
            </h1>
            <p className="mt-2 text-sm sm:text-base text-slate-600 leading-relaxed text-center">
              Enter your starting point and destination to explore your journey.
            </p>

            {/* Journey Search Form */}
            <form onSubmit={handleSearch} className="mt-6 flex flex-col gap-2.5">
              {/* From Input Field Container */}
              <div ref={fromContainerRef} className="relative">
                <div className="relative flex items-center rounded-2xl bg-white/80 border border-slate-200/90 focus-within:border-blue-500 focus-within:ring-2 focus-within:ring-blue-500/20 shadow-sm transition-all">
                  <div className="pl-3.5 pr-1 text-emerald-600 shrink-0">
                    <MapPin className="w-5 h-5" />
                  </div>
                  <div className="flex-1 py-2 px-2.5 text-left">
                    <label
                      htmlFor="from-input"
                      className="block text-[11px] font-semibold text-slate-500 uppercase tracking-wider text-left"
                    >
                      From
                    </label>
                    <input
                      id="from-input"
                      type="text"
                      autoComplete="off"
                      value={fromLocation}
                      onChange={(e) => {
                        const val = e.target.value
                        setFromLocation(val)
                        const exactMatch = stops.find(
                          (s) => s.stop_name.toLowerCase() === val.trim().toLowerCase()
                        )
                        setSelectedFromStop(exactMatch || null)
                        setFromDropdownOpen(true)
                        setFromHighlightedIndex(-1)
                        setValidationError(null)
                        setApiError(null)
                      }}
                      onFocus={() => {
                        if (fromLocation.trim()) setFromDropdownOpen(true)
                      }}
                      onKeyDown={handleFromKeyDown}
                      placeholder="Starting location (e.g. Majestic, Hebbal)"
                      className="w-full bg-transparent text-slate-900 font-medium text-sm sm:text-base placeholder:text-slate-400 focus:outline-none"
                    />
                  </div>
                  {selectedFromStop && (
                    <div
                      title="Verified BMTC Stop"
                      className="hidden sm:flex items-center gap-1 text-emerald-700 bg-emerald-50 border border-emerald-200/90 rounded-full px-2 py-0.5 text-[10px] font-semibold mr-1 shrink-0"
                    >
                      <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                      <span>Verified</span>
                    </div>
                  )}
                  {fromLocation && (
                    <button
                      type="button"
                      onClick={() => {
                        setFromLocation('')
                        setSelectedFromStop(null)
                        setFromDropdownOpen(false)
                        setValidationError(null)
                        setApiError(null)
                      }}
                      className="p-1.5 mr-2 rounded-full text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer"
                      aria-label="Clear starting location"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  )}
                </div>

                {/* From Suggestions Dropdown */}
                {fromDropdownOpen && fromLocation.trim() && (
                  <div
                    id="from-suggestions"
                    role="listbox"
                    className="absolute z-50 left-0 right-0 top-full mt-1.5 bg-white/95 backdrop-blur-xl border border-slate-200/90 rounded-2xl shadow-xl overflow-hidden py-1 max-h-60 overflow-y-auto animate-in fade-in zoom-in-95 duration-150 text-left"
                  >
                    {fromSuggestions.length > 0 ? (
                      fromSuggestions.map((stop, idx) => {
                        const isHighlighted = idx === fromHighlightedIndex
                        return (
                          <button
                            key={stop.stop_id}
                            role="option"
                            aria-selected={isHighlighted}
                            type="button"
                            onMouseDown={(e) => {
                              e.preventDefault()
                              selectFromStop(stop)
                            }}
                            onMouseEnter={() => setFromHighlightedIndex(idx)}
                            className={`w-full flex items-center justify-between gap-2 px-4 py-2.5 text-xs sm:text-sm text-left transition-colors cursor-pointer ${
                              isHighlighted
                                ? 'bg-sky-100 text-blue-700 font-semibold'
                                : 'text-slate-800 hover:bg-slate-50'
                            }`}
                          >
                            <div className="flex items-center gap-2.5 truncate">
                              <MapPin
                                className={`w-3.5 h-3.5 shrink-0 ${
                                  isHighlighted ? 'text-blue-600' : 'text-slate-400'
                                }`}
                              />
                              <span className="truncate">{stop.stop_name}</span>
                            </div>
                            <span className="text-[10px] text-slate-400 font-mono shrink-0">
                              BMTC
                            </span>
                          </button>
                        )
                      })
                    ) : (
                      <div className="px-4 py-3 text-center text-xs text-slate-500 font-medium">
                        No matching BMTC stops found
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Swap Button */}
              <div className="flex justify-center -my-1 z-10">
                <button
                  type="button"
                  onClick={handleSwap}
                  className="cursor-pointer group flex items-center justify-center w-9 h-9 rounded-full bg-white border border-slate-200 text-slate-600 hover:text-blue-600 hover:border-blue-400 hover:bg-sky-50/80 shadow-sm transition-all active:scale-90"
                  title="Swap starting location and destination"
                  aria-label="Swap starting location and destination"
                >
                  <ArrowUpDown className="w-4 h-4 transition-transform group-hover:rotate-180 duration-300" />
                </button>
              </div>

              {/* To Input Field Container */}
              <div ref={toContainerRef} className="relative">
                <div className="relative flex items-center rounded-2xl bg-white/80 border border-slate-200/90 focus-within:border-blue-500 focus-within:ring-2 focus-within:ring-blue-500/20 shadow-sm transition-all">
                  <div className="pl-3.5 pr-1 text-rose-500 shrink-0">
                    <MapPin className="w-5 h-5" />
                  </div>
                  <div className="flex-1 py-2 px-2.5 text-left">
                    <label
                      htmlFor="to-input"
                      className="block text-[11px] font-semibold text-slate-500 uppercase tracking-wider text-left"
                    >
                      To
                    </label>
                    <input
                      id="to-input"
                      type="text"
                      autoComplete="off"
                      value={toLocation}
                      onChange={(e) => {
                        const val = e.target.value
                        setToLocation(val)
                        const exactMatch = stops.find(
                          (s) => s.stop_name.toLowerCase() === val.trim().toLowerCase()
                        )
                        setSelectedToStop(exactMatch || null)
                        setToDropdownOpen(true)
                        setToHighlightedIndex(-1)
                        setValidationError(null)
                        setApiError(null)
                      }}
                      onFocus={() => {
                        if (toLocation.trim()) setToDropdownOpen(true)
                      }}
                      onKeyDown={handleToKeyDown}
                      placeholder="Destination (e.g. Whitefield, Silk Board)"
                      className="w-full bg-transparent text-slate-900 font-medium text-sm sm:text-base placeholder:text-slate-400 focus:outline-none"
                    />
                  </div>
                  {selectedToStop && (
                    <div
                      title="Verified BMTC Stop"
                      className="hidden sm:flex items-center gap-1 text-rose-700 bg-rose-50 border border-rose-200/90 rounded-full px-2 py-0.5 text-[10px] font-semibold mr-1 shrink-0"
                    >
                      <CheckCircle2 className="w-3 h-3 text-rose-600" />
                      <span>Verified</span>
                    </div>
                  )}
                  {toLocation && (
                    <button
                      type="button"
                      onClick={() => {
                        setToLocation('')
                        setSelectedToStop(null)
                        setToDropdownOpen(false)
                        setValidationError(null)
                        setApiError(null)
                      }}
                      className="p-1.5 mr-2 rounded-full text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors cursor-pointer"
                      aria-label="Clear destination"
                    >
                      <X className="w-4 h-4" />
                    </button>
                  )}
                </div>

                {/* To Suggestions Dropdown */}
                {toDropdownOpen && toLocation.trim() && (
                  <div
                    id="to-suggestions"
                    role="listbox"
                    className="absolute z-50 left-0 right-0 top-full mt-1.5 bg-white/95 backdrop-blur-xl border border-slate-200/90 rounded-2xl shadow-xl overflow-hidden py-1 max-h-60 overflow-y-auto animate-in fade-in zoom-in-95 duration-150 text-left"
                  >
                    {toSuggestions.length > 0 ? (
                      toSuggestions.map((stop, idx) => {
                        const isHighlighted = idx === toHighlightedIndex
                        return (
                          <button
                            key={stop.stop_id}
                            role="option"
                            aria-selected={isHighlighted}
                            type="button"
                            onMouseDown={(e) => {
                              e.preventDefault()
                              selectToStop(stop)
                            }}
                            onMouseEnter={() => setToHighlightedIndex(idx)}
                            className={`w-full flex items-center justify-between gap-2 px-4 py-2.5 text-xs sm:text-sm text-left transition-colors cursor-pointer ${
                              isHighlighted
                                ? 'bg-rose-50 text-rose-700 font-semibold'
                                : 'text-slate-800 hover:bg-slate-50'
                            }`}
                          >
                            <div className="flex items-center gap-2.5 truncate">
                              <MapPin
                                className={`w-3.5 h-3.5 shrink-0 ${
                                  isHighlighted ? 'text-rose-600' : 'text-slate-400'
                                }`}
                              />
                              <span className="truncate">{stop.stop_name}</span>
                            </div>
                            <span className="text-[10px] text-slate-400 font-mono shrink-0">
                              BMTC
                            </span>
                          </button>
                        )
                      })
                    ) : (
                      <div className="px-4 py-3 text-center text-xs text-slate-500 font-medium">
                        No matching BMTC stops found
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Schedule & Mode Filters */}
              <div className="grid grid-cols-2 gap-2.5 pt-1">
                <div className="rounded-2xl bg-white/80 border border-slate-200/90 px-3 py-2 text-left">
                  <label
                    htmlFor="day-select"
                    className="block text-[10px] font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    Day
                  </label>
                  <select
                    id="day-select"
                    value={selectedDay}
                    onChange={(e) => setSelectedDay(e.target.value)}
                    className="w-full bg-transparent text-slate-900 font-medium text-xs sm:text-sm focus:outline-none cursor-pointer"
                  >
                    <option value="">Any day</option>
                    <option value="monday">Monday</option>
                    <option value="tuesday">Tuesday</option>
                    <option value="wednesday">Wednesday</option>
                    <option value="thursday">Thursday</option>
                    <option value="friday">Friday</option>
                    <option value="saturday">Saturday</option>
                    <option value="sunday">Sunday</option>
                  </select>
                </div>

                <div className="rounded-2xl bg-white/80 border border-slate-200/90 px-3 py-2 text-left">
                  <label
                    htmlFor="departure-time-input"
                    className="block text-[10px] font-semibold text-slate-500 uppercase tracking-wider"
                  >
                    Departure After
                  </label>
                  <input
                    id="departure-time-input"
                    type="time"
                    value={departureAfter}
                    onChange={(e) => setDepartureAfter(e.target.value)}
                    className="w-full bg-transparent text-slate-900 font-medium text-xs sm:text-sm focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-center gap-1.5 pt-0.5">
                {(
                  [
                    { id: 'direct', label: 'Direct' },
                    { id: 'one_transfer', label: '1-Transfer' },
                    { id: 'two_transfer', label: '2-Transfer' },
                  ] as const
                ).map((mode) => {
                  const active = selectedModes.includes(mode.id)
                  return (
                    <button
                      key={mode.id}
                      type="button"
                      onClick={() => toggleMode(mode.id)}
                      className={`px-3 py-1 rounded-full text-xs font-semibold border transition-colors cursor-pointer ${
                        active
                          ? 'bg-[#13845B] text-white border-[#13845B]'
                          : 'bg-white/80 text-slate-600 border-slate-300 hover:border-slate-400'
                      }`}
                    >
                      {mode.label}
                    </button>
                  )
                })}
              </div>

              {/* Validation Error Alert */}
              {validationError && (
                <div
                  id="validation-error"
                  role="alert"
                  className="flex items-center gap-2 p-3 rounded-2xl bg-rose-50/95 border border-rose-200 text-rose-700 text-xs sm:text-sm font-medium animate-in fade-in duration-150 text-left"
                >
                  <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
                  <span>{validationError}</span>
                </div>
              )}

              {/* Search Routes Button */}
              <button
                type="submit"
                disabled={isLoading}
                className="mt-2 w-full flex items-center justify-center gap-2 py-3 sm:py-3.5 px-6 rounded-full font-semibold text-sm sm:text-base text-white bg-gradient-to-r from-[#13845B] to-emerald-600 hover:from-[#0f6c4a] hover:to-emerald-700 disabled:opacity-65 disabled:cursor-not-allowed shadow-[0_4px_16px_rgba(19,132,91,0.35)] hover:shadow-[0_6px_20px_rgba(19,132,91,0.5)] transition-all duration-200 active:scale-95 cursor-pointer"
              >
                {isLoading ? (
                  <>
                    <Loader2 className="w-4 h-4 sm:w-5 sm:h-5 animate-spin text-white/95" />
                    <span>Searching Routes...</span>
                  </>
                ) : (
                  <>
                    <Search className="w-4 h-4 sm:w-5 sm:h-5 text-white/95" />
                    <span>Search Routes</span>
                  </>
                )}
              </button>
            </form>
          </div>

          <div className="w-full max-w-3xl">
            <JourneyResults
              data={journeyResult}
              isLoading={isLoading}
              error={apiError}
              onRetry={() => void executeSearch()}
            />
          </div>
        </main>
      ) : (
        <>
          {/* Hero Content Section */}
          <main className="relative z-20 flex-1 flex flex-col justify-center max-w-7xl mx-auto w-full px-4 sm:px-8 py-8 sm:py-12">
            <div className="max-w-xl lg:max-w-2xl text-left">
              {/* Refined Display Heading: ~44-48px on desktop, balanced 2-line structure */}
              <h1 className="text-2xl sm:text-3xl md:text-4xl lg:text-[46px] font-bold text-slate-900 tracking-[-0.02em] leading-[1.18]">
                AI-Based <span className="text-[#1D64EC]">Bus Reliability</span>
                <span className="block mt-1 sm:mt-1.5">
                  and <span className="text-[#059669]">Crowd Prediction</span> System
                </span>
              </h1>

              {/* Subtitle */}
              <p className="mt-3.5 sm:mt-4 text-sm sm:text-base md:text-[17px] text-slate-600 leading-relaxed max-w-lg font-normal">
                Plan smarter journeys in Bengaluru with bus reliability insights,
                arrival estimates, and crowd level predictions.
              </p>

              {/* CTA Button */}
              <div className="mt-6 sm:mt-7">
                <button
                  type="button"
                  onClick={() => setActiveNav('Plan Journey')}
                  className="cursor-pointer group inline-flex items-center gap-2.5 px-6 sm:px-7 py-3 sm:py-3.5 rounded-full font-semibold text-sm sm:text-base text-white bg-blue-600 hover:bg-blue-700 shadow-[0_8px_25px_rgba(37,99,235,0.45)] hover:shadow-[0_12px_32px_rgba(37,99,235,0.6)] transition-all duration-200 active:scale-95"
                >
                  <Network className="w-4 h-4 sm:w-5 sm:h-5 text-white/95" />
                  <span>Plan Your Journey</span>
                  <ArrowRight className="w-4 h-4 transition-transform group-hover:translate-x-1" />
                </button>
              </div>
            </div>
          </main>

          {/* Bottom Feature Cards (Dock Layout) */}
          <footer className="relative z-20 pb-5 sm:pb-7 px-3 sm:px-6 max-w-7xl mx-auto w-full">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 items-stretch">
              {featureCards.map((card) => {
                const Icon = card.icon
                return (
                  <div
                    key={card.title}
                    className={`relative overflow-hidden rounded-2xl sm:rounded-3xl p-3.5 sm:p-4 flex items-center gap-3.5 backdrop-blur-xl border ${card.borderGlow} ${card.cardBg} ${card.glowShadow} transition-all duration-300 hover:-translate-y-1 text-left min-h-[72px] sm:min-h-[80px]`}
                  >
                    {/* Icon Badge */}
                    <div
                      className={`w-10 h-10 sm:w-11 sm:h-11 rounded-full ${card.badgeBg} ${card.badgeShadow} flex items-center justify-center shrink-0 shadow-md`}
                    >
                      <Icon className="w-5 h-5 text-white" />
                    </div>

                    {/* Card Typography with enhanced contrast */}
                    <div className="flex flex-col min-w-0">
                      <span className="text-white font-semibold text-sm sm:text-[15px] leading-tight drop-shadow-[0_1px_2px_rgba(0,0,0,0.65)] truncate">
                        {card.title}
                      </span>
                      {card.subtitle && (
                        <span
                          className={`${card.textAccent} text-xs leading-tight font-medium drop-shadow-[0_1px_1px_rgba(0,0,0,0.5)] opacity-95 mt-0.5 truncate`}
                        >
                          {card.subtitle}
                        </span>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </footer>
        </>
      )}
    </div>
  )
}
