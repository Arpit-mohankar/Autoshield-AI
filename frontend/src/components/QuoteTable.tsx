import { formatINR } from '../lib/format'
import type { Plan, Quote } from '../types'

function breakdown(plan: Plan): string[] {
  const parts: string[] = []
  if (plan.own_damage) parts.push(`OD ${formatINR(plan.own_damage)}`)
  if (plan.ncb_discount) parts.push(`NCB −${formatINR(plan.ncb_discount)}`)
  parts.push(`TP ${formatINR(plan.third_party)}`)
  if (plan.zero_dep) parts.push(`Zero Dep ${formatINR(plan.zero_dep)}`)
  parts.push(`GST ${formatINR(plan.gst)}`)
  return parts
}

export function QuoteTable({ quote }: { quote: Quote }) {
  return (
    <section
      className="mt-3 overflow-hidden rounded-xl border border-slate-200 bg-white"
      aria-label="Insurance quote"
    >
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-slate-100 bg-slate-50 px-4 py-2.5">
        <h3 className="text-sm font-semibold text-slate-900">
          {quote.vehicle}{' '}
          <span className="font-normal text-slate-500">
            · {quote.age_years} yr · {quote.engine_cc}cc
          </span>
        </h3>
        <p className="text-xs text-slate-600">
          IDV <strong className="text-slate-900">{formatINR(quote.idv)}</strong> · NCB{' '}
          <strong className="text-slate-900">{quote.ncb_percent}%</strong> · Zone {quote.zone}
        </p>
      </header>

      <ul className="divide-y divide-slate-100">
        {quote.plans.map((plan) => (
          <li
            key={plan.name}
            className={`flex items-start justify-between gap-4 px-4 py-3 ${plan.available ? '' : 'opacity-60'}`}
          >
            <div className="min-w-0">
              <p className="text-sm font-medium text-slate-900">{plan.name}</p>
              <p className="mt-0.5 text-xs text-slate-500">
                {plan.available ? breakdown(plan).join(' · ') : plan.note}
              </p>
            </div>
            <p className="shrink-0 text-right">
              <span className="block text-base font-semibold tabular-nums text-slate-900">
                {plan.available ? formatINR(plan.total) : 'N/A'}
              </span>
              {plan.available && <span className="text-[11px] text-slate-500">per year</span>}
            </p>
          </li>
        ))}
      </ul>

      {quote.notes.length > 0 && (
        <footer className="border-t border-slate-100 px-4 py-2 text-xs text-slate-500">
          {quote.notes.join(' ')}
        </footer>
      )}
    </section>
  )
}
