import { Check } from 'lucide-react'
import { ASSIGNMENT_STATUS_LABELS, TRIP_STEPS, type AssignmentStatus } from '../../types/ambulance'

/** Stepper of the trip. Rejected/cancelled trips show where they stopped. */
export function TripProgress({ status }: { status: AssignmentStatus }) {
  const closedEarly = status === 'rejected' || status === 'cancelled'
  const current = closedEarly ? -1 : TRIP_STEPS.indexOf(status)
  return (
    <ol className="grid gap-2 sm:grid-cols-4" aria-label="Trip progress">
      {TRIP_STEPS.map((step, index) => {
        const done = index < current || (index === current && step === 'completed')
        const active = index === current && step !== 'completed'
        return (
          <li
            key={step}
            aria-current={active ? 'step' : undefined}
            className={`flex items-start gap-2 rounded-lg border px-2.5 py-2 text-xs ${
              active
                ? 'border-brand-300 bg-brand-50 font-semibold text-brand-900'
                : done
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                  : 'border-slate-200 bg-white text-slate-500'
            }`}
          >
            <span
              className={`mt-0.5 flex size-4 shrink-0 items-center justify-center rounded-full text-[10px] ${
                done ? 'bg-emerald-600 text-white' : active ? 'bg-brand-600 text-white' : 'bg-slate-200 text-slate-600'
              }`}
              aria-hidden="true"
            >
              {done ? <Check className="size-3" /> : index + 1}
            </span>
            <span>
              {ASSIGNMENT_STATUS_LABELS[step]}
              {done && <span className="sr-only"> (done)</span>}
              {active && <span className="sr-only"> (current step)</span>}
            </span>
          </li>
        )
      })}
    </ol>
  )
}
