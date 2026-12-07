import {
  ArrowLeft,
  ArrowRight,
  BarChart3,
  CalendarDays,
  Clock3,
  Gauge,
  Home,
  Info,
  Network,
  ShieldCheck,
  Timer,
  Users,
} from 'lucide-react'

export type InsightPageKind = 'crowd' | 'reliability'

interface InsightsPageProps {
  kind: InsightPageKind
  onHome: () => void
  onPlanJourney: () => void
}

const crowdSteps = [
  {
    icon: Clock3,
    title: 'Use the requested time',
    description:
      'The estimate uses the departure time and weekday selected for the journey search.',
  },
  {
    icon: Network,
    title: 'Consider service context',
    description:
      'Time of day, weekday or weekend, stop connectivity, and scheduled route frequency contribute to the heuristic.',
  },
  {
    icon: BarChart3,
    title: 'Show an estimated level',
    description:
      'The result is grouped as LOW, MEDIUM, or HIGH with a relative occupancy estimate for comparison.',
  },
]

const reliabilitySteps = [
  {
    icon: Clock3,
    title: 'Review the timetable',
    description:
      'Scheduled journey duration, departure period, and the number of intermediate stops are assessed.',
  },
  {
    icon: Network,
    title: 'Check connection exposure',
    description:
      'For transfers, the estimate considers the scheduled wait, connecting service headway, and transfer-stop connectivity.',
  },
  {
    icon: ShieldCheck,
    title: 'Compare reliability levels',
    description:
      'Each option receives a schedule-based reliability level so you can compare journeys using the same approach.',
  },
]

const reliabilityFactors = [
  {
    icon: Clock3,
    title: 'Scheduled journey length',
    description: 'Longer scheduled trips and more intermediate stops add more schedule exposure to the estimate.',
  },
  {
    icon: CalendarDays,
    title: 'Departure period and day',
    description: 'The selected departure time is grouped into peak, shoulder, midday, or off-peak periods, and the selected weekday or weekend day is considered.',
  },
  {
    icon: Network,
    title: 'Stop connectivity',
    description: 'The route pattern coverage around boarding, alighting, and transfer stops contributes to the heuristic.',
  },
  {
    icon: Timer,
    title: 'Transfer buffer and service gap',
    description: 'For a transfer, the scheduled wait and the next connecting service headway help describe how exposed that connection is.',
  },
]

