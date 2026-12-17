import { LATEST_COMPLETED_STAGE } from '../../config'

interface StageBadgeProps {
  stage: number
}

/** "Available" for delivered stages, "Planned · Stage N" for features not built yet. */
export function StageBadge({ stage }: StageBadgeProps) {
  if (stage <= LATEST_COMPLETED_STAGE) {
    return (
      <span className="inline-flex items-center rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-emerald-600/20 ring-inset">
        Available
      </span>
    )
  }
  return (
    <span className="inline-flex items-center rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600 ring-1 ring-slate-500/15 ring-inset">
      Planned · Stage {stage}
    </span>
  )
}
