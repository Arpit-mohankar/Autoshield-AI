import { AGENTS } from '../lib/agents'
import type { ChatMessage, FeedbackScore } from '../types'
import { ClaimCard } from './ClaimCard'
import { FeedbackButtons } from './FeedbackButtons'
import { ShieldIcon } from './Icons'
import { Markdown } from './Markdown'
import { QuoteTable } from './QuoteTable'
import { ToolChips } from './ToolChips'

interface Props {
  message: ChatMessage
  onRate?: (messageId: string, score: FeedbackScore) => void
}

export function MessageBubble({ message, onRate }: Props) {
  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-indigo-600 px-4 py-2.5 text-sm text-white shadow-sm">
          {message.imageUrl && (
            <img
              src={message.imageUrl}
              alt="Uploaded damage photo"
              className="mb-2 max-h-56 rounded-lg object-cover"
            />
          )}
          {!message.imageUrl && message.hadImage && (
            <p className="mb-1 text-xs text-indigo-200">📎 Photo attached</p>
          )}
          {message.content && <p className="whitespace-pre-wrap">{message.content}</p>}
        </div>
      </div>
    )
  }

  const agent = message.agent ? AGENTS[message.agent] : null
  const hasCard = Boolean(message.quote || message.claim)
  return (
    <div className="flex gap-3">
      <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-indigo-950 text-white">
        <ShieldIcon className="h-4 w-4" />
      </div>
      <div className="min-w-0 max-w-[90%] flex-1">
        {agent && (
          <span
            className={`mb-1 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${agent.chip}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${agent.dot}`} />
            {agent.label}
          </span>
        )}
        <div className="rounded-2xl rounded-tl-md bg-white px-4 py-3 text-sm text-slate-800 shadow-sm ring-1 ring-slate-200/70">
          <Markdown hideTables={hasCard}>{message.content}</Markdown>
          {message.quote && <QuoteTable quote={message.quote} />}
          {message.claim && <ClaimCard claim={message.claim} />}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <ToolChips tools={message.toolsUsed ?? []} />
          {message.runId && onRate && (
            <FeedbackButtons value={message.feedback} onRate={(s) => onRate(message.id, s)} />
          )}
        </div>
      </div>
    </div>
  )
}
