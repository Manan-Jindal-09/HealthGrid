import { CircleCheck, CircleX, LoaderCircle, TriangleAlert } from 'lucide-react'

export type StatusTone = 'success' | 'danger' | 'warning' | 'pending'

const TONES: Record<StatusTone, { classes: string; Icon: typeof CircleCheck }> = {
  success: { classes: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20', Icon: CircleCheck },
  danger: { classes: 'bg-red-50 text-red-700 ring-red-600/20', Icon: CircleX },
  warning: { classes: 'bg-amber-50 text-amber-800 ring-amber-600/20', Icon: TriangleAlert },
  pending: { classes: 'bg-slate-100 text-slate-600 ring-slate-500/20', Icon: LoaderCircle },
}

interface StatusBadgeProps {
  tone: StatusTone
  label: string
}

/** Colour + icon + text, so status never relies on colour alone. */
export function StatusBadge({ tone, label }: StatusBadgeProps) {
  const { classes, Icon } = TONES[tone]
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset ${classes}`}
    >
      <Icon
        className={`size-3.5 ${tone === 'pending' ? 'animate-spin' : ''}`}
        aria-hidden="true"
      />
      {label}
    </span>
  )
}
