import type { ChatResponse, FeedbackScore, ResetResponse } from '../types'

// Same origin by default: the Vite dev server proxies /api, Nginx does it in production.
const API_BASE = import.meta.env.VITE_API_BASE ?? ''

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null

  constructor(status: number, code: string, message: string, requestId: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, init)
  } catch {
    throw new ApiError(
      0,
      'network_error',
      "Can't reach AutoShield right now. Check your connection.",
    )
  }

  const body = await response.json().catch(() => null)
  if (!response.ok) {
    const err = body?.error
    throw new ApiError(
      response.status,
      err?.code ?? 'http_error',
      err?.message ?? `Request failed (${response.status})`,
      err?.request_id ?? response.headers.get('X-Request-ID'),
    )
  }
  return body as T
}

export function sendChat(params: {
  message: string
  threadId: string | null
  image?: File | null
}): Promise<ChatResponse> {
  const form = new FormData()
  form.append('message', params.message)
  if (params.threadId) form.append('thread_id', params.threadId)
  if (params.image) form.append('image', params.image)
  return request<ChatResponse>('/api/chat', { method: 'POST', body: form })
}

export async function sendFeedback(runId: string, score: FeedbackScore): Promise<void> {
  await request<null>('/api/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ run_id: runId, score }),
  })
}

export function resetChat(threadId: string): Promise<ResetResponse> {
  return request<ResetResponse>('/api/reset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ thread_id: threadId }),
  })
}
