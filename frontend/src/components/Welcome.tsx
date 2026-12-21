import { ShieldIcon } from './Icons'

const CAPABILITIES = [
  { title: 'Get a quote', text: 'Three plans with IDV, NCB and GST worked out for your car.' },
  {
    title: 'File a claim',
    text: 'Upload a damage photo; AI assesses it and estimates the payout.',
  },
  { title: 'Policy questions', text: 'NCB, IDV, add-ons, exclusions: answered from IRDAI rules.' },
]

export function Welcome() {
  return (
    <div className="mx-auto max-w-xl py-10 text-center">
      <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-indigo-950 text-white shadow-lg">
        <ShieldIcon className="h-7 w-7" />
      </div>
      <h2 className="mt-4 text-xl font-semibold text-slate-900">Hi, I'm AutoShield AI</h2>
      <p className="mt-1 text-sm text-slate-600">
        Your car insurance assistant. A supervisor routes each message to the right specialist.
      </p>
      <ul className="mt-6 grid gap-3 text-left sm:grid-cols-3">
        {CAPABILITIES.map((c) => (
          <li key={c.title} className="rounded-xl bg-white p-3 shadow-sm ring-1 ring-slate-200/70">
            <p className="text-sm font-medium text-slate-900">{c.title}</p>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">{c.text}</p>
          </li>
        ))}
      </ul>
    </div>
  )
}
