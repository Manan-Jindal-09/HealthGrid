import { PhoneCall } from 'lucide-react'
import { EMERGENCY_NOTICE } from '../../types/emergency'

/** Shown wherever a patient may create or wait on a request. */
export function EmergencyNotice({ compact = false }: { compact?: boolean }) {
  return (
    <div
      role="note"
      className={`flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 text-red-900 ${
        compact ? 'p-3 text-xs' : 'p-4 text-sm'
      }`}
    >
      <PhoneCall className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <p>
        <strong className="font-semibold">Emergency notice: </strong>
        {EMERGENCY_NOTICE}
      </p>
    </div>
  )
}
