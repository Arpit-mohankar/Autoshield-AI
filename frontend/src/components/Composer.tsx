import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { ACCEPTED_IMAGE_TYPES, validateImage } from '../lib/format'
import { PaperclipIcon, SendIcon, XIcon } from './Icons'

interface Props {
  disabled: boolean
  onSend: (text: string, image: File | null) => void
  onInvalidFile: (message: string) => void
}

export function Composer({ disabled, onSend, onInvalidFile }: Props) {
  const [text, setText] = useState('')
  const [attachment, setAttachment] = useState<{ file: File; previewUrl: string } | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const textarea = useRef<HTMLTextAreaElement>(null)
  const image = attachment?.file ?? null

  const clearAttachment = () => {
    if (attachment) URL.revokeObjectURL(attachment.previewUrl)
    setAttachment(null)
  }

  // Grow the textarea with its content, up to a limit.
  useEffect(() => {
    const el = textarea.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`
  }, [text])

  const pickFile = (file: File | undefined) => {
    if (!file) return
    const problem = validateImage(file)
    if (problem) {
      onInvalidFile(problem)
    } else {
      clearAttachment()
      setAttachment({ file, previewUrl: URL.createObjectURL(file) })
    }
    if (fileInput.current) fileInput.current.value = ''
  }

  const submit = (e?: { preventDefault: () => void }) => {
    e?.preventDefault()
    if (disabled || (!text.trim() && !image)) return
    onSend(text, image)
    setText('')
    clearAttachment()
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
  }

  return (
    <form onSubmit={submit} className="rounded-2xl bg-white p-2 shadow-sm ring-1 ring-slate-200">
      {attachment && (
        <div className="mb-2 flex items-center gap-3 rounded-xl bg-slate-50 p-2">
          <img
            src={attachment.previewUrl}
            alt="Selected damage photo"
            className="h-12 w-12 rounded-lg object-cover"
          />
          <span className="min-w-0 flex-1 truncate text-xs text-slate-600">
            {attachment.file.name}
          </span>
          <button
            type="button"
            onClick={clearAttachment}
            className="rounded-full p-1 text-slate-500 hover:bg-slate-200"
            aria-label="Remove photo"
          >
            <XIcon className="h-4 w-4" />
          </button>
        </div>
      )}
      <div className="flex items-end gap-2">
        <button
          type="button"
          onClick={() => fileInput.current?.click()}
          className="rounded-xl p-2.5 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
          aria-label="Attach damage photo"
          title="Attach a damage photo (JPEG, PNG or WebP, up to 5 MB)"
        >
          <PaperclipIcon className="h-5 w-5" />
        </button>
        <input
          ref={fileInput}
          type="file"
          accept={ACCEPTED_IMAGE_TYPES.join(',')}
          className="hidden"
          data-testid="file-input"
          onChange={(e) => pickFile(e.target.files?.[0])}
        />
        <textarea
          ref={textarea}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          maxLength={2000}
          placeholder={image ? 'Policy number and what happened…' : 'Message AutoShield…'}
          className="max-h-40 min-h-[42px] flex-1 resize-none bg-transparent px-1 py-2.5 text-sm text-slate-900 outline-none placeholder:text-slate-400"
          aria-label="Message"
        />
        <button
          type="submit"
          disabled={disabled || (!text.trim() && !image)}
          className="flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          Send
          <SendIcon className="h-4 w-4" />
        </button>
      </div>
    </form>
  )
}
