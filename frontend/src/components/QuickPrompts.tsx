const QUICK_PROMPTS = [
  'Get me a quote for a 2-year-old Maruti Swift with 1 year NCB',
  'What is NCB and how does it work?',
  'Is flood damage covered?',
  'I had an accident and want to file a claim',
]

interface Props {
  disabled: boolean
  onPick: (prompt: string) => void
}

export function QuickPrompts({ disabled, onPick }: Props) {
  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {QUICK_PROMPTS.map((prompt) => (
        <button
          key={prompt}
          type="button"
          disabled={disabled}
          onClick={() => onPick(prompt)}
          className="rounded-full bg-white px-3 py-1 text-xs text-slate-600 ring-1 ring-slate-200 hover:bg-indigo-50 hover:text-indigo-700 hover:ring-indigo-200 disabled:opacity-50"
        >
          {prompt}
        </button>
      ))}
    </div>
  )
}
