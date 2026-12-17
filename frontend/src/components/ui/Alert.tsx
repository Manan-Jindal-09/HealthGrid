import { CircleAlert, CircleCheck, Info, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'

type Tone = 'error' | 'success' | 'info' | 'warning'

const TONES: Record<Tone, { box: string; icon: ReactNode }> = {
  error: {
    box: 'border-red-200 bg-red-50 text-red-900',
    icon: <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />,
  },
  success: {
    box: 'border-emerald-200 bg-emerald-50 text-emerald-900',
    icon: <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />,
  },
  info: {
    box: 'border-brand-200 bg-brand-50 text-brand-900',
    icon: <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />,
  },
  warning: {
    box: 'border-amber-200 bg-amber-50 text-amber-900',
    icon: <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />,
  },
}

interface AlertProps {
  tone: Tone
  title?: string
  children?: ReactNode
  className?: string
}

/** Inline message. Errors use role="alert" so screen readers announce them at once. */
export function Alert({ tone, title, children, className = '' }: AlertProps) {
  const { box, icon } = TONES[tone]
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-3 rounded-xl border p-3.5 text-sm ${box} ${className}`}
    >
      {icon}
      <div className="min-w-0 space-y-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div>{children}</div>}
      </div>
    </div>
  )
}
