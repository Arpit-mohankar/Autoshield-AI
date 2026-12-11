import { useEffect } from 'react'
import { AlertIcon, XIcon } from './Icons'

interface Props {
  message: string
  detail?: string | null
  onClose: () => void
  autoHideMs?: number
}

export function Toast({ message, detail, onClose, autoHideMs = 8000 }: Props) {
  useEffect(() => {
    const id = setTimeout(onClose, autoHideMs)
    return () => clearTimeout(id)
  }, [message, onClose, autoHideMs])

  return (
    <div
      role="alert"
      className="mb-2 flex items-start gap-3 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800 ring-1 ring-rose-200"
    >
      <AlertIcon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="flex-1">
        <p>{message}</p>
        {detail && <p className="mt-0.5 font-mono text-[11px] text-rose-500">{detail}</p>}
      </div>
      <button onClick={onClose} aria-label="Dismiss" className="rounded p-0.5 hover:bg-rose-100">
        <XIcon className="h-4 w-4" />
      </button>
    </div>
  )
}
