import type { ChatResponse, Claim, Quote } from '../types'

// Real shapes returned by the backend (2-year-old Swift, 1 year NCB).
export const swiftQuote: Quote = {
  vehicle: 'Maruti Suzuki Swift',
  engine_cc: 1197,
  age_years: 2,
  ex_showroom_price: 650000,
  idv: 520000,
  idv_depreciation_percent: 20,
  ncb_percent: 20,
  zone: 'B',
  notes: [],
  plans: [
    {
      name: 'Third Party Only',
      idv: 0,
      own_damage: 0,
      ncb_discount: 0,
      third_party: 3416,
      zero_dep: 0,
      gst: 614,
      total: 4030,
      available: true,
      note: 'Mandatory by law',
    },
    {
      name: 'Comprehensive',
      idv: 520000,
      own_damage: 15600,
      ncb_discount: 3120,
      third_party: 3416,
      zero_dep: 0,
      gst: 2861,
      total: 18757,
      available: true,
      note: null,
    },
    {
      name: 'Comprehensive + Zero Depreciation',
      idv: 520000,
      own_damage: 15600,
      ncb_discount: 3120,
      third_party: 3416,
      zero_dep: 1872,
      gst: 3198,
      total: 20966,
      available: true,
      note: null,
    },
  ],
}

export const swiftClaim: Claim = {
  claim_id: 'CLM-2026-000003',
  status: 'pending_surveyor',
  policy_number: 'POL-2026-12345',
  damage: {
    is_vehicle_damage_photo: true,
    vehicle_description: 'Maruti Suzuki Swift',
    overall_severity: 'severe',
    possible_total_loss: false,
    summary: 'Front-end collision damage.',
    confidence: 0.85,
    damaged_parts: [
      {
        part: 'Front bumper',
        severity: 'severe',
        action: 'replace',
        material: 'plastic',
        estimated_cost_inr: 12000,
      },
      {
        part: 'Hood',
        severity: 'severe',
        action: 'replace',
        material: 'metal',
        estimated_cost_inr: 45000,
      },
    ],
  },
  payout: {
    repair_estimate: 57000,
    total_depreciation: 10500,
    deductible: 1000,
    payout: 45500,
    idv: 520000,
    zero_dep: false,
    total_loss: false,
    needs_surveyor: true,
    lines: [],
    notes: [],
    policy_number: 'POL-2026-12345',
  },
}

export function chatResponse(overrides: Partial<ChatResponse> = {}): ChatResponse {
  return {
    thread_id: 'thread-abc12345',
    reply: 'Hello!',
    agent: 'policy_qa_agent',
    intent: 'policy_qa',
    tools_used: [],
    quote: null,
    claim: null,
    usage: { input_tokens: 0, output_tokens: 0, total_tokens: 0 },
    run_id: null,
    request_id: 'req123456',
    ...overrides,
  }
}
