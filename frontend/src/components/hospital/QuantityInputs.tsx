import { TextField } from '../form/TextField'
import type { QuantityCheck, QuantityField, QuantityValues } from './resourceForm'

const FIELDS: { field: QuantityField; label: string; hint?: string }[] = [
  { field: 'total_quantity', label: 'Total' },
  { field: 'occupied_quantity', label: 'Occupied / in use' },
  { field: 'reserved_quantity', label: 'Reserved', hint: 'Held for incoming patients' },
  { field: 'out_of_service_quantity', label: 'Out of service', hint: 'Maintenance or broken' },
]

/** The four quantity inputs plus the live, server-identical availability result. */
export function QuantityInputs({
  values,
  check,
  unit,
  onChange,
}: {
  values: QuantityValues
  check: QuantityCheck
  unit: string
  onChange: (field: QuantityField, value: string) => void
}) {
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3">
        {FIELDS.map(({ field, label, hint }) => (
          <TextField
            key={field}
            label={label}
            inputMode="numeric"
            value={values[field]}
            onChange={(event) => onChange(field, event.target.value)}
            error={check.errors[field]}
            hint={hint}
          />
        ))}
      </div>
      <div
        role="status"
        aria-live="polite"
        className={`rounded-xl border px-4 py-3 text-sm ${
          check.allocationError ? 'border-red-200 bg-red-50 text-red-900' : 'border-brand-100 bg-brand-50 text-brand-900'
        }`}
      >
        {check.allocationError ? (
          check.allocationError
        ) : check.available === null ? (
          'Enter valid numbers to see the availability.'
        ) : (
          <>
            Available (calculated): <strong className="text-base">{check.available}</strong> {unit}
          </>
        )}
      </div>
    </div>
  )
}
