import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, resetChat, sendChat, sendFeedback } from '../api/client'
import type { AgentName, ChatMessage, FeedbackScore } from '../types'

const THREAD_KEY = 'autoshield.thread_id'
const MESSAGES_KEY = 'autoshield.messages'

function loadMessages(): ChatMessage[] {
  try {
    const raw = localStorage.getItem(MESSAGES_KEY)
    return raw ? (JSON.parse(raw) as ChatMessage[]) : []
  } catch {
    return []
  }
}

function saveMessages(messages: ChatMessage[]) {
  // Object URLs die with the page, so persist only the fact that a photo was attached.
  const persistable = messages.map(({ imageUrl, ...m }) => ({
    ...m,
    hadImage: m.hadImage || !!imageUrl,
  }))
  localStorage.setItem(MESSAGES_KEY, JSON.stringify(persistable))
}

// Not crypto.randomUUID(): browsers expose it only on HTTPS and localhost, so on a plain
// http://<ip> deployment it is undefined and the page went blank after the first reply.
// The ids only need to be unique within this browser's saved chat.
let idSeq = 0
const newId = () => `${Date.now().toString(36)}-${(idSeq++).toString(36)}`

export interface UseChat {
  messages: ChatMessage[]
  loading: boolean
  error: ApiError | null
  activeAgent: AgentName | null
  send: (text: string, image?: File | null) => Promise<void>
  reset: () => Promise<void>
  rate: (messageId: string, score: FeedbackScore) => Promise<void>
  dismissError: () => void
}

export function useChat(): UseChat {
  const [messages, setMessages] = useState<ChatMessage[]>(loadMessages)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<ApiError | null>(null)
  const threadId = useRef<string | null>(localStorage.getItem(THREAD_KEY))

  useEffect(() => saveMessages(messages), [messages])

  const send = useCallback(
    async (text: string, image?: File | null) => {
      const message = text.trim()
      if ((!message && !image) || loading) return
      setError(null)
      setMessages((prev) => [
        ...prev,
        {
          id: newId(),
          role: 'user',
          content: message,
          imageUrl: image ? URL.createObjectURL(image) : undefined,
        },
      ])
      setLoading(true)
      try {
        const res = await sendChat({ message, threadId: threadId.current, image })
        threadId.current = res.thread_id
        localStorage.setItem(THREAD_KEY, res.thread_id)
        setMessages((prev) => [
          ...prev,
          {
            id: newId(),
            role: 'assistant',
            content: res.reply,
            agent: res.agent,
            toolsUsed: res.tools_used,
            quote: res.quote,
            claim: res.claim,
            runId: res.run_id,
          },
        ])
      } catch (e) {
        setError(e instanceof ApiError ? e : new ApiError(0, 'unknown', 'Something went wrong.'))
      } finally {
        setLoading(false)
      }
    },
    [loading],
  )

  const reset = useCallback(async () => {
    const old = threadId.current
    threadId.current = null
    localStorage.removeItem(THREAD_KEY)
    setMessages([])
    setError(null)
    if (old) {
      try {
        const res = await resetChat(old)
        threadId.current = res.thread_id
        localStorage.setItem(THREAD_KEY, res.thread_id)
      } catch {
        // Server-side cleanup is best effort; a new thread id is created on the next message.
      }
    }
  }, [])

  const rate = useCallback(
    async (messageId: string, score: FeedbackScore) => {
      const target = messages.find((m) => m.id === messageId)
      if (!target?.runId || target.feedback !== undefined) return
      const setFeedback = (feedback: FeedbackScore | undefined) =>
        setMessages((prev) => prev.map((m) => (m.id === messageId ? { ...m, feedback } : m)))
      setFeedback(score) // optimistic: the button shows the choice immediately
      try {
        await sendFeedback(target.runId, score)
      } catch (e) {
        setFeedback(undefined)
        setError(e instanceof ApiError ? e : new ApiError(0, 'unknown', 'Something went wrong.'))
      }
    },
    [messages],
  )

  const activeAgent = [...messages].reverse().find((m) => m.role === 'assistant')?.agent ?? null

  return {
    messages,
    loading,
    error,
    activeAgent,
    send,
    reset,
    rate,
    dismissError: () => setError(null),
  }
}
