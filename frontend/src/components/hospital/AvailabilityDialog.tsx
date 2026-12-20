import { useState, type FormEvent } from 'react'
import { toApiError } from '../../services/api'
import { updateAvailability } from '../../services/resources.service'
import { OPERATIONAL_LABELS, type OperationalStatus, type Resource } from '../../types/resource'
import { SelectField } from '../form/SelectField'
import { TextAreaField } from '../form/TextAreaField'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Modal } from '../ui/Modal'
import { QuantityInputs } from './QuantityInputs'
import { checkQuantities, quantitiesPayload, type QuantityField, type QuantityValues } from './resourceForm'

interface AvailabilityDialogProps {
  resource: Resource
  onSaved: (resource: Resource) => void
  onCancel: () => void
  /** Called when the resource changed in the meantime (409): reload the latest values. */
  onConflict: () => void
}

export function AvailabilityDialog({ resource, onSaved, onCancel, onConflict }: AvailabilityDialogProps) {
  const counted = resource.tracking_mode === 'count'
  const [values, setValues] = useState<QuantityValues>({
    total_quantity: String(resource.total_quantity),
    occupied_quantity: String(resource.occupied_quantity),
    reserved_quantity: String(resource.reserved_quantity),
    out_of_service_quantity: String(resource.out_of_service_quantity),
  })
  const [status, setStatus] = useState<OperationalStatus>(resource.operational_status ?? 'operational')
  const [reason, setReason] = useState('')
  const [reasonError, setReasonError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const [conflict, setConflict] = useState(false)
  const [saving, setSaving] = useState(false)
  const check = checkQuantities(values)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const reasonOk = reason.trim().length >= 3
    setReasonError(reasonOk ? undefined : 'Give a short reason (at least 3 characters).')
    if (!reasonOk || (counted && (check.available === null || Object.keys(check.errors).length > 0))) return
    setSaving(true)
    setError(null)
    try {
      const saved = await updateAvailability(resource.id, {
        version: resource.version,
        change_reason: reason.trim(),
        ...(counted ? quantitiesPayload(values) : { operational_status: status }),
      })
      onSaved(saved)
    } catch (caught) {
      const apiError = toApiError(caught)
      if (apiError.code === 'resource_version_conflict') setConflict(true)
      setError(apiError.message)
      setSaving(false)
    }
  }

  return (
    <Modal
      title={`Update availability: ${resource.resource_name}`}
      description="Saving also confirms the values are current: the freshness status becomes fresh."
      onClose={onCancel}
    >
      <form noValidate onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <Alert tone={conflict ? 'warning' : 'error'} title={conflict ? 'Someone else updated this resource' : undefined}>
            <p>{error}</p>
            {conflict && (
              <Button variant="secondary" className="mt-2" onClick={onConflict}>
                Load the latest values
              </Button>
            )}
          </Alert>
        )}
        {counted ? (
          <QuantityInputs
            values={values}
            check={check}
            unit={resource.unit}
            onChange={(field: QuantityField, value: string) => setValues((current) => ({ ...current, [field]: value }))}
          />
        ) : (
          <SelectField label="Operational status" value={status} onChange={(e) => setStatus(e.target.value as OperationalStatus)}>
            {Object.entries(OPERATIONAL_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </SelectField>
        )}
        <TextAreaField
          label="Reason for this update"
          value={reason}
          onChange={(event) => {
            setReason(event.target.value)
            setReasonError(undefined)
          }}
          error={reasonError}
          rows={2}
          maxLength={500}
          placeholder="e.g. Two admissions from the emergency department"
          hint="Recorded in the resource history."
        />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" loading={saving} loadingText="Saving…" disabled={conflict}>
            Save update
          </Button>
        </div>
      </form>
    </Modal>
  )
}
