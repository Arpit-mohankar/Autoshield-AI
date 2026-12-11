import type { FeedbackScore } from '../types'
import { ThumbDownIcon, ThumbUpIcon } from './Icons'

interface Props {
  value: FeedbackScore | undefined
  onRate: (score: FeedbackScore) => void
}

const OPTIONS = [
  { score: 1, label: 'Helpful', Icon: ThumbUpIcon, active: 'text-emerald-600 bg-emerald-50' },
  { score: 0, label: 'Not helpful', Icon: ThumbDownIcon, active: 'text-rose-600 bg-rose-50' },
] as const

/** Thumbs up/down on an answer; stored as LangSmith feedback on the turn's trace. */
export function FeedbackButtons({ value, onRate }: Props) {
  const rated = value !== undefined
  return (
    <div className="mt-1.5 flex items-center gap-1 text-slate-400">
      {OPTIONS.map(({ score, label, Icon, active }) => (
        <button
          key={score}
          type="button"
          aria-label={label}
          aria-pressed={value === score}
          disabled={rated}
          onClick={() => onRate(score)}
          className={`rounded-md p-1.5 transition-colors ${
            value === score ? active : 'hover:bg-slate-100 hover:text-slate-600'
          } disabled:cursor-default ${rated && value !== score ? 'opacity-40' : ''}`}
        >
          <Icon className="h-4 w-4" />
        </button>
      ))}
      {rated && <span className="text-xs text-slate-500">Thanks for the feedback</span>}
    </div>
  )
}
