import { Users } from 'lucide-react'
import high1Img from '../assets/crowd/high1.png.jpeg'
import high2Img from '../assets/crowd/high2.png.jpeg'
import medium1Img from '../assets/crowd/medium1.png.jpeg'
import medium2Img from '../assets/crowd/medium2.png.jpeg'
import low1Img from '../assets/crowd/low1.png.jpeg'
import low2Img from '../assets/crowd/low2.png.jpeg'

const LEGEND_TIERS = [
  {
    level: 'LOW',
    badgeClass: 'bg-emerald-100 text-emerald-800 border-emerald-300',
    description:
      'Lower estimated occupancy — typically off-peak periods or lower-connectivity stops with more available seating.',
    images: [
      { src: low1Img, alt: 'LOW crowd level bus interior view 1' },
      { src: low2Img, alt: 'LOW crowd level bus interior view 2' },
    ],
  },
  {
    level: 'MEDIUM',
    badgeClass: 'bg-amber-100 text-amber-800 border-amber-300',
    description:
      'Moderate estimated occupancy — balanced passenger load during midday or shoulder travel hours.',
    images: [
      { src: medium1Img, alt: 'MEDIUM crowd level bus interior view 1' },
      { src: medium2Img, alt: 'MEDIUM crowd level bus interior view 2' },
    ],
  },
  {
    level: 'HIGH',
    badgeClass: 'bg-rose-100 text-rose-800 border-rose-300',
    description:
      'Higher estimated occupancy — peak commute windows or major transit hubs with limited standing room.',
    images: [
      { src: high1Img, alt: 'HIGH crowd level bus interior view 1' },
      { src: high2Img, alt: 'HIGH crowd level bus interior view 2' },
    ],
  },
] as const

export default function CrowdLegend() {
  return (
    <section className="rounded-2xl bg-[#F5F5F0]/95 border border-white/80 p-4 sm:p-5 shadow-sm text-left">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Users className="w-4 h-4 text-[#13845B]" />
          <h3 className="text-sm sm:text-base font-bold text-[#1D2523]">
            Crowd Prediction Legend
          </h3>
        </div>
        <span className="text-[11px] font-medium text-slate-500">
          Static GTFS schedule-based estimates (not live occupancy)
        </span>
      </div>

      <div className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-3">
        {LEGEND_TIERS.map((tier) => (
          <div
            key={tier.level}
            className="rounded-xl bg-white border border-slate-200/90 p-3 flex flex-col justify-between"
          >
            <div>
              <span
                className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold border ${tier.badgeClass}`}
              >
                {tier.level}
              </span>
              <p className="mt-2 text-xs text-slate-600 leading-relaxed">
                {tier.description}
              </p>
            </div>
            <div className="mt-2.5 grid grid-cols-2 gap-1.5">
              {tier.images.map((img) => (
                <img
                  key={img.alt}
                  src={img.src}
                  alt={img.alt}
                  className="w-full h-16 object-cover rounded-lg border border-slate-200/80"
                />
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}
