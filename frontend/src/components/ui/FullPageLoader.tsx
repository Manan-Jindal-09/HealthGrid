import { LoaderCircle } from 'lucide-react'

/** Shown while the app checks whether a session can be restored. */
export function FullPageLoader({ label = 'Loading…' }: { label?: string }) {
  return (
    <div role="status" className="flex min-h-[40vh] items-center justify-center gap-3 text-slate-500">
      <LoaderCircle className="size-5 animate-spin text-brand-700" aria-hidden="true" />
      <span className="text-sm">{label}</span>
    </div>
  )
}