export default function InsightsPage({
  kind,
  onHome,
  onPlanJourney,
}: InsightsPageProps) {
  const isCrowd = kind === 'crowd'
  const steps = isCrowd ? crowdSteps : reliabilitySteps

  return (
    <main className="relative z-20 mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-8 sm:py-10">
      <div className="rounded-[2rem] border border-white/80 bg-[#F5F5F0]/95 p-5 text-left text-[#1D2523] shadow-[0_20px_60px_rgba(18,56,45,0.13)] backdrop-blur-xl sm:p-8 lg:p-10">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={onHome}
            className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 shadow-sm transition hover:border-emerald-200 hover:text-[#13845B]"
          >
            <ArrowLeft className="h-4 w-4" /> Back to home
          </button>
          <span className="inline-flex items-center gap-2 rounded-full bg-emerald-50 px-3 py-1.5 text-xs font-bold text-[#13845B]">
            {isCrowd ? <Users className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
            {isCrowd ? 'CROWD PREDICTION' : 'SCHEDULE RELIABILITY'}
          </span>
        </div>

        <header className="mt-8 max-w-3xl">
          <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
            {isCrowd ? 'How crowd estimates work' : 'How schedule reliability works'}
          </h1>
          <p className="mt-4 text-sm leading-7 text-slate-600 sm:text-base">
            {isCrowd
              ? 'The app calculates a schedule-based crowd estimate to help compare journey options. It does not measure passengers on a bus.'
              : 'The app compares timetable and transfer conditions to estimate schedule reliability. It does not observe live traffic or actual bus delays.'}
          </p>
        </header>

        <section className="mt-8 grid gap-4 md:grid-cols-3">
          {steps.map(({ icon: Icon, title, description }, index) => (
            <article key={title} className="rounded-3xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6">
              <div className="flex items-center justify-between">
                <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-emerald-50 text-[#13845B]">
                  <Icon className="h-5 w-5" />
                </span>
                <span className="text-xs font-extrabold tracking-widest text-emerald-700">0{index + 1}</span>
              </div>
              <h2 className="mt-5 text-lg font-bold">{title}</h2>
              <p className="mt-2 text-sm leading-6 text-slate-600">{description}</p>
            </article>
          ))}
        </section>

        {!isCrowd && (
          <>
            <section className="mt-8">
              <div className="mb-4">
                <p className="text-xs font-bold uppercase tracking-[0.16em] text-[#13845B]">What goes into it</p>
                <h2 className="mt-2 text-2xl font-extrabold tracking-tight">Factors behind each reliability estimate</h2>
                <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-600 sm:text-base">
                  The app combines these schedule indicators into a consistent comparison score for each journey option.
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                {reliabilityFactors.map(({ icon: Icon, title, description }) => (
                  <article key={title} className="flex gap-4 rounded-2xl border border-slate-200 bg-white/85 p-4 sm:p-5">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-[#13845B]">
                      <Icon className="h-5 w-5" />
                    </span>
                    <div>
                      <h3 className="font-bold">{title}</h3>
                      <p className="mt-1 text-sm leading-6 text-slate-600">{description}</p>
                    </div>
                  </article>
                ))}
              </div>
            </section>

            <section className="mt-6 rounded-3xl border border-emerald-100 bg-emerald-50/70 p-5 sm:p-6">
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white text-[#13845B]">
                  <Gauge className="h-5 w-5" />
                </span>
                <div>
                  <p className="text-xs font-bold uppercase tracking-[0.14em] text-[#13845B]">Reading the result</p>
                  <h2 className="mt-1 text-lg font-extrabold">A comparison indicator, not a punctuality probability</h2>
                </div>
              </div>
              <p className="mt-3 max-w-4xl text-sm leading-6 text-slate-700">
                The displayed score is a heuristic index from 0 to 100. Higher means fewer schedule-risk indicators in this model; it does not mean that a bus has that percentage chance of arriving on time.
              </p>
              <div className="mt-4 grid gap-3 sm:grid-cols-3">
                <div className="rounded-2xl bg-white p-4"><p className="font-extrabold text-emerald-700">HIGH · 65–100</p><p className="mt-1 text-sm text-slate-600">Fewer estimated schedule-risk indicators.</p></div>
                <div className="rounded-2xl bg-white p-4"><p className="font-extrabold text-amber-700">MODERATE · 40–64</p><p className="mt-1 text-sm text-slate-600">Some schedule or connection exposure.</p></div>
                <div className="rounded-2xl bg-white p-4"><p className="font-extrabold text-rose-700">LOW · 0–39</p><p className="mt-1 text-sm text-slate-600">More estimated schedule-risk indicators.</p></div>
              </div>
            </section>
          </>
        )}

        {!isCrowd && (
          <section className="mt-6 flex items-start gap-3 rounded-2xl border border-sky-200 bg-sky-50 p-4 sm:p-5">
            <Info className="mt-0.5 h-5 w-5 shrink-0 text-sky-700" />
            <div>
              <h2 className="text-sm font-bold text-sky-950">Estimate, not a live service guarantee</h2>
              <p className="mt-1 text-sm leading-6 text-sky-900">
                Reliability levels are derived from static GTFS schedules and transfer heuristics—not GPS positions, live traffic, or historical delay observations.
              </p>
            </div>
          </section>
        )}

        <div className="mt-8 flex flex-wrap gap-3">
          <button
            type="button"
            onClick={onPlanJourney}
            className="inline-flex items-center gap-2 rounded-full bg-[#13845B] px-5 py-3 text-sm font-bold text-white shadow-md transition hover:bg-[#0f6c4a]"
          >
            <span>Plan a journey</span><ArrowRight className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={onHome}
            aria-label="Return home"
            className="inline-flex items-center gap-2 rounded-full border border-slate-300 bg-white px-5 py-3 text-sm font-semibold text-slate-700 transition hover:bg-slate-50"
          >
            <Home className="h-4 w-4" /> Home
          </button>
        </div>
      </div>
    </main>
  )
}
