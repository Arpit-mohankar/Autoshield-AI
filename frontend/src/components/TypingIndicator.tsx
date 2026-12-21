import { useEffect, useState } from 'react'
import { ShieldIcon } from './Icons'

const STEPS = ['Understanding your request', 'Routing to a specialist', 'Working on it']

export function TypingIndicator({ withImage }: { withImage?: boolean }) {
  const steps = withImage
    ? ['Checking your policy', 'Analysing the damage photo', 'Calculating the payout']
    : STEPS
  const [step, setStep] = useState(0)

  useEffect(() => {
    const id = setInterval(() => setStep((s) => Math.min(s + 1, steps.length - 1)), 2500)
    return () => clearInterval(id)
  }, [steps.length])

  return (
    <div className="flex gap-3" role="status" aria-label="AutoShield is thinking">
      <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-950 text-white">
        <ShieldIcon className="h-4 w-4" />
      </div>
      <div className="flex items-center gap-3 rounded-2xl rounded-tl-md bg-white px-4 py-3 shadow-sm ring-1 ring-slate-200/70">
        <span className="flex gap-1">
          {[0, 1, 2].map((i) => (
            <span
              key={i}
              className="h-1.5 w-1.5 animate-bounce rounded-full bg-indigo-400"
              style={{ animationDelay: `${i * 150}ms` }}
            />
          ))}
        </span>
        <span className="text-xs text-slate-500">{steps[step]}…</span>
      </div>
    </div>
  )
}
