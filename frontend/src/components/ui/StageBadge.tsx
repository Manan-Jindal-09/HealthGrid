interface StageBadgeProps {
  stage: number
}

/** Marks a feature that is planned but not built yet. */
export function StageBadge({ stage }: StageBadgeProps) {
  return (
    <span className="inline-flex items-center rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-600 ring-1 ring-slate-500/15 ring-inset">
      Planned · Stage {stage}
    </span>
  )
}
