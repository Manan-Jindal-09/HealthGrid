import { useState, type FormEvent } from 'react'
import { toApiError } from '../../services/api'
import { updateResourceDetails } from '../../services/resources.service'
import type { Resource } from '../../types/resource'
import { TextAreaField } from '../form/TextAreaField'
import { TextField } from '../form/TextField'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Modal } from '../ui/Modal'

export function EditResourceDialog({
  resource,
  onSaved,
  onCancel,
}: {
  resource: Resource
  onSaved: (resource: Resource) => void
  onCancel: () => void
}) {
  const [name, setName] = useState(resource.resource_name)
  const [unit, setUnit] = useState(resource.unit)
  const [description, setDescription] = useState(resource.description ?? '')
  const [reason, setReason] = useState('')
  const [errors, setErrors] = useState<{ name?: string; unit?: string; reason?: string }>({})
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next: typeof errors = {}
    if (name.trim().length < 2) next.name = 'Use at least 2 characters.'
    if (!unit.trim()) next.unit = 'Enter a unit.'
    if (reason.trim().length < 3) next.reason = 'Give a short reason.'
    setErrors(next)
    if (Object.keys(next).length > 0) return
    setSaving(true)
    setError(null)
    try {
      onSaved(
        await updateResourceDetails(resource.id, {
          version: resource.version,
          change_reason: reason.trim(),
          resource_name: name.trim(),
          unit: unit.trim(),
          description: description.trim() || null,
        }),
      )
    } catch (caught) {
      setError(toApiError(caught).message)
      setSaving(false)
    }
  }

  return (
    <Modal title={`Edit ${resource.resource_name}`} onClose={onCancel}>
      <form noValidate onSubmit={handleSubmit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} error={errors.name} maxLength={120} />
        <TextField label="Unit" value={unit} onChange={(e) => setUnit(e.target.value)} error={errors.unit} maxLength={32} />
        <TextAreaField label="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} rows={2} maxLength={1000} />
        <TextAreaField label="Reason for the change" value={reason} onChange={(e) => setReason(e.target.value)} error={errors.reason} rows={2} maxLength={500} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" loading={saving} loadingText="Saving…">
            Save changes
          </Button>
        </div>
      </form>
    </Modal>
  )
}
