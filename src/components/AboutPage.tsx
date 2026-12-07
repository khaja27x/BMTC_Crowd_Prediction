import {
  AlertCircle,
  Award,
  Cpu,
  Database,
  Gauge,
  Info,
  Mail,
  Route,
  ShieldCheck,
  Target,
  Users,
  Zap,
} from 'lucide-react'

const contactEmails = [
  'khajacrazy03@gmail.com',
  'p.revanthsai988003@gmail.com',
  'sanjayreddy7658@gmail.com',
  'snehareddysnehareddy535@gmail.com',
]

const featureCards = [
  {
    icon: Route,
    eyebrow: '01 · PLAN',
    title: 'Journey planning',
    description:
      'Explore direct trips and connections with one or two transfers, built from ordered BMTC route patterns and scheduled times.',
    tone: 'emerald',
  },
  {
    icon: Users,
    eyebrow: '02 · ESTIMATE',
    title: 'Crowd prediction',
    description:
      'See LOW, MEDIUM, or HIGH crowd estimates based on schedule frequency, time of day, weekday, and stop connectivity.',
    tone: 'sky',
  },
  {
    icon: ShieldCheck,
    eyebrow: '03 · COMPARE',
    title: 'Schedule reliability',
    description:
      'Compare journey options using schedule exposure, stop patterns, peak periods, and transfer wait buffers.',
    tone: 'violet',
  },
  {
    icon: Award,
    eyebrow: '04 · CHOOSE',
    title: 'Transparent ranking',
    description:
      'Review a weighted score across duration, estimated crowd, reliability, transfer count, and transfer wait.',
    tone: 'amber',
  },
]

const toneStyles: Record<string, { icon: string; badge: string }> = {
  emerald: { icon: 'bg-emerald-100 text-emerald-700', badge: 'text-emerald-700' },
  sky: { icon: 'bg-sky-100 text-sky-700', badge: 'text-sky-700' },
  violet: { icon: 'bg-violet-100 text-violet-700', badge: 'text-violet-700' },
  amber: { icon: 'bg-amber-100 text-amber-700', badge: 'text-amber-700' },
}

function InstagramMark() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="h-4 w-4 fill-none stroke-current stroke-[1.8]">
      <rect x="3.25" y="3.25" width="17.5" height="17.5" rx="5" />
      <circle cx="12" cy="12" r="4" />
      <circle cx="17.7" cy="6.5" r="1" className="fill-current stroke-none" />
    </svg>
  )
}

function TwitterMark() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="h-4 w-4 fill-current">
      <path d="M22 5.9a8.2 8.2 0 0 1-2.36.65 4.12 4.12 0 0 0 1.8-2.27 8.23 8.23 0 0 1-2.61 1 4.1 4.1 0 0 0-7 3.74 11.64 11.64 0 0 1-8.45-4.28 4.1 4.1 0 0 0 1.27 5.48 4.07 4.07 0 0 1-1.86-.52v.05a4.1 4.1 0 0 0 3.29 4.02 4.13 4.13 0 0 1-1.85.07 4.11 4.11 0 0 0 3.83 2.85A8.23 8.23 0 0 1 2 18.4a11.61 11.61 0 0 0 6.29 1.84c7.55 0 11.68-6.25 11.68-11.67l-.01-.53A8.32 8.32 0 0 0 22 5.9Z" />
    </svg>
  )
}

