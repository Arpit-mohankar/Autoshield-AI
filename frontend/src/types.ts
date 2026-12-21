// Mirrors the backend response models (backend/app/api/schemas.py and the tool outputs).

export type AgentName = 'quote_agent' | 'claims_agent' | 'policy_qa_agent'
export type Intent = 'quote' | 'claims' | 'policy_qa'

export interface Plan {
  name: string
  idv: number
  own_damage: number
  ncb_discount: number
  third_party: number
  zero_dep: number
  gst: number
  total: number
  available: boolean
  note: string | null
}

export interface Quote {
  vehicle: string
  engine_cc: number
  age_years: number
  ex_showroom_price: number
  idv: number
  idv_depreciation_percent: number
  ncb_percent: number
  zone: 'A' | 'B'
  plans: Plan[]
  notes: string[]
}

export interface DamagedPart {
  part: string
  severity: 'minor' | 'moderate' | 'severe'
  action: 'repair' | 'replace'
  material: string
  estimated_cost_inr: number
}

export interface Damage {
  is_vehicle_damage_photo: boolean
  vehicle_description: string
  damaged_parts: DamagedPart[]
  overall_severity: 'none' | 'minor' | 'moderate' | 'severe'
  possible_total_loss: boolean
  summary: string
  confidence: number
}

export interface PayoutLine {
  part: string
  action: string
  material: string
  estimated_cost: number
  depreciation_percent: number
  depreciation: number
  approved: number
}

export interface Payout {
  repair_estimate: number
  total_depreciation: number
  deductible: number
  payout: number
  idv: number
  zero_dep: boolean
  total_loss: boolean
  needs_surveyor: boolean
  lines: PayoutLine[]
  notes: string[]
  policy_number: string
}

export interface Claim {
  claim_id: string
  status: 'submitted' | 'pending_surveyor'
  policy_number: string
  damage: Damage
  payout: Payout
}

export interface ChatResponse {
  thread_id: string
  reply: string
  agent: AgentName | null
  intent: Intent | null
  tools_used: string[]
  quote: Quote | null
  claim: Claim | null
  usage: { input_tokens: number; output_tokens: number; total_tokens: number }
  run_id: string | null // LangSmith trace id, used for feedback; null when tracing is off
  request_id: string | null
}

export type FeedbackScore = 0 | 1 // 1 = helpful, 0 = not helpful

export interface ResetResponse {
  cleared_thread_id: string
  thread_id: string
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  imageUrl?: string // object URL for the user's photo (not persisted across reloads)
  hadImage?: boolean
  agent?: AgentName | null
  toolsUsed?: string[]
  quote?: Quote | null
  claim?: Claim | null
  runId?: string | null
  feedback?: FeedbackScore
}
