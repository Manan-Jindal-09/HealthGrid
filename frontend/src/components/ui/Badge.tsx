import type { LucideIcon } from 'lucide-react'

export type BadgeTone = 'neutral' | 'info' | 'success' | 'warning' | 'danger'

const TONES: Record<BadgeTone, string> = {
  neutral: 'bg-slate-100 text-slate-700 ring-slate-500/20',
  info: 'bg-brand-50 text-brand-800 ring-brand-600/20',
  success: 'bg-emerald-50 text-emerald-800 ring-emerald-600/20',
  warning: 'bg-amber-50 text-amber-900 ring-amber-600/25',
  danger: 'bg-red-50 text-red-800 ring-red-600/20',
}

interface BadgeProps {
  tone: BadgeTone
  label: string
  icon?: LucideIcon
  /** Spoken context for screen readers, e.g. "Data freshness". */
  context?: string
  title?: string
}

/** Pill with icon + text, so meaning never depends on colour alone. */
export function Badge({ tone, label, icon: Icon, context, title }: BadgeProps) {
  return (
    <span
      title={title}
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset ${TONES[tone]}`}
    >
      {Icon && <Icon className="size-3.5" aria-hidden="true" />}
      {context && <span className="sr-only">{context}: </span>}
      {label}
    </span>
  )
}
