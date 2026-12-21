import { useEffect, useRef } from 'react'
import type { ChatMessage, FeedbackScore } from '../types'
import { MessageBubble } from './MessageBubble'
import { TypingIndicator } from './TypingIndicator'
import { Welcome } from './Welcome'

interface Props {
  messages: ChatMessage[]
  loading: boolean
  onRate: (messageId: string, score: FeedbackScore) => void
}

export function ChatWindow({ messages, loading, onRate }: Props) {
  const bottom = useRef<HTMLDivElement>(null)
  const last = messages[messages.length - 1]

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' })
  }, [messages.length, loading])

  return (
    <div className="flex-1 overflow-y-auto" aria-live="polite">
      <div className="mx-auto flex max-w-3xl flex-col gap-5 px-4 py-6">
        {messages.length === 0 && !loading && <Welcome />}
        {messages.map((m) => (
          <MessageBubble key={m.id} message={m} onRate={onRate} />
        ))}
        {loading && <TypingIndicator withImage={Boolean(last?.imageUrl)} />}
        <div ref={bottom} />
      </div>
    </div>
  )
}
