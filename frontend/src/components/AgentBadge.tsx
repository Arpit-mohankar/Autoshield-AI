import { AGENTS } from '../lib/agents'
import type { AgentName } from '../types'

interface Props {
  agent: AgentName | null
  loading?: boolean
}

export function AgentBadge({ agent, loading }: Props) {
  const meta = agent ? AGENTS[agent] : null
  const label = loading ? 'Routing…' : (meta?.label ?? 'Supervisor ready')
  const dot = loading ? 'bg-violet-400 animate-pulse' : (meta?.dot ?? 'bg-emerald-400')
  return (
    <span
      className="inline-flex items-center gap-2 whitespace-nowrap rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-white ring-1 ring-white/20"
      aria-live="polite"
    >
      <span className={`h-2 w-2 rounded-full ${dot}`} />
      {label}
    </span>
  )
}
