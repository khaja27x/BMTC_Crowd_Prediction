import {
  AlertCircle,
  Award,
  Cpu,
  Database,
  Info,
  Route,
  ShieldCheck,
  Target,
  Users,
} from 'lucide-react'

export default function AboutPage() {
  return (
    <main className="relative z-20 flex-1 max-w-5xl mx-auto w-full px-4 sm:px-8 py-6 sm:py-10">
      <div className="rounded-3xl bg-[#F5F5F0]/95 backdrop-blur-xl border border-white/80 shadow-[0_12px_40px_rgba(0,0,0,0.08)] p-5 sm:p-8 text-left text-[#1D2523] space-y-6">
        {/* Header */}
        <div className="border-b border-slate-200 pb-5">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#13845B]/10 text-[#13845B] text-xs font-bold">
            <Info className="w-3.5 h-3.5" />
            Project Documentation
          </span>
          <h1 className="mt-2 text-2xl sm:text-3xl font-bold tracking-tight">
            AI-Based BMTC Reliability and Crowd Prediction System
          </h1>
          <p className="mt-2 text-sm text-slate-600 leading-relaxed">
            An offline-first transit intelligence platform for Bengaluru
            Metropolitan Transport Corporation (BMTC) bus journeys, combining
            schedule-aware multi-transfer routing with GTFS-based crowd,
            reliability, and multi-criteria ranking estimates.
          </p>
        </div>

        {/* Problem & Objectives */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <section className="rounded-2xl bg-white border border-slate-200/90 p-5">
            <div className="flex items-center gap-2 font-bold text-base">
              <AlertCircle className="w-5 h-5 text-[#13845B]" />
              <h2>Problem Statement</h2>
            </div>
            <p className="mt-2 text-xs sm:text-sm text-slate-600 leading-relaxed">
              Daily commuters in Bengaluru often lack unified visibility into
              multi-leg bus connections, expected crowding during peak windows,
              and transfer vulnerability—making it difficult to compare direct
              and transfer journeys beyond raw travel time.
            </p>
          </section>

          <section className="rounded-2xl bg-white border border-slate-200/90 p-5">
            <div className="flex items-center gap-2 font-bold text-base">
              <Target className="w-5 h-5 text-[#13845B]" />
              <h2>Project Objectives</h2>
            </div>
            <ul className="mt-2 text-xs sm:text-sm text-slate-600 space-y-1.5 list-disc pl-4">
              <li>
                Provide fast direct, 1-transfer, and bounded 2-transfer BMTC
                route search across 10,128 stops and 5,063 routes.
              </li>
              <li>
                Estimate LOW, MEDIUM, and HIGH crowd levels from GTFS schedule
                and connectivity patterns.
              </li>
              <li>
                Assess schedule reliability and transfer risk for every journey
                option.
              </li>
              <li>
                Rank journeys transparently and highlight the BEST JOURNEY.
              </li>
            </ul>
          </section>
        </div>

        {/* How Each Engine Works */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <section className="rounded-2xl bg-white border border-slate-200/90 p-5">
            <div className="flex items-center gap-2 font-bold text-sm sm:text-base">
              <Route className="w-4 h-4 text-[#13845B]" />
              <h2>Journey Planning Engine</h2>
            </div>
            <p className="mt-2 text-xs sm:text-sm text-slate-600 leading-relaxed">
              Uses pre-indexed GTFS trip patterns and an in-memory{' '}
              <code>TopologyCache</code> over a read-only SQLite database to
              evaluate direct routes, schedule-aligned 1-transfer connections,
              and bounded 3-round 2-transfer journeys with overnight GTFS time
              support.
            </p>
          </section>

          <section className="rounded-2xl bg-white border border-slate-200/90 p-5">
            <div className="flex items-center gap-2 font-bold text-sm sm:text-base">
              <Users className="w-4 h-4 text-[#13845B]" />
              <h2>Crowd Prediction</h2>
            </div>
            <p className="mt-2 text-xs sm:text-sm text-slate-600 leading-relaxed">
              The production API uses a deterministic static GTFS heuristic
              combining time-of-day peak windows, weekday vs. weekend weights,
              stop connectivity, and scheduled frequency to classify each leg as{' '}
              <strong>LOW</strong>, <strong>MEDIUM</strong>, or{' '}
              <strong>HIGH</strong>. An isolated scikit-learn ML prototype also
              exists for synthetic dataset experiments.
            </p>
          </section>

          <section className="rounded-2xl bg-white border border-slate-200/90 p-5">
            <div className="flex items-center gap-2 font-bold text-sm sm:text-base">
              <ShieldCheck className="w-4 h-4 text-[#13845B]" />
              <h2>Reliability Estimation</h2>
            </div>
            <p className="mt-2 text-xs sm:text-sm text-slate-600 leading-relaxed">
              Scores schedule exposure from scheduled duration, intermediate
              stop count, peak-hour departure, weekday effects, hub degree, and
              transfer wait buffers/headways to report <strong>HIGH</strong>,{' '}
              <strong>MODERATE</strong>, or <strong>LOW</strong> schedule
              reliability.
            </p>
          </section>

          <section className="rounded-2xl bg-white border border-slate-200/90 p-5">
            <div className="flex items-center gap-2 font-bold text-sm sm:text-base">
              <Award className="w-4 h-4 text-[#13845B]" />
              <h2>AI Journey Ranking</h2>
            </div>
            <p className="mt-2 text-xs sm:text-sm text-slate-600 leading-relaxed">
              Normalizes all candidate journeys on a 0–100 scale using weighted
              criteria: <strong>35%</strong> travel duration,{' '}
              <strong>25%</strong> estimated crowd, <strong>25%</strong>{' '}
              schedule reliability, <strong>10%</strong> transfer count, and{' '}
              <strong>5%</strong> transfer wait time, marking the top option as{' '}
              <strong>BEST JOURNEY</strong>.
            </p>
          </section>
        </div>

        {/* Technology Stack */}
        <section className="rounded-2xl bg-white border border-slate-200/90 p-5">
          <div className="flex items-center gap-2 font-bold text-sm sm:text-base">
            <Cpu className="w-4 h-4 text-[#13845B]" />
            <h2>Technology Stack</h2>
          </div>
          <div className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="rounded-xl bg-[#F5F5F0] p-3 border border-slate-200">
              <span className="font-bold text-[#13845B] block">Frontend</span>
              <span className="text-slate-700">
                React 19, TypeScript, Vite 8, Tailwind CSS 4, Lucide Icons
              </span>
            </div>
            <div className="rounded-xl bg-[#F5F5F0] p-3 border border-slate-200">
              <span className="font-bold text-[#13845B] block">Backend</span>
              <span className="text-slate-700">
                Python 3.13, FastAPI, Uvicorn, Pydantic
              </span>
            </div>
            <div className="rounded-xl bg-[#F5F5F0] p-3 border border-slate-200">
              <span className="font-bold text-[#13845B] block">
                Data & ML Experiment
              </span>
              <span className="text-slate-700">
                Read-only SQLite GTFS DB (10,128 stops, 5,063 routes),
                scikit-learn
              </span>
            </div>
          </div>
        </section>

        {/* Limitations & Disclaimer */}
        <section className="rounded-2xl bg-amber-50/90 border border-amber-200 p-5">
          <div className="flex items-center gap-2 font-bold text-sm sm:text-base text-amber-950">
            <Database className="w-4 h-4 text-amber-700" />
            <h2>Project Limitations & Estimate Disclaimer</h2>
          </div>
          <p className="mt-2 text-xs sm:text-sm text-amber-900 leading-relaxed">
            All crowd levels, occupancy percentages, and reliability scores
            shown in this application are{' '}
            <strong>static GTFS schedule-based heuristic estimates</strong>.
            They are <strong>not</strong> live passenger counts, real-time GPS
            vehicle positions, or historical bus delay measurements.
          </p>
        </section>
      </div>
    </main>
  )
}
