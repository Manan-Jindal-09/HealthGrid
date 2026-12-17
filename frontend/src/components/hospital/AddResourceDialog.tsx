import { useState, type FormEvent } from 'react'
import { toApiError } from '../../services/api'
import { createResource } from '../../services/resources.service'
import {
  CATEGORY_LABELS,
  OPERATIONAL_LABELS,
  type CatalogueEntry,
  type OperationalStatus,
  type Resource,
  type ResourceCategory,
  type ResourceType,
} from '../../types/resource'
import { SelectField } from '../form/SelectField'
import { TextAreaField } from '../form/TextAreaField'
import { TextField } from '../form/TextField'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Modal } from '../ui/Modal'
import { QuantityInputs } from './QuantityInputs'
import { checkQuantities, quantitiesPayload, type QuantityField, type QuantityValues } from './resourceForm'

export function AddResourceDialog({
  catalogue,
  onSaved,
  onCancel,
}: {
  catalogue: CatalogueEntry[]
  onSaved: (resource: Resource) => void
  onCancel: () => void
}) {
  const [type, setType] = useState<ResourceType | ''>('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [values, setValues] = useState<QuantityValues>({
    total_quantity: '',
    occupied_quantity: '0',
    reserved_quantity: '0',
    out_of_service_quantity: '0',
  })
  const [status, setStatus] = useState<OperationalStatus>('operational')
  const [errors, setErrors] = useState<{ type?: string; name?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const entry = catalogue.find((item) => item.resource_type === type)
  const check = checkQuantities(values)
  const groups = new Map<ResourceCategory, CatalogueEntry[]>()
  for (const item of catalogue) groups.set(item.category, [...(groups.get(item.category) ?? []), item])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const nextErrors: typeof errors = {}
    if (!entry) nextErrors.type = 'Choose what you are adding.'
    if (entry?.requires_custom_name && name.trim().length < 2) nextErrors.name = 'Give this equipment a name.'
    if (name.trim() && name.trim().length < 2) nextErrors.name = 'Use at least 2 characters.'
    setErrors(nextErrors)
    if (!entry || Object.keys(nextErrors).length > 0) return
    const counted = entry.tracking_mode === 'count'
    if (counted && (check.available === null || Object.keys(check.errors).length > 0)) return
    setSaving(true)
    setError(null)
    try {
      onSaved(
        await createResource({
          resource_type: entry.resource_type,
          resource_name: name.trim() || undefined,
          description: description.trim() || null,
          ...(counted ? quantitiesPayload(values) : { operational_status: status }),
        }),
      )
    } catch (caught) {
      const apiError = toApiError(caught)
      if (apiError.code === 'resource_already_exists') setErrors({ name: apiError.message })
      else setError(apiError.message)
      setSaving(false)
    }
  }

  return (
    <Modal title="Add resource" onClose={onCancel} wide>
      <form noValidate onSubmit={handleSubmit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        <SelectField
          label="Resource type"
          value={type}
          onChange={(event) => {
            setType(event.target.value as ResourceType)
            setErrors({})
          }}
          error={errors.type}
          hint={entry?.description}
        >
          <option value="">Choose…</option>
          {[...groups.entries()].map(([category, items]) => (
            <optgroup key={category} label={CATEGORY_LABELS[category]}>
              {items.map((item) => (
                <option key={item.resource_type} value={item.resource_type}>
                  {item.label}
                  {item.tracking_mode === 'status' ? ' (status)' : ''}
                </option>
              ))}
            </optgroup>
          ))}
        </SelectField>
        {entry && (
          <>
            <TextField
              label={entry.requires_custom_name ? 'Name' : 'Name (optional)'}
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                setErrors({})
              }}
              error={errors.name}
              placeholder={entry.requires_custom_name ? 'e.g. Dialysis machines' : entry.label}
              maxLength={120}
            />
            {entry.tracking_mode === 'count' ? (
              <QuantityInputs
                values={values}
                check={check}
                unit={entry.unit}
                onChange={(field: QuantityField, value: string) => setValues((current) => ({ ...current, [field]: value }))}
              />
            ) : (
              <SelectField
                label="Operational status"
                value={status}
                onChange={(event) => setStatus(event.target.value as OperationalStatus)}
                hint="Facilities are tracked by status, not by a count."
              >
                {Object.entries(OPERATIONAL_LABELS).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </SelectField>
            )}
            <TextAreaField
              label="Description (optional)"
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              rows={2}
              maxLength={1000}
            />
          </>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" loading={saving} loadingText="Adding…">
            Add resource
          </Button>
        </div>
      </form>
    </Modal>
  )
}