export default function AboutPage() {
  return (
    <main className="relative z-20 mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-8 sm:py-10">
      <div
        className="overflow-hidden border border-white/80 text-left text-[#1D2523] shadow-[0_20px_60px_rgba(18,56,45,0.13)] backdrop-blur-2xl"
        style={{
          borderRadius: '32px',
          background: 'linear-gradient(145deg, rgba(220,240,255,0.88), rgba(205,231,250,0.82) 52%, rgba(220,241,249,0.86))',
          WebkitBackdropFilter: 'blur(22px)',
          backdropFilter: 'blur(22px)',
        }}
      >
        <header
          className="relative mx-3 mt-3 overflow-hidden rounded-[1.75rem] px-5 py-7 text-[#1D2523] sm:mx-5 sm:mt-5 sm:px-8 sm:py-9"
          style={{
            background: 'transparent',
          }}
        >
          <div className="pointer-events-none absolute -right-20 -top-28 h-80 w-80 rounded-full border border-emerald-700/10" />
          <div className="pointer-events-none absolute -right-5 -top-12 h-56 w-56 rounded-full border border-sky-700/10" />
          <div className="relative">
          <div className="max-w-3xl">
            <span className="inline-flex items-center gap-2 rounded-full border border-emerald-800/10 bg-white/65 px-3 py-1.5 text-xs font-bold tracking-wide text-[#13845B] shadow-sm">
              <Info className="h-4 w-4" />
              ABOUT THE PROJECT
            </span>
            <h1 className="mt-5 text-3xl font-extrabold leading-tight tracking-tight sm:text-4xl lg:text-5xl">
              Plan your Bengaluru bus journey with confidence.
            </h1>
            <p className="mt-4 max-w-2xl text-sm leading-7 text-slate-600 sm:text-base">
              Find direct and transfer routes, compare scheduled travel times,
              and review crowd and reliability estimates—all in one place.
            </p>
          </div>
          <div className="mt-8 grid grid-cols-1 gap-x-10 gap-y-6 sm:grid-cols-2">
            <div className="min-w-0 border-b border-[#13845B]/15 pb-4">
              <div className="flex items-center gap-2 text-[#13845B]"><Route className="h-4 w-4" /><span className="text-[11px] font-semibold uppercase tracking-wider">Route options</span></div>
              <p className="mt-2 text-sm font-bold text-[#1D2523]">Direct + transfers</p>
              <p className="mt-1 text-xs leading-5 text-slate-600">Compare trips with zero, one, or two transfers.</p>
            </div>
            <div className="min-w-0 border-b border-[#13845B]/15 pb-4">
              <div className="flex items-center gap-2 text-[#13845B]"><Gauge className="h-4 w-4" /><span className="text-[11px] font-semibold uppercase tracking-wider">Trip estimates</span></div>
              <p className="mt-2 text-sm font-bold text-[#1D2523]">Crowd + reliability</p>
              <p className="mt-1 text-xs leading-5 text-slate-600">Schedule-based estimates help compare options.</p>
            </div>
          </div>
          </div>
        </header>

        <div className="space-y-7 px-5 py-8 sm:space-y-8 sm:px-8 sm:py-10 lg:px-10">
          <section className="grid gap-4 lg:grid-cols-[1.15fr_0.85fr]">
            <div className="rounded-3xl border border-slate-200 bg-white p-5 sm:p-7">
              <div className="flex items-center gap-3">
                <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-rose-50 text-rose-600"><AlertCircle className="h-5 w-5" /></span>
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[#13845B]">Plan with context</p>
                  <h2 className="mt-0.5 text-lg font-bold sm:text-xl">See the full journey before you go</h2>
                </div>
              </div>
              <p className="mt-4 text-sm leading-7 text-slate-600">
                Search your stops, review direct and transfer options, and
                compare scheduled times alongside crowd and reliability
                estimates—all in one view.
              </p>
            </div>

            <div className="rounded-3xl border border-emerald-200 bg-emerald-50/80 p-5 sm:p-7">
              <div className="flex items-center gap-3">
                <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white text-[#13845B]"><Target className="h-5 w-5" /></span>
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[#13845B]">What it aims to do</p>
                  <h2 className="mt-0.5 text-lg font-bold sm:text-xl">Help you compare options</h2>
                </div>
              </div>
              <p className="mt-4 text-sm leading-7 text-slate-700">
                Find connected routes, understand schedule-based estimates, and
                compare options with clear criteria—while keeping the source and
                limits of each estimate visible.
              </p>
            </div>
          </section>

          <section>
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-[#13845B]">What’s inside</p>
                <h2 className="mt-1 text-2xl font-extrabold tracking-tight">Four parts, one journey view</h2>
              </div>
              <p className="max-w-md text-sm text-slate-500">From finding a connection to comparing its estimated conditions.</p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              {featureCards.map(({ icon: Icon, eyebrow, title, description, tone }) => (
                <article key={title} className="group rounded-3xl border border-slate-200 bg-white p-5 transition duration-200 hover:-translate-y-0.5 hover:border-emerald-200 hover:shadow-lg sm:p-6">
                  <div className="flex items-start justify-between">
                    <span className={`flex h-12 w-12 items-center justify-center rounded-2xl ${toneStyles[tone].icon}`}><Icon className="h-5 w-5" /></span>
                    <span className={`text-[10px] font-extrabold tracking-[0.16em] ${toneStyles[tone].badge}`}>{eyebrow}</span>
                  </div>
                  <h3 className="mt-5 text-lg font-bold">{title}</h3>
                  <p className="mt-2 text-sm leading-6 text-slate-600">{description}</p>
                </article>
              ))}
            </div>
          </section>

          <section
            className="grid gap-4 lg:grid-cols-[0.8fr_1.2fr]"
            style={{ marginTop: '32px', rowGap: '32px' }}
          >
            <div className="rounded-3xl border border-slate-200 bg-white p-7 text-[#1D2523] shadow-sm sm:p-9 lg:p-10">
              <div className="flex items-center gap-2 text-[#13845B]"><Zap className="h-5 w-5" /><h2 className="font-bold">How it works</h2></div>
              <ol className="mt-7 grid grid-cols-1 gap-4 sm:grid-cols-3 sm:gap-5">
                {[
                  ['01', 'Choose your stops', 'Search the BMTC stop catalog.'],
                  ['02', 'Explore connections', 'Check direct and transfer journeys.'],
                  ['03', 'Compare estimates', 'Review time, crowd, and reliability.'],
                ].map(([number, title, copy]) => (
                  <li key={number} className="flex min-h-28 gap-3 rounded-2xl border border-sky-100 bg-sky-50/70 p-4 sm:flex-col sm:gap-4 sm:p-5">
                    <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-emerald-100 text-xs font-bold text-[#13845B]">{number}</span>
                    <div><p className="text-sm font-semibold">{title}</p><p className="mt-0.5 text-xs leading-5 text-slate-600">{copy}</p></div>
                  </li>
                ))}
              </ol>
            </div>

            <div className="rounded-3xl border border-slate-200 bg-white p-5 sm:p-7">
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-100 text-slate-700"><Cpu className="h-5 w-5" /></span>
                <div><p className="text-[11px] font-bold uppercase tracking-[0.16em] text-slate-500">Built with</p><h2 className="text-lg font-bold">A practical, offline-first stack</h2></div>
              </div>
              <div className="mt-5 grid gap-3 sm:grid-cols-3">
                {[
                  ['Frontend', 'React · TypeScript · Vite'],
                  ['Backend', 'Python · FastAPI · Pydantic'],
                  ['Transit data', 'GTFS · SQLite'],
                ].map(([name, value]) => (
                  <div key={name} className="rounded-2xl bg-[#F5F5F0] p-4">
                    <p className="text-xs font-bold text-[#13845B]">{name}</p>
                    <p className="mt-1 text-xs leading-5 text-slate-600">{value}</p>
                  </div>
                ))}
              </div>
              <div className="mt-4 flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4">
                <Database className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                <p className="text-xs leading-5 text-amber-950">
                  Crowd and reliability values are schedule-based heuristic estimates. They are not live passenger counts, GPS positions, or observed bus delays.
                </p>
              </div>
            </div>
          </section>
        </div>

        <footer
          className="mx-5 mb-5 rounded-3xl border border-white/80 px-5 py-7 text-[#17334B] shadow-[0_12px_34px_rgba(43,95,128,0.16)] sm:mx-8 sm:mb-8 sm:px-8 sm:py-9 lg:mx-10"
          style={{
            background: 'linear-gradient(135deg, #DCEEFF 0%, #CDE5FA 55%, #E1F3FA 100%)',
            fontFamily: "'Segoe UI', Arial, sans-serif",
          }}
        >
          <div className="grid gap-8 md:grid-cols-[0.8fr_1.2fr] md:items-start">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.18em] text-[#13845B]">Contact</p>
              <h2 className="mt-2 text-xl font-extrabold">Get in touch with the team</h2>
                <p className="mt-2 max-w-sm text-sm leading-6 text-slate-600">
                Questions or feedback about the BMTC journey planner? Reach out by email.
              </p>
              <div className="mt-5">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">Social</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <span className="inline-flex items-center gap-2 rounded-full border border-white/80 bg-white/55 px-3 py-2 text-xs font-semibold text-slate-700">
                    <span className="text-[#13845B]"><InstagramMark /></span> Instagram
                  </span>
                  <span className="inline-flex items-center gap-2 rounded-full border border-white/80 bg-white/55 px-3 py-2 text-xs font-semibold text-slate-700">
                    <span className="text-[#13845B]"><TwitterMark /></span> Twitter
                  </span>
                </div>
              </div>
            </div>

            <div className="grid gap-2 sm:grid-cols-2">
              {contactEmails.map((email) => (
                <a
                  key={email}
                  href={`mailto:${email}`}
                  className="inline-flex min-w-0 items-center gap-2.5 rounded-2xl border border-white/90 bg-white/60 px-3.5 py-3 text-sm font-medium text-slate-700 transition hover:border-sky-300 hover:bg-white/85"
                >
                  <Mail className="h-4 w-4 shrink-0 text-[#13845B]" />
                  <span className="truncate">{email}</span>
                </a>
              ))}
            </div>
          </div>
          <div className="mt-7 border-t border-sky-900/10 pt-4 text-xs text-slate-500">
            BMTC Journey Planner · Schedule-based estimates for trip comparison
          </div>
        </footer>
      </div>
    </main>
  )
}
