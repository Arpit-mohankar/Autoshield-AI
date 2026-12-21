import { formatINR } from '../lib/format'
import type { Claim, DamagedPart } from '../types'

const SEVERITY: Record<DamagedPart['severity'], string> = {
  minor: 'bg-emerald-50 text-emerald-700',
  moderate: 'bg-amber-50 text-amber-800',
  severe: 'bg-rose-50 text-rose-700',
}

const STATUS: Record<Claim['status'], { label: string; className: string }> = {
  submitted: { label: 'Submitted', className: 'bg-indigo-50 text-indigo-700' },
  pending_surveyor: { label: 'Surveyor visit needed', className: 'bg-amber-50 text-amber-800' },
}

export function ClaimCard({ claim }: { claim: Claim }) {
  const { payout, damage } = claim
  const status = STATUS[claim.status] ?? STATUS.submitted
  const rows: [string, string][] = [
    ['Repair estimate', formatINR(payout.repair_estimate)],
    [
      payout.zero_dep ? 'Depreciation (Zero Dep cover)' : 'Depreciation on parts',
      `−${formatINR(payout.total_depreciation)}`,
    ],
    ['Compulsory deductible', `−${formatINR(payout.deductible)}`],
  ]

  return (
    <section
      className="mt-3 overflow-hidden rounded-xl border border-slate-200 bg-white"
      aria-label="Claim summary"
    >
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-4 py-2.5">
        <div>
          <p className="text-[11px] uppercase tracking-wide text-slate-500">Claim ID</p>
          <p className="font-mono text-sm font-semibold text-slate-900">{claim.claim_id}</p>
        </div>
        <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${status.className}`}>
          {status.label}
        </span>
      </header>

      <div className="px-4 py-3">
        <p className="text-xs text-slate-600">{damage.summary}</p>
        <table className="mt-2 w-full text-sm">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-wide text-slate-500">
              <th className="py-1 pr-2 font-medium">Part</th>
              <th className="py-1 pr-2 font-medium">Severity</th>
              <th className="hidden py-1 pr-2 font-medium sm:table-cell">Action</th>
              <th className="py-1 text-right font-medium">Estimate</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {damage.damaged_parts.map((p) => (
              <tr key={p.part}>
                <td className="py-1.5 pr-2 text-slate-900">{p.part}</td>
                <td className="py-1.5 pr-2">
                  <span
                    className={`rounded px-1.5 py-0.5 text-xs capitalize ${SEVERITY[p.severity]}`}
                  >
                    {p.severity}
                  </span>
                </td>
                <td className="hidden py-1.5 pr-2 capitalize text-slate-600 sm:table-cell">
                  {p.action}
                </td>
                <td className="py-1.5 text-right tabular-nums text-slate-900">
                  {formatINR(p.estimated_cost_inr)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <dl className="border-t border-slate-100 px-4 py-3 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex justify-between py-0.5 text-slate-600">
            <dt>{label}</dt>
            <dd className="tabular-nums">{value}</dd>
          </div>
        ))}
        <div className="mt-1.5 flex justify-between border-t border-dashed border-slate-200 pt-2 font-semibold text-slate-900">
          <dt>Estimated payout</dt>
          <dd className="tabular-nums text-emerald-700">{formatINR(payout.payout)}</dd>
        </div>
      </dl>

      <footer className="border-t border-slate-100 bg-slate-50 px-4 py-2 text-xs text-slate-500">
        {payout.total_loss
          ? 'Possible total loss: a claims officer will review this claim. '
          : payout.needs_surveyor
            ? 'A licensed surveyor will contact you to inspect the car. '
            : ''}
        Estimate only; the final amount depends on inspection.
      </footer>
    </section>
  )
}
