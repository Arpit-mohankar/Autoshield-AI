import type { AgentName } from '../types'

export interface AgentMeta {
  label: string
  short: string
  dot: string // Tailwind classes
  chip: string
}

export const AGENTS: Record<AgentName, AgentMeta> = {
  quote_agent: {
    label: 'Quote Agent',
    short: 'Quote',
    dot: 'bg-emerald-500',
    chip: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  },
  claims_agent: {
    label: 'Claims Agent',
    short: 'Claims',
    dot: 'bg-amber-500',
    chip: 'bg-amber-50 text-amber-800 ring-amber-200',
  },
  policy_qa_agent: {
    label: 'Policy Q&A Agent',
    short: 'Policy Q&A',
    dot: 'bg-sky-500',
    chip: 'bg-sky-50 text-sky-700 ring-sky-200',
  },
}

export const TOOL_LABELS: Record<string, string> = {
  vehicle_lookup: 'Vehicle lookup',
  location_zone: 'Location zone',
  calculate_premium: 'Premium calculator',
  third_party_premium: 'Third-party premium',
  verify_policy: 'Verify policy',
  analyze_damage_image: 'Vision damage analysis',
  estimate_payout: 'Payout calculator',
  file_claim: 'File claim',
  policy_kb_search: 'Knowledge base search',
}
