import { TOOL_LABELS } from '../lib/agents'
import { WrenchIcon } from './Icons'

export function ToolChips({ tools }: { tools: string[] }) {
  if (!tools.length) return null
  return (
    <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Tools used">
      {tools.map((tool, i) => (
        <li
          key={`${tool}-${i}`}
          className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600"
          title={TOOL_LABELS[tool] ?? tool}
        >
          <WrenchIcon className="h-3 w-3" />
          {tool}
        </li>
      ))}
    </ul>
  )
}
