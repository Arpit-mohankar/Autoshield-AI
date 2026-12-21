import { useCallback, useState } from 'react'
import { AgentBadge } from './components/AgentBadge'
import { ChatWindow } from './components/ChatWindow'
import { Composer } from './components/Composer'
import { RefreshIcon, ShieldIcon } from './components/Icons'
import { QuickPrompts } from './components/QuickPrompts'
import { Toast } from './components/Toast'
import { useChat } from './hooks/useChat'

export default function App() {
  const { messages, loading, error, activeAgent, send, reset, rate, dismissError } = useChat()
  const [fileError, setFileError] = useState<string | null>(null)
  const closeToast = useCallback(() => {
    dismissError()
    setFileError(null)
  }, [dismissError])

  const toastMessage = fileError ?? error?.message
  const toastDetail = error?.requestId ? `Reference: ${error.requestId}` : null

  return (
    <div className="flex h-dvh flex-col bg-slate-50">
      <header className="bg-indigo-950 text-white shadow">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-500/30 ring-1 ring-white/20">
              <ShieldIcon className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold leading-tight">AutoShield AI</h1>
              <p className="hidden text-xs text-indigo-200 sm:block">
                Multi-agent car insurance assistant
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <AgentBadge agent={activeAgent} loading={loading} />
            <button
              onClick={reset}
              aria-label="New chat"
              title="New chat"
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ring-1 ring-white/30 hover:bg-white/10 disabled:opacity-50"
            >
              <RefreshIcon className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">New chat</span>
            </button>
          </div>
        </div>
      </header>

      <ChatWindow messages={messages} loading={loading} onRate={rate} />

      <footer className="border-t border-slate-200 bg-slate-50/90 backdrop-blur">
        <div className="mx-auto max-w-3xl px-4 pb-4 pt-3">
          {toastMessage && (
            <Toast
              message={toastMessage}
              detail={fileError ? null : toastDetail}
              onClose={closeToast}
            />
          )}
          <Composer disabled={loading} onSend={send} onInvalidFile={setFileError} />
          {messages.length === 0 && <QuickPrompts disabled={loading} onPick={(p) => send(p)} />}
          <p className="mt-2 text-center text-[11px] text-slate-400">
            Demo project: AutoShield is fictional. Quotes and payouts are estimates.
          </p>
        </div>
      </footer>
    </div>
  )
}
